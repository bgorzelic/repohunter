#!/usr/bin/env python3
"""Post-deploy smoke check for repohunter.dev.

Confirms a handful of real pages return 200 and serve the expected <title>, that the installer
scripts are served, and that the live install page pins the current release.
--release-published instead checks that the version in pyproject.toml is on PyPI.
Stdlib only, matching the rest of this repo. Exits non-zero on any failure so
the deploy workflow fails loudly instead of a human noticing the site is down.

Run manually anytime: python3 scripts/smoke_check_site.py
"""
import os
import re
import sys
import time
import urllib.request

BASE = "https://repohunter.dev"
CHECKS = [
    ("/", "RepoHunter — before your AI builds it, check what already exists"),
    ("/about", "About Brian Gorzelic — RepoHunter"),
    ("/brand", "RepoHunter — Brand Guide"),
    # Add ("/dickie-integration", "...") once that page's PR merges.
]
# Files that are not pages: (path, text the body must contain).
FILES = [
    ("/install.sh", "RepoHunter installer"),
    ("/install.ps1", "RepoHunter installer"),
]
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "repohunter-smoke-check/1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read().decode("utf-8", "ignore")


def check(path, expected, in_title=True):
    try:
        status, body = fetch(BASE + path)
    except Exception as e:
        return False, "request failed: %s" % e
    if status != 200:
        return False, "status %d, expected 200" % status
    if in_title:
        m = re.search(r"<title>([^<]*)", body)
        title = m.group(1).strip() if m else ""
        if expected not in title:
            return False, "title %r does not contain %r" % (title, expected)
    elif expected not in body:
        return False, "body does not contain %r" % expected
    return True, "ok"


def pinned_version():
    with open(os.path.join(HERE, "pyproject.toml"), encoding="utf-8") as f:
        return re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.M).group(1)


def check_version_is_live():
    """The live install page pins the version in pyproject.toml, not an older one."""
    version = pinned_version()
    try:
        status, body = fetch(BASE + "/install")
    except Exception as e:
        return False, "request failed: %s" % e
    if ("repohunter==" + version) not in body:
        return False, "live page does not pin %s" % version
    return True, "pins %s" % version


def check_matches_checkout():
    """The live installer is byte-for-byte this checkout's, so the latest push has deployed.

    install.sh is served with no-transform, so Cloudflare does not rewrite it the way it does HTML."""
    with open(os.path.join(HERE, "site", "install.sh"), encoding="utf-8") as f:
        local = f.read()
    try:
        status, body = fetch(BASE + "/install.sh")
    except Exception as e:
        return False, "request failed: %s" % e
    if body != local:
        return False, "live install.sh differs from this checkout (deploy not landed yet?)"
    return True, "matches this checkout"


def release_published(tries=6, pause=20):
    """True once the version in pyproject.toml is on PyPI. A release takes a moment to appear."""
    version = pinned_version()
    url = "https://pypi.org/pypi/repohunter/%s/json" % version
    for attempt in range(tries):
        try:
            if fetch(url)[0] == 200:
                print("OK   repohunter %s is on PyPI" % version)
                return True
        except Exception:
            pass
        if attempt + 1 < tries:
            time.sleep(pause)
    print("FAIL repohunter %s is not on PyPI. Publish the GitHub Release for v%s first; the site pins "
          "its install commands to that version." % (version, version), file=sys.stderr)
    return False


def run_checks():
    results = [(path, check(path, title)) for path, title in CHECKS]
    results += [(path, check(path, text, in_title=False)) for path, text in FILES]
    results.append(("/install (version)", check_version_is_live()))
    results.append(("/install.sh (current)", check_matches_checkout()))
    return results


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--release-published" in argv:
        sys.exit(0 if release_published() else 1)
    wait = int(argv[argv.index("--wait") + 1]) if "--wait" in argv else 0
    deadline = time.time() + wait
    while True:
        results = run_checks()
        failures = [r for r in results if not r[1][0]]
        if not failures or time.time() >= deadline:
            break
        time.sleep(10)  # a fresh deploy takes a few seconds to reach every edge
    for path, (ok, detail) in results:
        print(("OK  " if ok else "FAIL") + " %s — %s" % (path, detail))
    if failures:
        print("%d/%d checks failed" % (len(failures), len(results)), file=sys.stderr)
        sys.exit(1)
    print("%d/%d checks passed" % (len(results), len(results)))


if __name__ == "__main__":
    main()
