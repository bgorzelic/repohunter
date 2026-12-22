"""Read selected Git files locally or via a short-lived GitHub App device session."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from urllib.parse import urlencode

from repohunter_providers import bounded_read

# Public GitHub App identifier. There is no client secret in the CLI.
CLIENT_ID = "Iv23lizLjsn0Up0SmlDr"
INSTALL = "https://github.com/apps/repohunter-scanner/installations/new"
DEVICE = "https://github.com/login/device"
SHA = re.compile(r"[0-9a-f]{40}")


def _request(host, path, headers, limit, body=None):
    """Direct TLS, fixed origins, no redirects, proxies, disk cache or response logging."""
    conn = http.client.HTTPSConnection(host, timeout=25)
    try:
        headers.update({"Cache-Control": "no-store", "User-Agent": "RepoHunter-Scanner"})
        conn.request("GET" if body is None else "POST", path, body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("GitHub refused the request")
        raw = bounded_read(response, limit + 1)
        if len(raw) > limit:
            raise ValueError("Response too large")
        return raw
    finally:
        conn.close()


def _post(path, **params):
    headers = {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}
    body = urlencode({"client_id": CLIENT_ID, **params})
    obj = json.loads(_request("github.com", path, headers, 16384, body))
    if not isinstance(obj, dict):
        raise ValueError("Invalid response")
    return obj


def sign_in():
    """Authorize one CLI invocation only. Never print the device credential or keep a refresh token."""
    if not sys.stderr.isatty():
        raise ValueError("Interactive terminal required")
    start = _post("/login/device/code")
    code = start["user_code"]
    if start["verification_uri"] != DEVICE or not re.fullmatch("[A-Z0-9]{4}-[A-Z0-9]{4}", code):
        raise ValueError("Invalid verification response")
    deadline = time.monotonic() + min(900, int(start["expires_in"]))
    interval = max(5, int(start["interval"]))
    print("First use? Install RepoHunter Scanner on only the repositories you need.", INSTALL,
          "Then sign in at " + DEVICE + " and enter " + code,
          "Use only the code from your own terminal. Ctrl-C cancels.", sep="\n", file=sys.stderr)
    while time.monotonic() + interval < deadline:
        time.sleep(interval)
        data = _post("/login/oauth/access_token", device_code=start["device_code"],
                     grant_type="urn:ietf:params:oauth:grant-type:device_code")
        error = data.get("error")
        if error == "slow_down":
            interval = max(interval + 5, int(data.get("interval", 0)))
        elif error == "authorization_pending":
            continue
        elif not error and data.get("access_token") and data.get("expires_in"):
            return data["access_token"]
        else:
            raise ValueError("Sign-in declined")
    raise ValueError("Sign-in timed out")


def _get(path, token, accept, limit):
    return _request("api.github.com", path, {"Authorization": "Bearer " + token,
                    "Accept": "application/vnd.github." + accept}, limit)


def _github(slug, gaps):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", slug) or slug.split("/")[1] in (".", ".."):
        raise ValueError("Expected OWNER/REPO")
    token = sign_in()
    base = "/repos/" + slug
    commit = _get(base + "/commits/HEAD", token, "sha", 128).decode().strip()
    if not SHA.fullmatch(commit):
        raise ValueError("Bad revision")
    tree = json.loads(_get(base + "/git/trees/" + commit + "?recursive=1", token, "v3+json", 10_000_000))
    if tree.get("truncated") is not False:
        gaps.append("GitHub returned a partial tree")
    entries = {n["path"]: n for n in tree["tree"] if n["type"] == "blob"}

    def read(name):
        item = entries[name]
        if item["mode"] not in ("100644", "100755") or not SHA.fullmatch(item["sha"]):
            raise ValueError("Expected a regular file")
        return _get(base + "/git/blobs/" + item["sha"], token, "raw+json", 300000).decode()

    return commit, {path: item["size"] for path, item in entries.items()}, read


def _read_local(root, name):
    # Anchor each component to an open directory to avoid following swapped symlinks.
    parts = name.split("/")
    if any(p in ("", ".", "..", ".git") for p in parts):
        raise ValueError("Invalid tracked path")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=fd), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Not a regular file")
            return stream.read(300001).decode()
    finally:
        os.close(fd)


def _local(path):
    from . import _anonymous_env, _GIT_NO_EXEC
    root = Path(path).resolve(strict=True)
    if not root.is_dir() or not (root / ".git").exists():
        raise ValueError("Expected Git root")
    raw = subprocess.check_output(
        ["git", *_GIT_NO_EXEC, "-C", str(root), "ls-files", "--cached", "-z"],
        stderr=subprocess.DEVNULL, timeout=30, env=dict(_anonymous_env(), GIT_ALLOW_PROTOCOL=""))
    # Size is checked on the open file, never by stat through a possible symlink.
    inventory = {name: 0 for name in raw.decode().split("\0") if name}
    return None, inventory, lambda name: _read_local(root, name)


def run(argv):
    from repohunter import _selected_text, _scan_summary, _print_scan
    parser = argparse.ArgumentParser(prog="repohunter scan", allow_abbrev=False,
                                     description="Scan tracked files locally or sign in to GitHub. No content cache.",
                                     epilog="For public repositories use repohunter scan OWNER/REPO [--full] [--json].")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--repo", metavar="GIT_ROOT", help="Check current tracked files offline")
    source.add_argument("--github-app", metavar="OWNER/REPO",
                        help="Sign in on GitHub for one run. Install first at " + INSTALL)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    gaps, omitted = [], []
    local = args.repo is not None
    try:
        if local:
            if not args.repo:
                raise ValueError("Missing root")
            commit, inventory, read = _local(args.repo)
        else:
            commit, inventory, read = _github(args.github_app, gaps)
        texts = _selected_text(inventory, read, False, args.full, gaps, omitted, local=local)
        result = _scan_summary(texts, commit, args.full, gaps, omitted,
                               lambda: "No eligible files read. Scan incomplete.", private=True)
    except (OSError, subprocess.SubprocessError, http.client.HTTPException, ValueError,
            TypeError, KeyError, AttributeError, OverflowError):
        print("Cannot read checkout. Choose a Git working directory root." if local else
              "Cannot scan with GitHub. Check OWNER/REPO, sign in from a terminal and select the repository at " + INSTALL,
              file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Scan cancelled.", file=sys.stderr)
        return 130
    result["source"] = "tracked-worktree" if local else "github-app"
    _print_scan("Local working tree" if local else args.github_app, result, args.json)
    return 0 if result["complete"] else 1
