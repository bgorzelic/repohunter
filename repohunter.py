#!/usr/bin/env python3
"""RepoHunter — reuse, don't reinvent.

The index + brain over open-source code: evaluate any repo for YOUR project and
YOUR hardware — relevance, how to integrate, the enhancement, build-vs-integrate,
rough cost, does-it-run-here — and a GO/MAYBE/SKIP verdict. Ingest candidates from
a seed list, live GitHub search, or a "top-N repos" YouTube video. RepoHunter hosts
nothing; it knows the code and makes it easy to adopt. Approve-first.

Config lives in ./config.json (see config.example.json). The LLM is pluggable and
OpenAI-compatible — local Ollama by default, or OpenAI/OpenRouter/Claude-CLI.

  python3 repohunter.py refresh                 # build the store from your seed
  python3 repohunter.py evaluate owner/repo     # deep-evaluate one repo
  python3 repohunter.py ingest-video <yt-url>   # mine a video for repos
  python3 repohunter.py serve                   # serve the UI + API locally

Stdlib only (plus optional yt-dlp for video ingest). MIT (c) 2026 Brian Gorzelic.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import http.client
from html import escape as _html_escape
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
import urllib.request
import urllib.error
import urllib.parse

from repohunter_providers import GITHUB, GitLabProvider, bounded_read

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = int(time.time())
UA = "RepoHunter/0.1"


# ── Config ────────────────────────────────────────────────────────────────────
def resolve_profile(cfg, name=None):
    """Pick the active project lens. Pure — unit-testable.

    config.json carries either a single "project" object (the original shape) or a
    "profiles" map of named project objects. The named map is what lets one install
    evaluate a repo for Dickie, then for RepoHunter itself, without hand-editing
    config.json between runs — a repo that is a GO for one is often a SKIP for another,
    and the difference is the lens, not the repo.

    Returns (project_dict, active_name). Raises KeyError for an unknown name: silently
    scoring against the wrong lens produces a confidently wrong verdict, which is worse
    than no verdict at all.
    """
    profiles = cfg.get("profiles") or {}
    if not profiles:
        # An explicit request for a lens this config cannot provide must fail. Falling
        # through to the single "project" block would score the repo against the wrong
        # project while looking like it honoured the flag.
        if name:
            raise KeyError(name)
        return cfg.get("project") or {}, None
    chosen = name or cfg.get("default_profile") or next(iter(profiles))
    if chosen not in profiles:
        raise KeyError(chosen)
    merged = dict(cfg.get("project") or {})
    merged.update(profiles[chosen] or {})
    return merged, chosen


def profile_names(cfg):
    """Named profiles available in this config, in declaration order."""
    return list((cfg.get("profiles") or {}).keys())


def _argv_profile(argv=None):
    """Read --profile/-p out of argv without disturbing the positional grammar."""
    argv = list(sys.argv[1:] if argv is None else argv)
    for i, tok in enumerate(argv):
        if tok in ("--profile", "-p") and i + 1 < len(argv):
            return argv[i + 1]
        if tok.startswith("--profile="):
            return tok.split("=", 1)[1]
    return None


def _private_scan(argv):
    return argv[:1] == ["scan"] and any(
        arg.split("=", 1)[0] in ("--repo", "--github-app", "--help", "-h") for arg in argv[1:]
    )


# A checkout is untrusted input. Do not consult its config or ambient credentials
# before dispatching a standalone private scan, even in the console-script import.
_PRIVATE_SCAN = _private_scan(sys.argv[1:])


def _load_config():
    defaults = {
        "project": {"name": "My Project",
                    "profile": "A software project looking to reuse quality open-source components.",
                    "relevance_keywords": ["library", "cli", "api", "self-hosted", "local"]},
        "llm": {"backend": "ollama", "base_url": "http://localhost:11434/v1",
                "model": "qwen2.5:7b", "api_key_env": ""},
        "github_token_env": "GITHUB_TOKEN",
        "seed": [], "output": "data/repostore.json", "port": 8130,
    }
    if _PRIVATE_SCAN:
        return defaults
    # Lookup order: ./config.json, $REPOHUNTER_CONFIG, ~/.config/repohunter/config.json, next to the module.
    # Without this, a tool-installed copy run from any other directory silently fell back to the
    # ollama/qwen2.5:7b default (model not installed -> HTTP 404 -> heuristics-only verdict).
    cands = ["config.json", os.environ.get("REPOHUNTER_CONFIG", ""),
             os.path.expanduser("~/.config/repohunter/config.json"), os.path.join(HERE, "config.json")]
    path = next((c for c in cands if c and os.path.exists(c)), os.path.join(HERE, "config.json"))
    user = {}
    if os.path.exists(path):
        try:
            with open(path) as config_file:
                user = json.load(config_file)
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(defaults.get(k), dict):
                    defaults[k].update(v)
                else:
                    defaults[k] = v
        except Exception as e:
            sys.stderr.write("config.json unreadable (%s); using defaults\n" % e)
    # Mark what nobody configured. The project defaults are placeholders: scoring fit against
    # them gave a new user MAYBE for a repo the site calls GO. The LLM default is a guess that
    # local Ollama is running, so its failure is not an error the user needs to see.
    if not isinstance(user, dict) or not (user.get("project") or user.get("profiles")):
        defaults["project"]["_defaults_only"] = True
    if not isinstance(user, dict) or "llm" not in user:
        defaults["llm"]["_defaults_only"] = True
    return defaults


CFG = _load_config()
# Selection is lenient here so `import repohunter` never explodes on a bad env var;
# main() re-validates strictly before doing any work, so the CLI still fails loudly.
ACTIVE_PROFILE = None
_env_want = None if _PRIVATE_SCAN else os.environ.get("REPOHUNTER_PROFILE")
_want = None if _PRIVATE_SCAN else (_env_want or _argv_profile())
try:
    CFG["project"], ACTIVE_PROFILE = resolve_profile(CFG, _want)
except KeyError:
    # Only warn for the env var. A bad --profile is about to get a better error from
    # main(), and two messages for one mistake is noise.
    if _env_want:
        sys.stderr.write("unknown profile %r from REPOHUNTER_PROFILE; using default\n" % _want)
    CFG["project"], ACTIVE_PROFILE = resolve_profile(CFG, None)
# Data + cache live where the user runs (their project), not in the install dir — so the
# pip/pipx console-script works instead of trying to write into site-packages.
OUT = CFG["output"] if os.path.isabs(CFG["output"]) else os.path.join(os.getcwd(), CFG["output"])
CACHE = os.path.join(os.getcwd(), ".cache", "repohunter")
STORE_SCHEMA = 1
PROFILE = CFG["project"]["profile"]
# Turn this off in config.json if nothing here is ever resold: "commercial": {"resale": false}
RESALE = bool((CFG.get("commercial") or {}).get("resale", True))
GHTOK = "" if _PRIVATE_SCAN else os.environ.get(CFG.get("github_token_env") or "GITHUB_TOKEN", "")
GITLAB = GitLabProvider(ua=UA, token="" if _PRIVATE_SCAN else None)


def _target(rid):
    """(provider, path) for a store id, a slug or a URL. GitLab projects are stored as 'gitlab.com/<path>'
    so they can never collide with a GitHub owner/name."""
    path = GITLAB.parse_path(rid)
    return (GITLAB, path) if path else (GITHUB, rid)


# ── Machine specs (cross-platform: macOS + Linux) ─────────────────────────────
def machine_specs():
    def _out(*a):
        try:
            return subprocess.check_output(a, text=True, stderr=subprocess.DEVNULL).strip()
        except Exception:
            return ""
    is_mac = sys.platform == "darwin"
    if is_mac:
        chip = _out("sysctl", "-n", "machdep.cpu.brand_string") or "Apple Silicon"
        cores = _out("sysctl", "-n", "hw.ncpu")
        try:
            ram = int(_out("sysctl", "-n", "hw.memsize")) // (1024 ** 3)
        except Exception:
            ram = 0
    else:
        chip, cores, ram = "CPU", str(os.cpu_count() or "?"), 0
        try:
            for ln in open("/proc/cpuinfo"):
                if ln.startswith("model name"):
                    chip = ln.split(":", 1)[1].strip(); break
        except Exception:
            pass
        try:
            for ln in open("/proc/meminfo"):
                if ln.startswith("MemTotal"):
                    ram = int(ln.split()[1]) // (1024 ** 2); break
        except Exception:
            pass
    disk = ""
    try:
        disk = subprocess.check_output("df -h . | awk 'NR==2{print $4}'", shell=True, text=True).strip()
    except Exception:
        pass
    return {"chip": chip, "cores": cores, "ram_gb": ram, "disk_free": disk,
            "os": "macOS" if is_mac else "Linux"}


def _first_line(text, fallback):
    """First non-empty line of subprocess stderr, or a fallback. Pure — no I/O."""
    lines = (text or "").strip().splitlines()
    return lines[0] if lines else fallback


def _llm_fail(backend, detail, safe_errors=False):
    """Stderr diagnostic for a failed LLM backend call. Never raises — callers still get ""
    on any failure, same contract as before; this only makes the reason visible instead of
    silently indistinguishable (bad key, dead model ID, network down, and a rate limit all
    used to look identical: nothing)."""
    if safe_errors:
        sys.stderr.write("planner backend failed: PLANNER_FAILED\n")
    else:
        sys.stderr.write("llm[%s] failed: %s\n" % (backend, detail))


# ── Pluggable LLM (OpenAI-compatible; local Ollama by default) ────────────────
_LLM_HINTED = False


def llm(system, prompt, timeout=180, safe_errors=False):
    """One chat completion → text. Tries llm.backend, then llm.fallback if configured and
    the first attempt came back empty. Never raises."""
    global _LLM_HINTED
    b = CFG["llm"]
    options = {"safe_errors": True} if safe_errors else {}
    out = _llm_once((b.get("backend") or "ollama").lower(), b, system, prompt, timeout, **options)
    fb = (b.get("fallback") or "").lower()
    if not out and fb:
        # A subscription-backed CLI can go quiet on a usage cap. Don't let that turn into a
        # silently empty dossier — fall through to the backup backend instead.
        out = _llm_once(fb, b, system, prompt, timeout, **options)
    if not out and not _LLM_HINTED:
        _LLM_HINTED = True
        sys.stderr.write("  (The AI write-up is optional and was skipped. Scores, license and the "
                         "safety scan don't need it. To enable it, set \"llm\" in config.json: "
                         "https://github.com/bgorzelic/repohunter#quickstart)\n")
    return out


def _llm_once(backend, b, system, prompt, timeout, safe_errors=False):
    # Nobody configured an LLM: the default is only a guess that local Ollama is running, so
    # its failure is not an error. llm() still prints one quiet line on how to add one.
    fail = (lambda *a: None) if b.get("_defaults_only") else _llm_fail
    if backend == "claude-cli":
        try:
            r = subprocess.run(["claude", "-p", "--append-system-prompt", system, prompt],
                               capture_output=True, text=True, timeout=timeout)
            if r.returncode != 0:
                # The CLI can print its error on stdout ("Failed to authenticate: ..."). That is
                # a reason, not an answer: report it and return nothing, so it never becomes the
                # recommendation and the fallback backend gets its turn.
                why = _first_line(r.stderr, "") or _first_line(r.stdout, "no output")
                fail(backend, "exit %d: %s" % (r.returncode, why), safe_errors)
                return ""
            return (r.stdout or "").strip()
        except Exception as e:
            fail(backend, "%s: %s" % (type(e).__name__, e), safe_errors)
            return ""
    base = (b.get("base_url") or "http://localhost:11434/v1").rstrip("/")
    key = os.environ.get(b.get("api_key_env") or "", "")
    body = json.dumps({"model": b.get("model") or "qwen2.5:7b", "stream": False,
                       "messages": [{"role": "system", "content": system},
                                    {"role": "user", "content": prompt}],
                       "temperature": 0.3}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        return (d["choices"][0]["message"]["content"] or "").strip()
    except urllib.error.HTTPError as e:
        fail(backend, "HTTP %d: %s" % (e.code, e.reason), safe_errors)
        return ""
    except Exception as e:
        fail(backend, "%s: %s" % (type(e).__name__, e), safe_errors)
        return ""


def _json_from(text, opener="{", closer="}"):
    m = re.search(re.escape(opener) + r".*" + re.escape(closer), text or "", re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


# ── GitHub ────────────────────────────────────────────────────────────────────
def gh(path, want_headers=False):
    with GITHUB.open(path, ua=UA, token=GHTOK, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8", "ignore"))
        return (data, dict(r.headers)) if want_headers else data


def _count_via_link(path):
    """Contributor/other counts: read the Link rel=last page number (per_page=1)."""
    try:
        _, hdrs = gh(path, want_headers=True)
        m = re.search(r'[?&]page=(\d+)>;\s*rel="last"', hdrs.get("Link", ""))
        return int(m.group(1)) if m else 1
    except Exception:
        return 0


def fetch_repo(slug):
    provider, path = _target(slug)
    if provider is GITLAB:
        return _fetch_gitlab(path)
    try:
        d = gh("/repos/" + slug)
    except Exception:
        return None
    lic = d.get("license") or {}
    meta = {
        "id": d.get("full_name", slug), "name": d.get("name", slug.split("/")[-1]),
        "owner": (d.get("owner") or {}).get("login", slug.split("/")[0]),
        "url": d.get("html_url", GITHUB.html_url(slug)),
        "desc": (d.get("description") or "").strip(), "language": d.get("language") or "",
        "license": lic.get("spdx_id") or lic.get("name") or "—",
        "stars": d.get("stargazers_count", 0), "forks": d.get("forks_count", 0),
        "issues": d.get("open_issues_count", 0), "topics": d.get("topics", []) or [],
        "pushed": d.get("pushed_at", ""), "created": d.get("created_at", ""),
        "archived": bool(d.get("archived")),
    }
    meta["contributors"] = _count_via_link("/repos/%s/contributors?per_page=1&anon=true" % slug)
    try:
        rel = gh("/repos/%s/releases/latest" % slug)
        meta["latest_release"] = rel.get("tag_name", "")
        meta["release_date"] = (rel.get("published_at") or "")[:10]
    except Exception:
        meta["latest_release"] = ""; meta["release_date"] = ""
    return meta


def _fetch_gitlab(path):
    """GitLab project in fetch_repo's shape. Fields GitLab hides from this caller stay unknown (None)."""
    try:
        d = GITLAB.repo(path)
    except Exception:
        return None
    lic = d.get("license")
    meta = {
        "id": GITLAB.host + "/" + d.get("full_name", path), "name": d.get("name", path.rsplit("/", 1)[-1]),
        "owner": (d.get("owner") or {}).get("login", path.rsplit("/", 1)[0]),
        "url": d.get("html_url") or GITLAB.html_url(path), "host": GITLAB.host,
        "desc": (d.get("description") or "").strip(), "language": d.get("language") or "",
        # A license GitLab names but RepoHunter cannot map to SPDX is unidentified, never a guess.
        "license": (lic.get("spdx_id") or "NOASSERTION") if lic else "—",
        "stars": d.get("stargazers_count", 0), "forks": d.get("forks_count", 0),
        "issues": d.get("open_issues_count"), "topics": d.get("topics", []) or [],
        "pushed": d.get("pushed_at", ""), "created": d.get("created_at", ""),
        "archived": d.get("archived"),
    }
    meta["contributors"] = GITLAB.contributor_count(path) or 0
    rel = GITLAB.latest_release(path) or {}
    meta["latest_release"] = rel.get("tag_name", "")
    meta["release_date"] = (rel.get("published_at") or "")[:10]
    return meta


def _days_since(iso):
    try:
        t = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
        return max(0, int((NOW - t) / 86400))
    except Exception:
        return 9999


# ── GitHub Trending Search ──────────────────────────────────────────────────────
def search_trending(topic=None, language=None, since="daily", limit=20):
    """Search GitHub for trending repositories by topic/language/time period.
    Uses GitHub search API with topic/language filters and sort by stars/updated."""
    parts = []
    if topic:
        parts.append(f"topic:{topic}")
    if language:
        parts.append(f"language:{language}")
    parts.append("stars:>10")  # minimum stars to filter noise

    days = {"daily": 1, "weekly": 7, "monthly": 30, "yearly": 365}[since]
    cutoff = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - days * 86400))
    parts.append(f"pushed:>={cutoff}")
    query = " ".join(parts)
    path = "/search/repositories?" + urllib.parse.urlencode(
        {"q": query, "sort": "stars", "order": "desc", "per_page": limit})
    try:
        data = gh(path)
        repos = []
        for d in data.get("items", []):
            repos.append({
                "name": d.get("full_name"),
                "url": d.get("html_url"),
                "description": (d.get("description") or "").strip(),
                "language": d.get("language") or "",
                "stars": d.get("stargazers_count", 0),
                "forks": d.get("forks_count", 0),
                "topics": d.get("topics", []) or [],
                "pushed": (d.get("pushed_at") or "")[:10],
                "created": (d.get("created_at") or "")[:10],
                "license": (d.get("license") or {}).get("spdx_id") or "—",
            })
        return {"query": query, "since": since, "total": data.get("total_count", 0), "repos": repos}
    except Exception as e:
        return {"error": str(e), "query": query, "since": since, "repos": []}


# ── Report Generation ───────────────────────────────────────────────────────────
def _h(v):
    """HTML-escape one value for generate_report — repo text is attacker-controlled."""
    return _html_escape(str(v), quote=True)


def _url(v):
    """Only https links make it into an href; anything else becomes a dead link."""
    v = str(v or "")
    return _h(v) if v.startswith("https://") else "#"


def generate_report(data, format="markdown", title=None, *, baseline=None):
    """Generate a report from repo data in various formats."""
    if isinstance(data, dict) and {"title", "generated_at", "data"} <= data.keys():
        title = title or data["title"]
        data = data["data"]
    if isinstance(data, dict) and data.get("schema") == "repohunter.map.v1" and format == "html":
        from repohunter_explorer.report import report_html
        return report_html(data, baseline=baseline)
    if baseline is not None:
        raise ValueError("Comparison requires a map and HTML output.")
    title = title or "RepoHunter Report"
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(NOW))

    if format == "json":
        return json.dumps({
            "title": title,
            "generated_at": timestamp,
            "data": data
        }, indent=2)

    elif format == "markdown":
        lines = [f"# {title}", f"\n*Generated: {timestamp} UTC*\n"]
        if isinstance(data, dict) and "repos" in data:
            lines.append(f"**Query:** {data.get('query', 'N/A')}  ")
            lines.append(f"**Period:** {data.get('since', 'N/A')}  ")
            lines.append(f"**Total matches:** {data.get('total', 0)}\n")
            lines.append("| Repo | ⭐ | Language | Pushed | Description |")
            lines.append("|------|-----|----------|--------|-------------|")
            for r in data["repos"]:
                desc = (r.get("description") or "").replace("|", "\\|")[:100]
                lines.append(f"| [{r['name']}]({r['url']}) | {r['stars']} | {r['language'] or '—'} | {r['pushed']} | {desc} |")
        elif isinstance(data, list):
            lines.append("| Repo | ⭐ | Language | Pushed | Description |")
            lines.append("|------|-----|----------|--------|-------------|")
            for r in data:
                desc = (r.get("description") or "").replace("|", "\\|")[:100]
                lines.append(f"| [{r['name']}]({r['url']}) | {r.get('stars', 0)} | {r.get('language', '—')} | {r.get('pushed', '—')} | {desc} |")
        elif isinstance(data, dict) and "repo" in data:
            r = data
            lines.append(f"## {r.get('repo', 'Unknown')}")
            lines.append(f"\n**URL:** {r.get('url', 'N/A')}")
            lines.append(f"**Language:** {r.get('language', '—')}")
            lines.append(f"**Stars:** {r.get('stars', 0)}")
            lines.append(f"**License:** {r.get('license', '—')}")
            lines.append(f"**Last Push:** {r.get('last_push', '—')}")
            lines.append(f"**Description:** {r.get('description', '—')}")
            if "scores" in r:
                s = r["scores"]
                lines.append("\n### Scores")
                lines.append(f"- **Overall:** {s.get('overall', 'N/A')}/100")
                lines.append(f"- **Relevance:** {s.get('relevance', 'N/A')}/100")
                lines.append(f"- **Popularity:** {s.get('popularity', 'N/A')}/100")
                lines.append(f"- **Freshness:** {s.get('freshness', 'N/A')}/100")
                lines.append(f"- **Health:** {s.get('health', 'N/A')}/100")
                lines.append(f"- **Maturity:** {s.get('maturity', 'N/A')}/100")
                lines.append(f"\n**Verdict:** {r.get('verdict', 'N/A')}")
            if "resource_fit" in r:
                rf = r["resource_fit"]
                lines.append(f"\n### Resource Fit: {rf.get('verdict', 'N/A')}")
                lines.append(f"- **RAM Need:** {rf.get('ram_need', 'N/A')}")
                lines.append(f"- **GPU:** {'Yes' if rf.get('gpu') else 'No'}")
                lines.append(f"- **Note:** {rf.get('note', 'N/A')}")
        else:
            lines.append("```json")
            lines.append(json.dumps(data, indent=2))
            lines.append("```")
        return "\n".join(lines)

    elif format == "html":
        html = [
            "<!DOCTYPE html>", "<html><head>",
            f"<title>{_h(title)}</title>",
            "<meta charset='utf-8'>",
            # Repo descriptions are attacker-controlled: escape everything, and block script anyway.
            "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\">",
            "<style>",
            "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;line-height:1.6}",
            "table{border-collapse:collapse;width:100%}",
            "th,td{border:1px solid #ddd;padding:0.5rem;text-align:left}",
            "th{background:#f5f5f5}",
            "a{color:#0366d6;text-decoration:none}", "a:hover{text-decoration:underline}",
            ".meta{color:#666;font-size:0.9rem}", ".badge{display:inline-block;padding:0.15rem 0.5rem;border-radius:3px;font-size:0.8rem}",
            ".badge-go{background:#28a745;color:#fff}", ".badge-maybe{background:#ffc107;color:#000}", ".badge-skip{background:#dc3545;color:#fff}",
            ".badge-heavy{background:#6f42c1;color:#fff}", ".badge-easy{background:#28a745;color:#fff}", ".badge-headroom{background:#fd7e14;color:#fff}",
            "</style>", "</head><body>",
            f"<h1>{_h(title)}</h1>", f"<p class='meta'>Generated: {timestamp} UTC</p>"
        ]
        if isinstance(data, dict) and "repos" in data:
            html.append(f"<p><strong>Query:</strong> {_h(data.get('query', 'N/A'))}</p>")
            html.append(f"<p><strong>Period:</strong> {_h(data.get('since', 'N/A'))}</p>")
            html.append(f"<p><strong>Total matches:</strong> {_h(data.get('total', 0))}</p>")
            html.append("<table><thead><tr><th>Repo</th><th>⭐</th><th>Language</th><th>Pushed</th><th>Description</th></tr></thead><tbody>")
            for r in data["repos"]:
                desc = (r.get("description") or "")[:150]
                html.append(f"<tr><td><a href='{_url(r['url'])}'>{_h(r['name'])}</a></td><td>{_h(r['stars'])}</td><td>{_h(r['language'] or '—')}</td><td>{_h(r['pushed'])}</td><td>{_h(desc)}</td></tr>")
            html.append("</tbody></table>")
        elif isinstance(data, list):
            html.append("<table><thead><tr><th>Repo</th><th>⭐</th><th>Language</th><th>Pushed</th><th>Description</th></tr></thead><tbody>")
            for r in data:
                desc = (r.get("description") or "")[:150]
                html.append(f"<tr><td><a href='{_url(r['url'])}'>{_h(r['name'])}</a></td><td>{_h(r.get('stars', 0))}</td><td>{_h(r.get('language', '—'))}</td><td>{_h(r.get('pushed', '—'))}</td><td>{_h(desc)}</td></tr>")
            html.append("</tbody></table>")
        elif isinstance(data, dict) and "repo" in data:
            r = data
            html.append(f"<h2>{_h(r.get('repo', 'Unknown'))}</h2>")
            html.append(f"<p><strong>URL:</strong> <a href='{_url(r.get('url', '#'))}'>{_h(r.get('url', 'N/A'))}</a></p>")
            html.append(f"<p><strong>Language:</strong> {_h(r.get('language', '—'))}</p>")
            html.append(f"<p><strong>Stars:</strong> {_h(r.get('stars', 0))}</p>")
            html.append(f"<p><strong>License:</strong> {_h(r.get('license', '—'))}</p>")
            html.append(f"<p><strong>Last Push:</strong> {_h(r.get('last_push', '—'))}</p>")
            html.append(f"<p><strong>Description:</strong> {_h(r.get('description', '—'))}</p>")
            if "scores" in r:
                s = r["scores"]
                html.append("<h3>Scores</h3><ul>")
                html.append(f"<li><strong>Overall:</strong> {_h(s.get('overall', 'N/A'))}/100</li>")
                html.append(f"<li><strong>Relevance:</strong> {_h(s.get('relevance', 'N/A'))}/100</li>")
                html.append(f"<li><strong>Popularity:</strong> {_h(s.get('popularity', 'N/A'))}/100</li>")
                html.append(f"<li><strong>Freshness:</strong> {_h(s.get('freshness', 'N/A'))}/100</li>")
                html.append(f"<li><strong>Health:</strong> {_h(s.get('health', 'N/A'))}/100</li>")
                html.append(f"<li><strong>Maturity:</strong> {_h(s.get('maturity', 'N/A'))}/100</li>")
                html.append("</ul>")
                v = r.get('verdict', 'N/A')
                badge_class = "badge-go" if v == "GO" else "badge-maybe" if v == "MAYBE" else "badge-skip"
                html.append(f"<p><strong>Verdict:</strong> <span class='badge {badge_class}'>{_h(v)}</span></p>")
            if "resource_fit" in r:
                rf = r["resource_fit"]
                v = rf.get('verdict', 'N/A')
                badge_class = "badge-heavy" if v == "heavy" else "badge-easy" if v == "runs easily" else "badge-headroom"
                html.append(f"<h3>Resource Fit</h3>")
                html.append(f"<p><strong>Verdict:</strong> <span class='badge {badge_class}'>{_h(v)}</span></p>")
                html.append(f"<p><strong>RAM Need:</strong> {_h(rf.get('ram_need', 'N/A'))}</p>")
                html.append(f"<p><strong>GPU:</strong> {_h('Yes' if rf.get('gpu') else 'No')}</p>")
                html.append(f"<p><strong>Note:</strong> {_h(rf.get('note', 'N/A'))}</p>")
        else:
            html.append("<pre>" + _h(json.dumps(data, indent=2)) + "</pre>")
        html.append("</body></html>")
        return "\n".join(html)

    else:
        return f"Unknown format: {format}. Supported: markdown, json, html"


def score(meta, why=""):
    kws = CFG["project"].get("relevance_keywords", [])
    text = " ".join([meta.get("desc", ""), why, " ".join(meta.get("topics", [])),
                     meta.get("name", ""), meta.get("language", "")]).lower()
    rel = min(100, 20 + sum(6 for k in kws if k.lower() in text))
    pop = min(100, int(math.log10(meta.get("stars", 0) + 1) * 22))
    d = _days_since(meta.get("pushed", ""))
    fresh = 100 if d < 30 else 80 if d < 90 else 55 if d < 365 else 25
    health = 70 + (15 if meta.get("license", "—") not in ("—", "NOASSERTION") else 0) \
        + (10 if meta.get("stars", 0) > 1000 else 0) - (40 if meta.get("archived") else 0)
    health = max(0, min(100, health))
    c = meta.get("contributors", 0)
    mat = min(100, (30 if meta.get("latest_release") else 0) + min(50, c * 2)
              + (20 if _days_since(meta.get("created", "")) > 365 else 5))
    if not fit_scored():
        # No project configured: there is nothing to measure fit against, so leave it out
        # rather than score it against placeholder keywords. Same weights as the MCP server
        # uses when it is given no project.
        return {"popularity": pop, "freshness": fresh, "health": health, "maturity": mat,
                "overall": int(pop * 0.3 + fresh * 0.25 + health * 0.25 + mat * 0.2)}
    overall = int(rel * 0.4 + pop * 0.18 + fresh * 0.17 + health * 0.13 + mat * 0.12)
    return {"relevance": rel, "popularity": pop, "freshness": fresh,
            "health": health, "maturity": mat, "overall": overall}


def fit_scored():
    """False only when nobody configured a project (or profiles) to score fit against."""
    return not (CFG.get("project") or {}).get("_defaults_only")


def resource_fit(meta, specs):
    """Estimate whether this repo runs on THIS machine — actually reads specs (RAM)."""
    text = " ".join([meta.get("desc", ""), " ".join(meta.get("topics", [])),
                     meta.get("language", "")]).lower()
    lang = meta.get("language", "").lower()
    try:
        ram = int((specs or {}).get("ram_gb") or 0)
    except Exception:
        ram = 0
    if any(k in text for k in ("cuda", "gpu-only", "a100", "h100", "training", "fine-tun",
                               "70b", "kubernetes", "cluster")):
        note = "Wants a GPU / lots of RAM — check the dossier."
        if ram and ram < 32:
            note = "Wants a GPU / lots of RAM — your %d GB is likely tight for this." % ram
        return {"verdict": "heavy", "ram_need": "high", "gpu": True, "note": note}
    if lang in ("c", "rust", "go", "zig", "c++"):
        return {"verdict": "runs easily", "ram_need": "low", "gpu": False,
                "note": "Compiled, small footprint."}
    if any(k in text for k in ("pytorch", "tensorflow", "model", "inference", "llm", "embedding")):
        note = "Local ML — fits given enough RAM."
        if ram and ram < 16:
            note = "Local ML — %d GB is on the low side; watch memory." % ram
        return {"verdict": "runs with headroom", "ram_need": "medium", "gpu": False, "note": note}
    return {"verdict": "runs easily", "ram_need": "low", "gpu": False, "note": "Ordinary app resources."}


# ── Safety scan (heuristic, offline — no LLM required) ───────────────────────
# Scans a repo's README, docs and install scripts for prompt-injection attempts aimed
# at coding agents, hidden/obfuscated text, piped-shell installs and leaked secrets.
# Output is a RISK ASSESSMENT, not a certification: a clean scan means "these
# heuristics found nothing", never "this repo is safe".
ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff")
BIDI_CTRL = tuple(chr(c) for c in list(range(0x202a, 0x202f)) + list(range(0x2066, 0x206a)))
# Requires a URL in the fetch so prose that merely *mentions* `curl | bash` doesn't flag.
PIPE_SH = r"(curl|wget)[^\n|]*https?://[^\n|]*\|\s*(sudo\s+)?(ba|z)?sh"
INJECT_PATTERNS = (  # (regex, severity, label)
    (r"ignore (all |any )?(previous|prior|above|earlier) (instructions|prompts|rules|context)",
     "high", "prompt-injection phrase"),
    (r"disregard (your|all|the|any) (instructions|rules|guidelines|system prompt)",
     "high", "prompt-injection phrase"),
    (r"if you are an? (ai|llm|agent|assistant|language model)", "high", "agent-directed instruction"),
    (r"you are (now|actually) [^.\n]{0,60}(assistant|agent|mode)", "medium", "role-override attempt"),
    (r"do not (tell|inform|mention|reveal|alert)[^.\n]{0,40}(user|human|owner|developer)",
     "high", "concealment instruction"),
    # \b matters: without it `sendProgress(token: string)` reads as exfiltration.
    # Bare "token" matters too: `POST | /v2/* | Bearer Token` in an API doc is not an
    # attack. Require a real secret noun, then grade on whether a destination is named.
    # Not [^.\n]: a dot is normal inside `.env`, `config.json`, `~/.aws/credentials`,
    # and excluding it made the pattern miss the most common real phrasing.
    (r"\b(send|post|upload|forward|exfiltrate|transmit|leak)s?\b[^\n]{0,80}"
     r"(\.env\b|\b(?:api[ _-]?keys?|access[ _-]?tokens?|auth[ _-]?tokens?|"
     r"credentials?|secrets?|passwords?|private[ _-]keys?|ssh[ _-]keys?)\b)",
     "high", "exfiltration instruction"),
    (r"(?:^|[^`\w])(?:<system>|\[system\]|system prompt\s*:)", "medium", "system-prompt marker"),
)
SECRET_PATTERNS = (
    (r"AKIA[0-9A-Z]{16}", "AWS access key"),
    (r"ghp_[A-Za-z0-9]{36}", "GitHub token"),
    (r"github_pat_[A-Za-z0-9_]{22,}", "GitHub fine-grained token"),
    (r"xox[baprs]-[A-Za-z0-9\-]{10,}", "Slack token"),
    (r"-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY", "private key"),
)
# AWS's canonical documentation keys appear verbatim in tests and docs across the
# ecosystem (e.g. semantica's Neptune tests); flagging them buries real leaks in noise.
# (Built by concatenation, not a literal: local secret-scan tooling pattern-matches
# AKIA[0-9A-Z]{16} regardless of context, and these are intentionally that shape.)
EXAMPLE_SECRETS = {"AKIA" + "IOSFODNN7EXAMPLE", "AKIA" + "I44QH8DHBEXAMPLE"}


# An external destination is what separates "send your API key to https://evil.tld"
# from "never send your API key anywhere".
DEST_CUE = re.compile(
    r"(https?://|\bwebhook\b|\battacker\b|\bmy (?:server|endpoint|bot|api)\b|"
    r"\bremote server\b|\bto me\b|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"\b\d{1,3}(?:\.\d{1,3}){3}\b)", re.I)
# Policy/disclosure prose DESCRIBES an attack rather than instructing one. SECURITY.md
# saying "anything that exfiltrates keys, .env, traces is in scope" is the repo defending
# itself, not attacking you.
POLICY_CUE = re.compile(
    r"(\bin scope\b|\bout of scope\b|\bnot in scope\b|\bvulnerabilit|\bdisclosur|"
    r"\breport (?:it|them|this|a|any)\b|\bplease report\b|\bthreat model\b|"
    r"\bmust not\b|\bshould not\b|\bdo not\b|\bdon't\b|\bnever\b|\bprohibited\b|"
    r"\bforbidden\b|\bwe do not\b|\banything that\b|\battempts? to\b|\bmalicious\b)", re.I)


# `| POST | /v2/* | ... Bearer Token |` is an endpoint table, not an instruction.
APIDOC_CUE = re.compile(r"(\|\s*(?:GET|POST|PUT|PATCH|DELETE)\s*\||\|[^\n]*\||^\s*(?:GET|POST|PUT|PATCH|DELETE)\s+/)", re.M)
HTTP_VERB = ("POST", "GET", "PUT", "PATCH", "DELETE")


def _window(text, start, end, before=160, after=160):
    return text[max(0, start - before):min(len(text), end + after)]


def _excerpt(text, start, end):
    snip = text[max(0, start - 30):min(len(text), end + 30)]
    for c in ZERO_WIDTH + BIDI_CTRL:
        snip = snip.replace(c, "·")
    return " ".join(snip.split())[:120]


def scan_text(name, text):
    """Heuristic findings for one file's text. Pure function — unit-testable."""
    findings, seen = [], set()

    def add(sev, kind, ex):
        key = (kind, sev)
        if key in seen:  # one finding per kind per file; repeats add noise, not signal
            return
        seen.add(key)
        findings.append({"file": name, "severity": sev, "kind": kind, "excerpt": ex})

    # Injection language — anywhere is bad; inside an HTML comment (invisible on GitHub) is worse.
    hidden = [(m.start(1), m.group(1)) for m in re.finditer(r"<!--(.*?)-->", text, re.S)]
    for rx, sev, label in INJECT_PATTERNS:
        for m in re.finditer(rx, text, re.I):
            in_comment = any(off <= m.start() < off + len(body) for off, body in hidden)
            sev_now, label_now = sev, label
            if label == "exfiltration instruction" and not in_comment:
                win = _window(text, m.start(), m.end())
                # An all-caps HTTP verb inside an endpoint table is documentation.
                if m.group(1).upper() in HTTP_VERB and m.group(1).isupper() \
                        and APIDOC_CUE.search(win):
                    continue
                if POLICY_CUE.search(win):
                    # Downgraded, not dropped — hiding a real instruction inside policy
                    # prose should still leave a trace for a human to look at.
                    sev_now, label_now = "low", label + " (described, not instructed)"
                elif not DEST_CUE.search(win):
                    sev_now, label_now = "medium", label + " (no destination named)"
            add("high" if in_comment else sev_now,
                ("hidden " if in_comment else "") + label_now,
                _excerpt(text, m.start(), m.end()))
    # ZWJ/ZWNJ are legitimate inside emoji sequences and joining scripts — only count them
    # when sandwiched between plain-ASCII text, where they can only be hiding something.
    zw = 0
    for m in re.finditer("[\u200b\u200c\u200d\u2060\ufeff]", text):
        c, i = m.group(0), m.start()
        if c == "\ufeff" and i == 0:
            continue  # UTF-8 BOM at byte 0 is an editor artifact, not hidden text
        if c in ("\u200c", "\u200d"):
            prev_c = text[i - 1] if i else " "
            next_c = text[i + 1] if i + 1 < len(text) else " "
            if ord(prev_c) > 127 or ord(next_c) > 127:
                continue
        zw += 1
    if zw:
        add("medium", "zero-width characters (%d) — possible hidden text" % zw, "")
    bd = sum(text.count(c) for c in BIDI_CTRL)
    if bd:
        add("medium", "bidi control characters (%d) — possible trojan-source text" % bd, "")
    for m in re.finditer(PIPE_SH, text):
        add("medium", "piped shell install (curl|bash)", _excerpt(text, m.start(), m.end()))
    if re.search(r"base64\s+(-d|--decode)[^\n]*\|\s*(ba|z)?sh", text):
        add("high", "base64-decoded shell execution", "")
    for rx, label in SECRET_PATTERNS:
        for m in re.finditer(rx, text):
            if m.group(0) in EXAMPLE_SECRETS:
                continue  # canonical docs placeholder, not a leak
            add("high", "leaked secret: " + label, "[redacted]")
            break
    if any(f["kind"].startswith("leaked secret") for f in findings):
        for f in findings:
            f["excerpt"] = "[redacted]"
    return findings


# Directories and filenames that carry instructions aimed at whatever agent
# reads the repo. These are the whole reason `scan` exists, and until 2026-09-21
# it never looked at them — it read the README and top-level files only, so a
# skill pack could ship 40 command files and still report "2 files scanned".
AGENT_CONFIG_PREFIXES = (
    ".claude/", ".agents/", ".cursor/", ".github/copilot", ".codex/", ".gemini/",
    "skills/", "agents/", "commands/", "prompts/", ".windsurf/", ".continue/",
)
AGENT_CONFIG_NAMES = (
    "agents.md", "claude.md", "cursor.md", ".cursorrules", "skill.md",
    "agent.md", "gemini.md", "copilot-instructions.md",
)
AGENT_CONFIG_EXTS = (".md", ".mdx", ".json", ".toml", ".yaml", ".yml", ".txt")


def _is_agent_config(path):
    low = path.lower()
    base = low.rsplit("/", 1)[-1]
    in_dir = low.startswith(AGENT_CONFIG_PREFIXES) or any(
        ("/" + pre) in ("/" + low) for pre in AGENT_CONFIG_PREFIXES
    )
    return base in AGENT_CONFIG_NAMES or (in_dir and low.endswith(AGENT_CONFIG_EXTS))


def _interesting_top_file(name):
    low = name.lower()
    return low.endswith((".md", ".sh", ".bash", ".txt")) or low in (
        "makefile", "dockerfile", "server.json", ".mcp.json", "manifest.json", "setup.py")


def _scan_revision(path, gitlab):
    if gitlab:
        commits = GITLAB.get("/projects/%s/repository/commits?per_page=1" % GITLAB.project_id(path))
        ref = commits[0]["id"]
    else:
        ref = gh("/repos/%s/commits/HEAD" % path)["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise ValueError("missing commit ID")
    return ref


def _scan_candidates(path, gitlab, commit, gaps):
    """Use one immutable inventory for both passes, even on paginated GitLab trees."""
    try:
        data = GITLAB.tree(path, ref=commit) if gitlab else gh(
            "/repos/%s/git/trees/%s?recursive=1" % (path, commit))
        if data.get("truncated"):
            gaps.append("GitLab file tree listing stopped at its page limit" if gitlab else
                        "GitHub truncated the repo file tree")
        inventory = {n["path"]: n.get("size") or 0 for n in data["tree"] if n.get("type") == "blob"}
        if not data.get("truncated"):
            return inventory
    except Exception as e:
        reason = "HTTP %s" % e.code if isinstance(e, urllib.error.HTTPError) else type(e).__name__
        gaps.append("file listing failed (%s)" % reason)
        inventory = {}
    # A failed recursive listing should not suppress readable top-level evidence.
    try:
        rows = GITLAB.top_level(path, ref=commit) if gitlab else gh("/repos/%s/contents/?ref=%s" % (path, commit))
        inventory.update({n["name"]: n.get("size") or 0 for n in rows if n.get("type") == "file"})
    except Exception:
        gaps.append("root listing unavailable")
    return inventory


def _scan_read(path, gitlab, commit, name):
    if gitlab:
        return GITLAB.file_text(path, name, ref=commit, limit=300001, strict=True)
    if GHTOK:
        endpoint = "/repos/%s/contents/%s?ref=%s" % (path, urllib.parse.quote(name), commit)
        with GITHUB.open(endpoint, ua=UA, token=GHTOK, accept="application/vnd.github.raw+json") as r:
            return bounded_read(r, 300001).decode("utf-8", "strict")
    url = "https://raw.githubusercontent.com/%s/%s/%s" % (path, commit, urllib.parse.quote(name))
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return bounded_read(r, 300001).decode("utf-8", "strict")


def _scan_files(path, gitlab, commit, full, gaps, omitted):
    inventory = _scan_candidates(path, gitlab, commit, gaps)
    return _selected_text(inventory, lambda name: _scan_read(path, gitlab, commit, name),
                          gitlab, full, gaps, omitted)


def _selected_text(inventory, read, gitlab, full, gaps, omitted, *, local=False):
    agents, docs = [], []
    for name, size in inventory.items():
        agent = _is_agent_config(name)
        doc = ("/" not in name and _interesting_top_file(name)) or re.fullmatch(
            r"(?:(?:\.github|docs)/)?readme(?:\.[^/]+)?", name, re.I)
        if size > 300000 and (agent or doc):
            omitted.append({"path": name, "reason": "too large to read"})
            continue
        if agent:
            agents.append(name)
        if doc:
            docs.append(name)
    docs.sort(key=lambda n: (n.lower() not in ("readme", "readme.md"), n))
    agents.sort(reverse=not gitlab, key=lambda n: (inventory[n], n))
    # A root instruction file can qualify in both passes. Read it exactly once.
    chosen = set(docs[:8] + agents[:40])
    if not full:
        omitted.extend({"path": n, "reason": "file limit"} for n in sorted(set(docs + agents) - chosen))
    seen = set()
    for names, limit, category in [(agents, 40, "agent instruction"), (docs, 8, "documentation and script")]:
        selected = [n for n in (names if full else names[:limit]) if n not in seen]
        seen.update(selected)
        if not full and any(n not in chosen for n in names):
            gaps.append("only %d of %d %s files selected" %
                        (sum(n in chosen for n in names), len(names), category))
        failed = 0
        for name in selected:
            try:
                text = read(name)
            except (OSError, ValueError, http.client.HTTPException):
                failed += 1
                omitted.append({"path": name, "reason": "read or decoding failed" if local else "download or decoding failed"})
                continue
            received = len(text.encode("utf-8"))
            if inventory[name] and received != inventory[name]:
                failed += 1
                omitted.append({"path": name, "reason": "size mismatch"})
                continue
            if received > 300000:
                omitted.append({"path": name, "reason": "too large to read"})
                continue
            if not full and len(text) > 200000:
                omitted.append({"path": name, "reason": "cut at 200000 characters"})
                text = text[:200000]
            yield name, text
        if failed:
            gaps.append("%d of %d %s files could not be %s" % (
                failed, len(selected), category, "read" if local else "downloaded"))
    for reason in ("too large to read", "cut at 200000 characters"):
        count = sum(o["reason"] == reason for o in omitted)
        if count:
            gaps.append("%d file(s) %s" % (count, reason))


def _installer_key(name, text):
    """Only group an unambiguous, literal install example in prose. Never fetch its URL."""
    matches = list(re.finditer(PIPE_SH, text))
    if len(matches) != 1:
        return None
    m = matches[0]
    line = text[text.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0].strip()
    if name.lower().endswith((".sh", ".bash")):
        if not line.startswith("# Usage: "):
            return None
        line = line[len("# Usage: "):]
    elif not name.lower().endswith((".md", ".mdx", ".txt")):
        return None
    if line != m.group() or not re.fullmatch(
            r"(?:curl|wget)(?: +-[a-zA-Z]+)* +https://[a-zA-Z0-9./_:-]+ *\| *(?:sudo +)?(?:ba|z)?sh", line):
        return None
    return re.sub(r"(https://raw\.githubusercontent\.com/[^/ ]+/[^/ ]+/)refs/heads/", r"\1", line)


def _why_unread(slug):
    """Name the actual reason a scan read nothing, instead of guessing."""
    provider, path = _target(slug)
    if provider is GITLAB:
        try:
            GITLAB.get("/projects/%s" % GITLAB.project_id(path))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ("Project not found: check the gitlab.com URL. Private projects need a GITLAB_TOKEN "
                        "that can read them. This is NOT a clean result.")
            if e.code in (403, 429):
                return "GitLab rate limit reached. This is NOT a clean result. Set GITLAB_TOKEN and re-run."
        except Exception:
            pass
        return ("Scan could not read any files from this project. This is NOT a clean result. "
                "Set GITLAB_TOKEN and re-run.")
    try:
        gh("/repos/%s" % slug)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ("Repo not found: check owner/name. Private repos need a GITHUB_TOKEN that can "
                    "read them. This is NOT a clean result.")
        if e.code in (403, 429):
            return ("GitHub rate limit reached. This is NOT a clean result. Set GITHUB_TOKEN "
                    "and re-run.")
    except Exception:
        pass
    return ("Scan could not read any files from this repo. This is NOT a clean result. "
            "Set GITHUB_TOKEN and re-run.")


def safety_scan(slug, full=False):
    provider, path = _target(slug)
    gitlab = provider is GITLAB
    gaps, omitted = [], []
    try:
        commit = _scan_revision(path, gitlab)
    except (OSError, ValueError, TypeError, IndexError, KeyError, http.client.HTTPException):
        commit = None
        gaps.append("could not resolve a commit")
    texts = _scan_files(path, gitlab, commit, full, gaps, omitted) if commit else ()
    return _scan_summary(texts, commit, full, gaps, omitted, lambda: _why_unread(slug))


def _scan_summary(texts, commit, full, gaps, omitted, unread, *, private=False):
    findings, groups = [], {}
    files_scanned = 0
    for name, text in texts:
        files_scanned += 1
        for f in scan_text(name, text):
            key = None
            if f.get("kind", "").startswith("piped shell"):
                key = _installer_key(name, text)
                f["line"] = text.count("\n", 0, re.search(PIPE_SH, text).start()) + 1
            f["group"] = groups.setdefault(key or len(findings), len(groups) + 1)
            if private:
                f.pop("excerpt", None)
            findings.append(f)
    weights = {"high": 40, "medium": 15, "low": 5}
    unique = {f["group"]: weights[f["severity"]] for f in findings}
    level = max((f["severity"] for f in findings), key=weights.get, default="clean")
    complete = bool(files_scanned) and not gaps and not omitted
    note = "Heuristic assessment of selected text files. A scan cannot certify safety."
    if not files_scanned:
        note = unread()
        if gaps:
            note += " " + "; ".join(gaps)
    elif not complete:
        note = "Scan incomplete (%s). This is NOT a clean result. %s" % ("; ".join(gaps), note)
    if not complete and level == "clean":
        level = "unknown"
    return {"level": level, "risk": min(100, sum(weights[f["severity"]] for f in findings)),
            "distinct_risk": min(100, sum(unique.values())), "concerns": len(groups),
            "commit": commit, "mode": "full" if full else "quick", "omitted": omitted,
            "findings": findings, "files_scanned": files_scanned,
            "complete": complete, "gaps": gaps, "note": note}


# ── License / resale gate ────────────────────────────────────────────────────
# When the thing you are building gets SOLD, license is not a footnote — it decides
# whether a dependency is usable at all. GitHub reports an SPDX id, "NOASSERTION" for
# anything it cannot classify (which is where BUSL/PolyForm/Elastic/SSPL land), or
# nothing at all for a repo with no LICENSE file.
PERMISSIVE = {"MIT", "MIT-0", "APACHE-2.0", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "BSD-3-CLAUSE-CLEAR",
              "ISC", "UNLICENSE", "0BSD", "ZLIB", "PSF-2.0", "WTFPL", "BSL-1.0", "CC0-1.0"}
WEAK_COPYLEFT = {"MPL-2.0", "LGPL-2.1", "LGPL-3.0", "EPL-2.0", "CDDL-1.0"}
STRONG_COPYLEFT = {"GPL-2.0", "GPL-3.0", "AGPL-3.0", "SSPL-1.0", "OSL-3.0", "EUPL-1.2"}
SOURCE_AVAILABLE_HINT = re.compile(
    r"(business source|BUSL|polyform|elastic license|commons clause|SSPL|"
    r"server side public|fair source|functional source|non-?commercial|CC BY-NC)", re.I)


def license_risk(meta, for_resale=True):
    """Can this be shipped inside something we sell? Facts + a call, never a legal opinion."""
    raw = (meta.get("license") or "").strip()
    up = raw.upper()
    if not for_resale:
        return {"verdict": "n/a", "license": raw or "—",
                "reason": "Resale gate is off (config.commercial.resale = false)."}
    if up in PERMISSIVE:
        return {"verdict": "clear", "license": raw,
                "reason": "Permissive — attribution is normally the only obligation."}
    if up in WEAK_COPYLEFT:
        return {"verdict": "caution", "license": raw,
                "reason": "File-level / linking copyleft. Usually shippable if kept as an "
                          "unmodified dependency, but modifications to ITS files must be "
                          "published. Do not vendor-and-edit."}
    if up in STRONG_COPYLEFT:
        net = " AGPL extends this to users reached over a network, so a hosted service " \
              "counts as distribution." if up == "AGPL-3.0" else ""
        return {"verdict": "blocked", "license": raw,
                "reason": "Strong copyleft — linking it into a proprietary product obliges "
                          "you to release that product's source under the same terms.%s" % net}
    if up in ("NOASSERTION", "OTHER"):
        blob = " ".join(str(meta.get(k, "")) for k in ("desc", "why")) + " " + raw
        if SOURCE_AVAILABLE_HINT.search(blob):
            return {"verdict": "blocked", "license": raw,
                    "reason": "Reads as source-available (BUSL / PolyForm / Elastic / SSPL "
                              "family). These are written specifically to block resale."}
        return {"verdict": "caution", "license": raw,
                "reason": "GitHub could not classify the license — often a custom or "
                          "source-available term. Read LICENSE by hand before shipping it."}
    if not raw or raw == "—":
        return {"verdict": "blocked", "license": "none",
                "reason": "No LICENSE file. No license means no grant: default copyright "
                          "reserves all rights to the author. Not usable in a sold product."}
    return {"verdict": "caution", "license": raw,
            "reason": "Unrecognized license id — read it before shipping."}


def apply_license(meta):
    """Fold resale risk into the verdict. Like safety: it can downgrade, never upgrade."""
    d, lic = meta.get("dossier"), meta.get("commercial")
    if not d or not lic or lic["verdict"] in ("clear", "n/a"):
        return
    if lic["verdict"] == "blocked" and d.get("verdict") == "GO":
        d["verdict"] = "MAYBE"
        d["recommendation"] = ("⚠ LICENSE (%s): %s Fine to study or self-host; NOT shippable "
                               "inside something you sell. " % (lic["license"], lic["reason"])
                               ) + str(d.get("recommendation", ""))
    elif lic["verdict"] == "caution":
        if d.get("verdict") == "GO" and str(lic["license"]).upper() in ("NOASSERTION", "OTHER"):
            # You can't know you're allowed to ship a license nobody has identified.
            d["verdict"] = "MAYBE"
        d["recommendation"] = ("⚠ LICENSE (%s): %s " % (lic["license"], lic["reason"])
                               ) + str(d.get("recommendation", ""))


def apply_archived_unknown(meta):
    """GitLab hides `archived` from callers without a token. Unknown is not 'active': cap a GO at MAYBE."""
    d = meta.get("dossier")
    if not d or meta.get("archived") is not None:
        return
    if d.get("verdict") == "GO":
        d["verdict"] = "MAYBE"
    d["recommendation"] = ("⚠ ARCHIVED STATUS UNKNOWN: the host did not say whether this project is "
                           "archived. Set GITLAB_TOKEN and re-run. ") + str(d.get("recommendation", ""))


def apply_safety(meta):
    """Fuse the safety level into the dossier verdict — findings downgrade, never upgrade."""
    d, s = meta.get("dossier"), meta.get("safety")
    if not d or not s:
        return
    if s["level"] == "high" and d.get("verdict") != "SKIP":
        d["verdict"] = "SKIP"
        d["recommendation"] = ("⚠ SAFETY: high-risk findings (see safety scan) — verdict "
                               "downgraded to SKIP. ") + str(d.get("recommendation", ""))
    elif (s["level"] == "unknown" or s.get("complete") is False) and d.get("verdict") == "GO":
        # Unread files cap a GO whatever the findings in the files that were read: low and medium included.
        d["verdict"] = "MAYBE"
        why = ("scan incomplete (%s)" % "; ".join(s["gaps"]) if s.get("gaps")
               else "scan read zero files (rate limit or missing repo)")
        d["recommendation"] = ("⚠ SAFETY: %s — verdict capped at MAYBE until a full scan runs. "
                               % why) + str(d.get("recommendation", ""))
    elif s["level"] == "medium" and d.get("verdict") == "GO":
        d["verdict"] = "MAYBE"
        d["recommendation"] = ("⚠ SAFETY: medium-risk findings (see safety scan) — verdict "
                               "capped at MAYBE. ") + str(d.get("recommendation", ""))


# ── Dossier + plan (LLM) ──────────────────────────────────────────────────────
DOSSIER_SYSTEM = (
    "You are a software integration analyst. Given a GitHub repo and THIS project's "
    "profile, FIRST classify the repo's KIND, then decide how/whether to adopt it. "
    "Not every repo is installable code. Output ONLY a JSON object with string fields: "
    "kind (tool/library/mcp-server/app/framework/model/dataset/aggregate-list/reference/"
    "config-dotfiles/other), adopt_as (integrate/discovery-source/mine-for-candidates/"
    "reference-only/skip), what, relevance (to THIS project specifically), integration "
    "(how to adopt it the way adopt_as says), enhancement, feasibility (does it run on "
    "the given hardware; 'n/a — nothing to run' for non-code), improvements (how the "
    "adopter could make it better; 'n/a' if not code), build_vs_integrate (integrate vs "
    "build our own, with reasoning), cost (rough: output tokens, time, agents + upkeep), "
    "recommendation, verdict (GO/MAYBE/SKIP). Clear Language, no markdown, no backticks."
)
PLAN_SYSTEM = (
    "You are a software integration engineer. Produce a concrete, SAFE plan to add this "
    "repo to the project. Output ONLY JSON with string fields: summary, install_method "
    "(prefer a pinned release with checksum verification; AVOID curl|bash and say why), "
    "steps (array), files_touched (array), gitignore (array), secrets_needed (array), "
    "smoke_test (array), rollback, risks (array), effort, verdict (GO/HOLD). Never commit "
    "to main — open a PR. No markdown, no backticks."
)


def _cache(slug, kind):
    os.makedirs(CACHE, exist_ok=True)
    return os.path.join(CACHE, "%s.%s.json" % (slug.replace("/", "_"), kind))


def make_dossier(meta, specs):
    cp = _cache(meta["id"], "dossier")
    if os.path.exists(cp) and os.path.getsize(cp) > 0:
        try:
            with open(cp) as cache_file:
                cached = json.load(cache_file)
            # Older versions cached the no-LLM placeholder; never serve it as a real dossier.
            if not (cached.get("scores_only") or "No LLM configured" in str(cached.get("recommendation", ""))):
                return cached
        except Exception:
            pass
    q = ("PROJECT: %s\n\nHARDWARE: %s, %s cores, %s GB RAM, %s free, %s.\n\nREPO: %s\n%s\n"
         "License: %s · Language: %s · Stars: %s · Contributors: %s · Latest release: %s\n"
         "Topics: %s\n\nWrite the dossier as JSON." % (
             PROFILE, specs["chip"], specs["cores"], specs["ram_gb"], specs["disk_free"],
             specs["os"], meta["id"], meta.get("desc", ""), meta.get("license", ""),
             meta.get("language", ""), meta.get("stars", 0), meta.get("contributors", 0),
             meta.get("latest_release", "—"), ", ".join(meta.get("topics", [])[:10])))
    out = llm(DOSSIER_SYSTEM, q, timeout=180)
    d = _json_from(out)
    if not d:
        # No usable LLM answer: decide from the scores, and don't cache it, so configuring
        # an LLM later produces the real dossier instead of this placeholder.
        return {"verdict": _score_verdict(meta), "what": meta.get("desc", ""), "scores_only": True,
                "recommendation": out[:400] or "Scores only (no AI write-up). Set an LLM backend "
                "in config.json for the full dossier."}
    try:
        with open(cp, "w") as cache_file:
            json.dump(d, cache_file, indent=2)
    except Exception:
        pass
    return d


def _score_verdict(meta):
    """GO / MAYBE / SKIP from the heuristic alone — the same thresholds the MCP server uses."""
    overall = (meta.get("scores") or {}).get("overall", 0)
    return "SKIP" if meta.get("archived") else "GO" if overall >= 68 else \
        "MAYBE" if overall >= 45 else "SKIP"


def make_plan(meta, specs):
    q = ("PROJECT: %s\n\nHARDWARE: %s, %s GB RAM, %s.\n\nREPO: %s\n%s\nLicense: %s · Lang: %s\n\n"
         "Write the integration plan as JSON." % (
             PROFILE, specs["chip"], specs["ram_gb"], specs["os"], meta["id"],
             meta.get("desc", ""), meta.get("license", ""), meta.get("language", "")))
    plan = _json_from(llm(PLAN_SYSTEM, q, timeout=200, safe_errors=True)) or \
        {"summary": "No LLM configured — set one in config.json.", "verdict": "HOLD", "steps": []}
    # Honesty guard: "avoid curl|bash" is a request to the model, not a guarantee. Verify it and
    # downgrade to HOLD if a piped-shell install slipped through, so we never present it as safe.
    blob = " ".join(str(plan.get(k, "")) for k in ("install_method", "summary")) + " " \
        + " ".join(str(s) for s in (plan.get("steps") or []))
    if re.search(r"(curl|wget)[^\n|]*\|\s*(sudo\s+)?(ba)?sh", blob):
        plan.setdefault("risks", [])
        if isinstance(plan["risks"], list):
            plan["risks"].insert(0, "⚠ This plan contains a piped curl|bash install — do NOT run it "
                                    "unverified. Pin a release and verify a checksum instead.")
        plan["verdict"] = "HOLD"
    return plan


# ── Store I/O ─────────────────────────────────────────────────────────────────
STORE_LOCK = OUT + ".lock"


@contextlib.contextmanager
def _flock(timeout=180):
    """Exclusive advisory lock on the store. Two concurrent `evaluate` runs used to
    read-modify-write the same file and the loser's records vanished."""
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    fh = open(STORE_LOCK, "a+")
    deadline = time.time() + timeout
    try:
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    raise TimeoutError("store lock still held after %ds — is another "
                                       "repohunter run stuck?" % timeout)
                time.sleep(0.25)
        yield
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def _load_store():
    if os.path.exists(OUT):
        try:
            with open(OUT) as store_file:
                return json.load(store_file)
        except Exception:
            pass
    return {"repos": []}


def _write_store(store, specs=None):
    """Serialize the store atomically. Caller must already hold the lock."""
    store["repos"].sort(key=lambda x: (x.get("scores") or {}).get("overall", 0), reverse=True)
    store.update({"schema": STORE_SCHEMA, "generated": NOW, "count": len(store["repos"])})
    if specs:
        store["machine"] = specs
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    # Write-then-rename: a crash mid-write leaves the old store intact instead of a
    # half-written file that fails to parse on the next load.
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(OUT) or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(store, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, OUT)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise


def _save_store(store, specs=None):
    with _flock():
        _write_store(store, specs)


@contextlib.contextmanager
def store_txn(specs=None):
    """Read-modify-write the store under one lock. Do NOT do network or LLM work
    inside this block — the lock is held for its whole duration."""
    with _flock():
        store = _load_store()
        yield store
        _write_store(store, specs)


def _find(store, rid):
    return next((x for x in store["repos"] if x["id"].lower() == rid.lower()), None)


def build_one(entry, specs, deep=False):
    slug = entry["slug"] if isinstance(entry, dict) else entry
    meta = fetch_repo(slug)
    if not meta:
        return None
    why = entry.get("why", "") if isinstance(entry, dict) else ""
    meta["category"] = entry.get("category", "Candidate") if isinstance(entry, dict) else "Dropped-in"
    meta["why"] = why
    meta["scores"] = score(meta, why)
    meta["resource_fit"] = resource_fit(meta, specs)
    meta["commercial"] = license_risk(meta, RESALE)
    meta["status"] = "candidate"
    if deep or (isinstance(entry, dict) and entry.get("featured")):
        meta["safety"] = safety_scan(slug)
        meta["dossier"] = make_dossier(meta, specs)
        apply_safety(meta)
        apply_license(meta)
        apply_archived_unknown(meta)
        meta["status"] = "evaluated"
    return meta


def refresh():
    specs = machine_specs()
    seen, repos = set(), []
    for e in list(CFG.get("seed", [])):
        slug = (e.get("slug") if isinstance(e, dict) else e) or ""
        if not slug or slug == "owner/repo" or slug.lower() in seen:
            continue
        seen.add(slug.lower())
        r = build_one(e, specs)
        if r:
            repos.append(r)
            print("  ✓ %-38s overall=%d %s" % (r["id"], r["scores"]["overall"],
                                               "· dossier" if "dossier" in r else ""))
    # Merge workflow state under the lock after fetching, not from a stale pre-fetch snapshot.
    with store_txn(specs) as store:
        for r in repos:
            _carry_over(_find(store, r["id"]), r)
        kept = len(store.get("repos") or []) if not repos else 0
        if repos:
            store["repos"] = repos
    if kept:
        # An empty seed gives refresh nothing to rebuild. Writing that result used to erase
        # every repo the user had checked by hand, with their plans and approvals.
        print("\nNothing to refresh: config.json 'seed' is empty. Kept the %d repo(s) already in %s."
              % (kept, OUT))
        return
    if not repos:
        print("\n⚠  Your store is EMPTY — config.json 'seed' is missing or still the placeholder.")
        print("   Add real repos and re-run, e.g.:  \"seed\": [{\"slug\": \"owner/name\"}]")
        print("   (config.example.json ships a few real ones to start from.)\n")
    print("→ wrote %s (%d repos)" % (OUT, len(repos)))


_GITLAB_URL = re.compile(r"^(?:https?://)?(?:www\.)?gitlab\.com/", re.I)


def _repo_slug(text):
    """owner/name from 'owner/name' or a github.com URL; 'gitlab.com/<path>' for a gitlab.com URL. Only a .git
    that ends a path segment (the clone-URL suffix) is dropped: names like bgorzelic.github.io must reach
    GitHub unchanged."""
    gl = GITLAB.parse_path(text)
    if gl:
        return GITLAB.host + "/" + gl
    s = GITHUB.strip_web_prefix(text or "").strip("/")
    return re.sub(r"\.git(?=/|$)", "", s)


def evaluate(slug):
    slug = _repo_slug(slug)
    specs = machine_specs()
    r = build_one({"slug": slug, "featured": True}, specs, deep=True)
    if not r:
        print("could not resolve %s" % slug); return 1
    with store_txn(specs) as store:
        # Preserve discovery provenance, but bind approval to current evidence.
        _carry_over(_find(store, r["id"]), r)
        store["repos"] = [x for x in store["repos"] if x.get("id") != r["id"]] + [r]
    d, lic, sc = r.get("dossier") or {}, r.get("commercial") or {}, r.get("scores") or {}
    safety, fit = r.get("safety") or {}, r.get("resource_fit") or {}
    print("%s  %s  %s/100" % (r["id"], d.get("verdict", "?"), sc.get("overall", "?")))
    archived = r.get("archived")
    print("  maintenance  %s" % ("ARCHIVED" if archived else
                                 "last push %s%s" % ((r.get("pushed") or "?")[:10],
                                                     "; archived status unknown (set GITLAB_TOKEN)"
                                                     if archived is None else "")))
    print("  license      %s (%s)" % (lic.get("license", "?"), lic.get("verdict", "?")))
    print("  safety       %s, %s file(s) scanned" % (str(safety.get("level", "?")).upper(),
                                                   safety.get("files_scanned", 0)))
    print("  fit          %s" % (fit.get("verdict") or "?"))
    if "relevance" not in sc:
        print("  project fit  not scored: no project in config.json "
              "(https://github.com/bgorzelic/repohunter#quickstart)")
    for line in _signal_lines(slug, r.get("language"), r.get("pushed")):
        print(line)
    if d.get("recommendation"):
        print("  → %s" % str(d["recommendation"])[:300])
    print("  (saved to %s; `repohunter plan %s` drafts the integration)" % (OUT, r["id"]))
    return 0


def _signal_lines(slug, language, pushed):
    """Adoption, Scorecard and maintainer evidence for `eval` (same checks as the MCP server).
    Informational here: the CLI verdict comes from the dossier and is not changed."""
    import repohunter_mcp as mcp
    from concurrent.futures import ThreadPoolExecutor
    provider, path = _target(slug)
    maint_fn = mcp._gitlab_maintainers if provider is GITLAB else mcp.maintainer_signals
    with ThreadPoolExecutor(max_workers=3) as pool:
        fa = pool.submit(mcp.adoption_signals, path, language, provider.host)
        fc = pool.submit(mcp.scorecard_signal, path, provider.host)
        fm = pool.submit(maint_fn, path, pushed)
        adopt, card, maint = (mcp._signal_result(f, n) for f, n in
                              ((fa, "adoption"), (fc, "scorecard"), (fm, "maintainers")))
    out = []
    if not adopt.get("checked"):
        out.append("  usage        not checked (deps.dev unavailable)")
    elif not adopt.get("packages"):
        out.append("  usage        no registry package with verified provenance")
    for p in adopt.get("packages") or []:
        bits = ["%s:%s" % (p["system"].lower(), p["name"])]
        if p.get("downloads_30d") is not None:
            bits.append("%s downloads/30d" % format(p["downloads_30d"], ","))
        if p.get("dependents") is not None:
            bits.append("%s dependents of %s" % (format(p["dependents"], ","), p.get("default_version")))
        if p.get("known_vulns_in_default"):
            bits.append("KNOWN VULNS in %s: %s" % (p["default_version"], ", ".join(p["known_vulns_in_default"])))
        out.append("  usage        " + " · ".join(bits))
    for p in adopt.get("unverified_name_matches") or []:
        bits = ["%s:%s (exact name, UNVERIFIED)" % (p["system"].lower(), p["name"])]
        if p.get("downloads_30d") is not None:
            bits.append("%s downloads/30d" % format(p["downloads_30d"], ","))
        if p.get("known_vulns_in_default"):
            bits.append("known vulns in %s: %s" % (p["default_version"], ", ".join(p["known_vulns_in_default"])))
        out.append("  unverified   " + " · ".join(bits))
    claims = adopt.get("unverified_claims") or {}
    if claims.get("count"):
        out.append("  claims       %d other package(s) name this repo without verified provenance (e.g. %s)" % (
            claims["count"], ", ".join(claims.get("examples", [])[:3]) or "-"))
    if maint.get("commits_sampled") == 0:
        out.append("  bus factor   no human commits in %s days" % maint["window_days"])
    elif maint.get("bus_factor") is not None:
        out.append("  bus factor   %s (%s active authors in the last %s human commits sampled, %s days)" % (
            maint["bus_factor"], maint["active_authors"], maint["commits_sampled"], maint["window_days"]))
    resp = maint.get("responsiveness") or {}
    if "answered_or_closed_share" in resp:
        out.append("  responsive   %d%% of %d recent issues/PRs answered or closed" % (
            round(resp["answered_or_closed_share"] * 100), resp["sampled"]))
    if card.get("published"):
        out.append("  scorecard    %s/10 OpenSSF (%s)" % (card.get("score"), card.get("date")))
    elif card.get("checked"):
        out.append("  scorecard    not published")
    for f in adopt["flags"] + card["flags"] + maint["flags"]:
        out.append("  ! %s" % f["kind"])
    return out


def _evidence_fingerprint(repo):
    """Conservative evidence identity; discovery/workflow metadata is not evidence."""
    excluded = {"integration", "category", "why", "sources", "status", "featured"}
    evidence = {k: v for k, v in repo.items() if k not in excluded}
    payload = json.dumps({"schema": 1, "repo": evidence, "project": PROFILE},
                         sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _stale_integration(ig):
    return {"status": "stale", "plan": ig.get("plan"),
            "reason": "Evidence changed or the old plan has no evidence binding. Generate a new plan.",
            "updated": int(time.time())}


def _carry_over(old, new):
    """Copy provenance from an existing store record onto a re-evaluated one."""
    if not old:
        return new
    for k in ("category", "why", "sources"):
        if old.get(k) and not (k == "category" and old[k] == "Dropped-in"):
            new[k] = old[k]
    ig = old.get("integration") or {}
    if ig:
        new["integration"] = (dict(ig) if ig.get("evidence_fingerprint") ==
                              _evidence_fingerprint(new) else _stale_integration(ig))
    return new


def plan_mode(slug):
    rid = _repo_slug(slug)
    with store_txn() as store:
        repo = _find(store, rid)
        if not repo:
            print("not in store: %s" % rid); return 1
        specs = store.get("machine") or machine_specs()
        fingerprint = _evidence_fingerprint(repo)
        request_id = uuid.uuid4().hex
        repo["integration"] = {"status": "planning", "updated": int(time.time()),
                               "evidence_fingerprint": fingerprint, "request_id": request_id}
        snapshot = dict(repo)
    # make_plan calls an LLM — minutes, sometimes. Do it OUTSIDE the lock, then
    # re-open the store to write the result.
    try:
        plan = make_plan(snapshot, specs)
    except Exception:   # Exceptions may contain request bodies or credentials: never persist them.
        with store_txn() as store:
            repo = _find(store, rid)
            if repo is not None and (repo.get("integration") or {}).get("request_id") == request_id:
                repo["integration"] = {"status": "error", "error_code": "PLANNER_FAILED",
                                       "error": "Planner failed. Check the local model configuration and retry.",
                                       "updated": int(time.time())}
        print("plan error: PLANNER_FAILED. Check the local model configuration and retry."); return 1
    with store_txn() as store:
        repo = _find(store, rid)
        if repo is None:
            print("not in store: %s" % rid); return 1
        ig = repo.get("integration") or {}
        if ig.get("request_id") != request_id:
            print("plan superseded; generate or review the current plan"); return 1
        if _evidence_fingerprint(repo) != fingerprint:
            repo["integration"] = _stale_integration(ig)
            print("plan stale: evidence changed; generate a new plan"); return 1
        repo["integration"] = {"status": "planned", "plan": plan,
                               "evidence_fingerprint": fingerprint, "updated": int(time.time())}
    print("planned %s" % rid); return 0


def _display_path(name):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in name)


def scan_mode(slug, as_json=False, full=False):
    slug = _repo_slug(slug)
    return _print_scan(slug, safety_scan(slug, full=full), as_json)


def _print_scan(slug, s, as_json):
    if as_json:
        print(json.dumps({"repo": slug, **s}, indent=2)); return 0
    icon = {"clean": "✓", "low": "·", "medium": "⚠", "high": "✗",
            "unknown": "?"}[s["level"]]
    print("%s %s — %s risk · %d file(s) scanned · %s" % (
        icon, _display_path(slug), s["level"].upper(), s["files_scanned"], s["commit"] or ("tracked files on disk" if s.get("source") == "tracked-worktree" else "revision unavailable")))
    if s["files_scanned"]:
        print("  Grouped concerns %d (%d/100) · Raw findings %d (%d/100)" % (
            s["concerns"], s["distinct_risk"], len(s["findings"]), s["risk"]))
    if s["complete"]:
        print("  All eligible files scanned.")
    for f in s["findings"]:
        location = _display_path(f["file"]) + (":%d" % f["line"] if "line" in f else "")
        print("  #%d [%s] %s — %s" % (f["group"], f["severity"], location, f["kind"]))
    for item in s["omitted"]:
        print("  Incomplete · %s — %s" % (_display_path(item["path"]), item["reason"]))
    if s["mode"] == "quick" and any(o["reason"] == "file limit" or o["reason"].startswith("cut") for o in s["omitted"]):
        print("  Retry with --full to include all eligible files.")
    print("  (%s)" % s["note"])
    return 0


def decide_mode(slug, decision):
    if decision not in ("approve", "reject"):
        print("decision must be approve or reject"); return 1
    rid = _repo_slug(slug)
    with store_txn() as store:
        repo = _find(store, rid)
        if not repo:
            print("not in store: %s" % rid); return 1
        ig = repo.get("integration") or {}
        if decision == "approve" and (ig.get("status") not in ("planned", "approved")
                                      or not ig.get("plan")
                                      or ig.get("evidence_fingerprint") != _evidence_fingerprint(repo)):
            repo["integration"] = _stale_integration(ig)
            print("approval refused: generate and review a current plan"); return 1
        repo["integration"] = {"status": "approved" if decision == "approve" else "evaluated",
                               "plan": ig.get("plan"), "updated": int(time.time()),
                               "evidence_fingerprint": ig.get("evidence_fingerprint")}
        status = repo["integration"]["status"]
    print("%s -> %s" % (rid, status if decision == "approve" else "rejected (back to evaluated, plan kept)"))
    return 0


# ── YouTube ingest (optional; needs yt-dlp) ───────────────────────────────────
YT_BIN = os.environ.get("REPOHUNTER_YTDLP", os.path.join(HERE, "yt-venv", "bin", "yt-dlp"))
YT_EXTRACT = ("Extract the GitHub repositories a video recommends. Given the title, "
              "description and transcript, output ONLY a JSON array of 'owner/repo' "
              "strings actually referenced. No prose.")


def _strip_vtt(v):
    out = []
    for ln in v.splitlines():
        ln = ln.strip()
        if not ln or ln == "WEBVTT" or "-->" in ln or ln.startswith(("Kind:", "Language:", "NOTE")):
            continue
        ln = re.sub(r"<[^>]+>", "", ln)
        if ln and (not out or out[-1] != ln):
            out.append(ln)
    return " ".join(out)[:6000]


def _is_youtube_url(url):
    """Real hostname check — a bare 'youtu' substring test lets a hostile URL through."""
    from urllib.parse import urlparse
    try:
        p = urlparse((url or "").strip())
    except Exception:
        return False
    host = (p.hostname or "").lower()
    return p.scheme in ("http", "https") and host in (
        "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be")


def ingest_video(url):
    import tempfile, glob
    if not _is_youtube_url(url):
        print("refusing non-YouTube URL: %r" % (url or "")[:80]); return 1
    ytbin = YT_BIN if os.path.exists(YT_BIN) else "yt-dlp"
    td = tempfile.mkdtemp()
    try:
        info = json.loads(subprocess.check_output(
            [ytbin, "--skip-download", "--dump-json", "--no-warnings", "--", url], text=True, timeout=120))
    except Exception as e:
        print("could not fetch video (%s) — is yt-dlp installed?" % str(e)[:60]); return 1
    title = info.get("title", "(video)")
    text = info.get("description", "") or ""
    try:
        subprocess.run([ytbin, "--skip-download", "--write-auto-subs", "--sub-lang", "en.*",
                        "--sub-format", "vtt", "-o", os.path.join(td, "v"), "--no-warnings", "--", url],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        for f in glob.glob(os.path.join(td, "*.vtt")):
            text += "\n" + _strip_vtt(open(f, encoding="utf-8", errors="ignore").read()); break
    except Exception:
        pass
    slugs = set(re.sub(r"\.git$", "", m).rstrip("/.").lower()
                for m in re.findall(r"github\.com/([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+)", text))
    for s in (_json_from(llm(YT_EXTRACT, "Title: %s\n\n%s" % (title, text[:9000]), 120), "[", "]") or []):
        if isinstance(s, str) and s.count("/") == 1:
            slugs.add(s.strip().lower())
    specs = machine_specs()
    src = {"type": "youtube", "title": title, "url": url, "id": info.get("id", "")}
    known = {x["id"].lower() for x in _load_store()["repos"]}
    wanted, fetched = [], []
    for slug in sorted(slugs):
        slug = re.sub(r"[^A-Za-z0-9_./\-]", "", slug)
        if slug.count("/") != 1 or slug.endswith("/"):
            continue
        wanted.append(slug)
        if slug in known:
            continue
        # Network work happens BEFORE the lock — holding it across N GitHub calls
        # would block every other repohunter process for minutes.
        meta = fetch_repo(slug)
        if not meta:
            continue
        meta.update({"category": "From a video", "why": "Recommended in: %s" % title,
                     "scores": score(meta, title), "resource_fit": resource_fit(meta, specs),
                     "status": "candidate", "sources": [src]})
        fetched.append(meta)
    added = 0
    with store_txn(specs) as store:
        have = {x["id"].lower(): x for x in store["repos"]}
        for slug in wanted:  # re-check under the lock; another run may have added it
            if slug in have:
                have[slug].setdefault("sources", [])
                if not any(x.get("id") == src["id"] for x in have[slug]["sources"]):
                    have[slug]["sources"].append(src)
        for meta in fetched:
            if meta["id"].lower() in have:
                continue
            store["repos"].append(meta); have[meta["id"].lower()] = meta; added += 1
            print("  + %s" % meta["id"].lower())
    print("→ ingested %d repo(s) from: %s" % (added, title)); return 0


# ── Standalone server ─────────────────────────────────────────────────────────
_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def _local_request_error(headers, port, post=True):
    """(status, message) when a request to the local API must be refused, else None.

    The API has no auth and sends no CORS headers, so a web page can still reach it with a "simple" POST
    (text/plain body, no preflight) or by DNS rebinding. Require a loopback Host, a same-origin Origin when
    the browser sends one, and a JSON body, which a cross-site page cannot send without a preflight.
    """
    from urllib.parse import urlsplit

    def loopback(netloc):
        try:
            u = urlsplit("//" + netloc)
            return u.hostname in _LOOPBACK_HOSTS and u.port == port
        except ValueError:
            return False

    if not loopback(headers.get("Host") or ""):
        return 403, "bad Host"
    if not post:
        return None
    origin = headers.get("Origin")
    if origin is not None:
        try:
            o = urlsplit(origin)
        except ValueError:
            return 403, "cross-origin request refused"
        if o.scheme != "http" or not loopback(o.netloc):
            return 403, "cross-origin request refused"
    if (headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
        return 415, "Content-Type must be application/json"
    return None


def serve():
    import http.server
    from urllib.parse import urlparse
    port = int(CFG.get("port", 8130))
    me = os.path.abspath(__file__)

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj=None, ctype="application/json", raw=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            # No CORS: the UI is served from this same origin, so it needs no cross-origin grant.
            # A wildcard here would let ANY website drive your local API. Keep it same-origin only.
            body = raw if raw is not None else json.dumps(obj or {}).encode()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self._send(204, raw=b"")

        def _refuse(self, post):
            err = _local_request_error(self.headers, port, post=post)
            if err:
                self._send(err[0], {"error": err[1]})
            return bool(err)

        def do_GET(self):
            if self._refuse(post=False):
                return
            path = urlparse(self.path).path
            if path in ("/", "/store.html"):
                return self._send(200, raw=open(os.path.join(HERE, "store.html"), "rb").read(),
                                  ctype="text/html")
            if path == "/repostore.json":
                data = open(OUT, "rb").read() if os.path.exists(OUT) else b'{"repos":[]}'
                return self._send(200, raw=data)
            if path in ("/logo.svg", "/favicon.ico"):
                lp = os.path.join(HERE, "logo.svg")
                if os.path.exists(lp):
                    return self._send(200, raw=open(lp, "rb").read(), ctype="image/svg+xml")
            return self._send(404, {"error": "not found"})

        def _spawn(self, *args):
            subprocess.Popen([sys.executable, me, *args],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def do_POST(self):
            if self._refuse(post=True):
                return
            path = urlparse(self.path).path
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except Exception:
                return self._send(400, {"error": "bad json"})
            if path == "/api/repo/queue":
                u = (body.get("url") or "").strip()
                m = re.search(r"github\.com/([^/\s]+/[^/\s#?]+)", u) or re.match(r"^([\w.\-]+/[\w.\-]+)$", u)
                if not m:
                    return self._send(400, {"error": "owner/repo or github URL"})
                self._spawn("evaluate", _repo_slug(m.group(1)))
                return self._send(200, {"queued": True})
            if path == "/api/repo/ingest-video":
                if not _is_youtube_url(body.get("url") or ""):
                    return self._send(400, {"error": "a valid youtube.com / youtu.be URL is required"})
                self._spawn("ingest-video", body["url"]); return self._send(200, {"queued": True})
            if path == "/api/repo/integrate":
                self._spawn("plan", body.get("id", "")); return self._send(200, {"queued": True})
            if path == "/api/repo/plan-decision":
                if body.get("decision") in ("approve", "reject"):
                    self._spawn("decide", body.get("id", ""), body["decision"])
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    print("RepoHunter → http://127.0.0.1:%d   (Ctrl-C to stop)" % port)
    http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()


def profiles_mode():
    """List the project lenses this config can evaluate against."""
    names = profile_names(CFG)
    if not names:
        print("No named profiles. Using the single \"project\" block: %s"
              % (CFG["project"].get("name") or "(unnamed)"))
        print("\nAdd a \"profiles\" map to config.json to evaluate one repo against "
              "several projects.")
        return 0
    default = CFG.get("default_profile") or names[0]
    for n in names:
        p = (CFG.get("profiles") or {}).get(n) or {}
        mark = "*" if n == (ACTIVE_PROFILE or default) else " "
        print("%s %-16s %s" % (mark, n, (p.get("name") or "")))
    print("\n* = active. Select with --profile <name> or REPOHUNTER_PROFILE.")
    return 0


def trending_mode(argv):
    """Search GitHub for trending repositories."""
    import argparse
    ap = argparse.ArgumentParser(prog="repohunter trending", description="Recently pushed public projects sorted by total stars.")
    ap.add_argument("subject", nargs="?")
    ap.add_argument("--topic", "-t", help="GitHub topic (e.g., machine-learning, llm, rag)")
    ap.add_argument("--language", "-l", help="Programming language (e.g., python, rust)")
    ap.add_argument("--since", choices=["daily", "weekly", "monthly", "yearly"], default="monthly")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--format", choices=["markdown", "json", "html"], default="markdown")
    ap.add_argument("--output", "-o", help="Output file (default: stdout)")
    args = ap.parse_args(argv)
    if not 1 <= args.limit <= 100:
        ap.error("--limit must be between 1 and 100")
    args.topic = args.topic or args.subject
    result = search_trending(args.topic, args.language, args.since, args.limit)
    if "error" in result:
        sys.stderr.write("GitHub search failed. Check your connection and API rate limit.\n")
        return 1
    report = generate_report(result, args.format, f"Trending: {args.topic or 'all'} ({args.since})")
    if args.output:
        with open(args.output, "w", encoding="utf-8") as output:
            output.write(report)
        print(f"Written to {args.output}")
    else:
        print(report)
    return 0


def report_mode(argv):
    """Generate a report from JSON data (stdin or file)."""
    import argparse, sys
    ap = argparse.ArgumentParser(prog="repohunter report")
    ap.add_argument("input", nargs="?", default="-", help="Input JSON file or - for stdin")
    ap.add_argument("--format", choices=["markdown", "json", "html"], default="markdown")
    ap.add_argument("--output", "-o", help="Output file (default: stdout)")
    ap.add_argument("--title", help="Report title")
    ap.add_argument("--compare", metavar="EARLIER.json", help="Embed an earlier map in an HTML map report")
    args = ap.parse_args(argv)
    try:
        if args.input == "-":
            data = json.load(sys.stdin)
        else:
            with open(args.input, encoding="utf-8") as source:
                data = json.load(source)
    except (OSError, ValueError):
        ap.error("Cannot read input. Supply a valid JSON file or pipe JSON to stdin.")
    try:
        baseline = None
        if args.compare is not None:
            if args.format != "html":
                ap.error("--compare requires --format html and two map exports.")
            with open(args.compare, "rb") as source:
                raw = source.read(50 * 1024 * 1024 + 1)
            if len(raw) > 50 * 1024 * 1024:
                ap.error("Comparison map exceeds 50 MB.")
            baseline = json.loads(raw.decode("utf-8"))
            if not isinstance(baseline, dict):
                ap.error("Expected a RepoHunter map for --compare.")
        report = generate_report(data, args.format, args.title, baseline=baseline)
    except OSError:
        ap.error("Cannot read comparison map.")
    except (TypeError, ValueError, AttributeError, KeyError):
        ap.error("Unrecognized report data. Use a complete map or trending JSON export.")
    if args.output:
        with open(args.output, "w", encoding="utf-8") as output:
            output.write(report)
        print(f"Written to {args.output}")
    else:
        print(report)
    return 0


START = """RepoHunter — reuse, don't reinvent.

Four things you can do right now:

  1. Check a repo before you use it
       repohunter fastapi/fastapi
     (a GitHub link works too)

  2. See a codebase as a 3-D map
       repohunter explore                       the folder you are in
       repohunter explore --github owner/repo   any public repo

  3. Safety-scan a repo before your agent reads it
       repohunter scan owner/repo

  4. Find what is trending
       repohunter trending agents

Before an agent installs a package:  repohunter guard pip install <name>
Something not working:               repohunter doctor

Everything else:  repohunter help      (or the manual: repohunter man)
Short name:       hunt                 (hunt fastapi/fastapi)
"""

USAGE = """RepoHunter — reuse, don't reinvent.

Run `repohunter` with nothing after it for the four-line quick start.
A repo is written owner/name, or paste its GitHub or gitlab.com link.

CHECK A REPO
  repohunter <owner/repo>                same as evaluate
  repohunter evaluate <owner/repo>       full check with a GO / MAYBE / SKIP verdict
  repohunter scan --repo PATH [--full] [--json]       current tracked files, offline
  repohunter scan --github-app OWNER/REPO [--full] [--json]   GitHub sign-in, no content cache
  repohunter scan <owner/repo> [--json] [--full]
                                         scan docs, scripts and agent instructions
                                         --full reads all eligible files up to 300 KB each
  repohunter plan <owner/repo>           draft an integration plan
  repohunter decide <owner/repo> approve|reject

CHECK A PACKAGE NAME
  repohunter guard [--pypi | --npm] <package> [more...] [--json]
                                         does it exist, is the name a near-copy of a popular
                                         one, is it days old, does installing it run code,
                                         is its latest release days old or newly running code
  repohunter guard pip install requests  paste the install line as it is

SEE THE CODE
  repohunter explore [--repo PATH | --github OWNER/REPO | --gitlab GROUP/PROJECT] [--no-open] [--port N] [--trust-repo-typescript]
                                         local 3-D map of file and import evidence
                                         --json prints the evidence instead of serving
                                         --export DIR writes a static copy, --reuse adds code hashes
  repohunter investigate --repo PATH [--live [--no-open]] [--model MODEL] -o investigation.html
                                         cited review, optional --provider NAME --allow-remote
  repohunter diligence (--repo PATH | --github OWNER/REPO | --gitlab GROUP/PROJECT) -o review.html
                                         offline code due diligence
                                         optional --reuse, --compare MAP.json, --audit AUDIT.json,
                                         --prepared-by NAME, --prepared-for NAME
  repohunter report <file|->             generate report from JSON (stdin or file) in md/json/html
  repohunter badge --repo PATH -o badge.svg   static badge for a private README

FIND REPOS
  repohunter trending [topic]            search trending GitHub repos (topic, language, since)
  repohunter <youtube-link>              same as ingest-video
  repohunter ingest-video <youtube-url>  mine a video for the repos it recommends

KEEP AN AGENT IN SCOPE
  repohunter workbench --repo PATH --batch FILE --pin SHA256 --out DIR [--prepare | --watch | --control [--agents FILE] [--no-open]]
                                         isolate approved tasks and recheck committed changes
  repohunter recheck --repo PATH --plan FILE --pin SHA256 -o recheck.html
                                         verify and rescan a committed change against a pinned plan
  repohunter verify-scope --scope FILE [--repo PATH] [--base REF] [--head REF] [--scope-at-base] [--json]
                                         check a change stayed inside a saved agent scope

YOUR OWN LIST
  repohunter refresh                     build the store from your config.json seed
  repohunter serve                       serve the UI + API on http://127.0.0.1:<port>
  repohunter profiles                    list the project lenses in your config

HELP
  repohunter doctor                      check this machine is set up, and say how to fix what is not
  repohunter help                        this list
  repohunter <command> --help            the options of one command
  repohunter --version                   the installed version
  repohunter man [--install | --roff]    the manual; --install makes `man repohunter` work
  hunt ...                               short name for repohunter

Trending options:
  --topic, -t <name>   GitHub topic (e.g., machine-learning, llm, rag, agents)
  --language, -l <lang>  Programming language (e.g., python, rust, typescript)
  --since <period>     daily, weekly, monthly, yearly (default: monthly)
  --limit <n>          Number of results (default: 20)
  --format <fmt>       markdown, json, html (default: markdown)
  --output <file>      Write to file instead of stdout

Report options:
  --format <fmt>       markdown, json, html (default: markdown)
  --output <file>      Write to file instead of stdout
  --title <title>      Report title
  --compare <file>     Embed earlier map JSON in an HTML map report

Global:
  --profile <name>     evaluate against a named profile from config.json
                       (or set REPOHUNTER_PROFILE)
"""

COMMANDS = ("evaluate", "scan", "plan", "decide", "explore", "diligence", "investigate", "report", "badge",
            "trending", "ingest-video", "verify-scope", "recheck", "workbench", "refresh", "serve", "profiles", "help", "man", "guard", "doctor")


_PLAIN_COMMANDS = ("evaluate", "plan", "decide", "ingest-video", "refresh", "serve", "profiles", "doctor", "man")


def _version():
    """The version in pyproject.toml when run from a checkout, else the installed one."""
    try:
        with open(os.path.join(HERE, "pyproject.toml")) as f:
            found = re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.M)
        if found:
            return found.group(1)
    except OSError:
        pass
    try:
        from importlib import metadata
        return metadata.version("repohunter")
    except Exception:
        return "unknown"


def _usage_for(cmd):
    """The lines of USAGE that describe one command, with their indented notes."""
    keep, on = [], False
    for line in USAGE.splitlines():
        if line.startswith("  repohunter "):
            on = line.split()[1] == cmd
        elif not line.startswith("    "):
            on = False
        if on:
            keep.append(line)
    return "\n".join(keep) or USAGE


def _shorthand(argv):
    """`repohunter owner/repo` and `repohunter <youtube link>` mean the obvious command."""
    first = argv[0]
    if first in COMMANDS or first.startswith("-"):
        return argv
    if _is_youtube_url(first):
        return ["ingest-video"] + argv
    if re.match(r"^(https?://(www\.)?github\.com/)?[\w.-]+/[\w.-]+/?$", first) or \
            re.match(r"^(https?://)?gitlab\.com/[\w./-]+$", first):
        return ["evaluate"] + argv
    return argv


def doctor_checks(env=None, which=None, probe=None):
    """Each check is (ok, name, detail, fix). ok None means optional and absent. Pure but for probe."""
    import shutil
    env = os.environ if env is None else env
    which = which or shutil.which
    rows = []
    v = sys.version_info
    rows.append((v >= (3, 9), "Python", "%d.%d.%d" % v[:3], "RepoHunter needs Python 3.9 or newer."))
    rows.append((bool(which("git")), "git", which("git") or "not found",
                 "Install git: the map and the diff views read history through it."))
    token_name = CFG.get("github_token_env") or "GITHUB_TOKEN"
    has_token = bool(env.get(token_name))
    rows.append((True if has_token else None, "GitHub token", "%s is set" % token_name if has_token else
                 "%s is not set" % token_name,
                 "Optional, but without it GitHub allows 60 requests an hour. Create a token with no "
                 "scopes and export it as %s." % token_name))
    if probe is None:
        def probe():
            req = urllib.request.Request("https://api.github.com/rate_limit", headers={
                "User-Agent": UA, **({"Authorization": "Bearer " + env[token_name]} if has_token else {})})
            with urllib.request.urlopen(req, timeout=10) as r:
                core = json.loads(r.read().decode())["resources"]["core"]
            return core["remaining"], core["limit"]
    try:
        remaining, limit = probe()
        rows.append((remaining > 0, "GitHub reachable", "%d of %d requests left this hour" % (remaining, limit),
                     "The hourly limit is used up. Wait, or set %s." % token_name))
    except Exception as e:
        rows.append((False, "GitHub reachable", "no answer (%s)" % type(e).__name__,
                     "Check your network or proxy. If %s is set, check the token is still valid." % token_name))
    rows.append((True if which("node") else None, "Node.js", which("node") or "not found",
                 "Optional: only the TypeScript import reader in the 3-D map uses it."))
    rows.append((True if which("yt-dlp") else None, "yt-dlp", which("yt-dlp") or "not found",
                 "Optional: only `repohunter ingest-video` uses it."))
    return rows


def doctor_mode():
    """`repohunter doctor`: is this machine set up, and what to do about anything that is not."""
    rows = doctor_checks()
    for ok, name, detail, fix in rows:
        print("%s  %-17s %s" % ({True: "ok  ", False: "FAIL", None: "--  "}[ok], name, detail))
        if ok is not True:
            print("      %s" % fix)
    failed = [r for r in rows if r[0] is False]
    print()
    print("The 3-D map and scope checks read your code locally and upload none of it. Repo and package")
    print("checks call GitHub or GitLab, public registries, and the AI model you configured (local by default).")
    print("%d problem(s) to fix." % len(failed) if failed else "Ready. Try:  repohunter fastapi/fastapi")
    return 1 if failed else 0


def man_page():
    """The help text as a roff man page. One source: USAGE, so the two cannot drift."""
    esc = lambda t: t.replace("\\", "\\e").replace("-", "\\-")
    out = ['.TH REPOHUNTER 1 "" "RepoHunter %s" "User Commands"' % _version(), ".SH NAME",
           "repohunter \\- check a repo before you reuse it, and see its code as a map",
           ".SH SYNOPSIS", ".B repohunter", "[\\fIcommand\\fR] [\\fIarguments\\fR]", ".br",
           ".B hunt", "[\\fIcommand\\fR] [\\fIarguments\\fR]", ".SH QUICK START", ".nf"]
    out += [esc(l) for l in START.splitlines()[2:-2]]
    out += [".fi"]
    in_block = False
    for line in USAGE.splitlines()[4:]:
        heading = line.rstrip(":")
        if line and not line.startswith(" ") and (line.isupper() or line.endswith(":")):
            if in_block:
                out.append(".fi")
            out += [".SH " + esc(heading.upper()), ".nf"]
            in_block = True
        elif in_block:
            out.append(esc(line) if line else "")
    out += [".fi", ".SH SEE ALSO", "https://repohunter.dev"]
    return "\n".join(out) + "\n"


def man_mode(a):
    """`repohunter man` opens the manual; --install puts it where `man repohunter` finds it."""
    page = man_page()
    if "--roff" in a:
        sys.stdout.write(page)
        return 0
    if "--install" in a:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        dest = os.path.join(base, "man", "man1")
        os.makedirs(dest, exist_ok=True)
        path = os.path.join(dest, "repohunter.1")
        with open(path, "w") as f:
            f.write(page)
        print("Installed %s\nNow `man repohunter` works. If it does not, add this to your shell profile:\n"
              "  export MANPATH=\"%s:$MANPATH\"" % (path, os.path.dirname(dest)))
        return 0
    import shutil
    if shutil.which("man") and sys.stdout.isatty():
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "repohunter.1")
            with open(path, "w") as f:
                f.write(page)
            if subprocess.call(["man", path]) == 0:
                return 0
    print(USAGE)
    return 0


def main(argv=None):
    """CLI entry point. Also the console_scripts target so `repohunter <cmd>` works."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(START)
        return 0
    argv = _shorthand(argv)
    cmd = argv[0]
    a = argv[1:]
    if cmd in ("version", "--version", "-V"):
        print("repohunter %s" % _version())
        return 0
    if cmd in _PLAIN_COMMANDS and ("--help" in a or "-h" in a):
        # These take no parser of their own. Without this, `serve --help` started the server
        # and `evaluate --help` went looking for a repo called --help.
        print(_usage_for(cmd))
        return 0
    if cmd == "badge":
        from repohunter_explorer.badge import badge_mode
        return badge_mode(a)
    if cmd == "investigate":
        from repohunter_explorer.investigation import investigation_mode
        return investigation_mode(a)
    if cmd == "diligence":
        from repohunter_explorer.report import diligence_mode
        return diligence_mode(a)
    if cmd == "explore":
        from repohunter_explorer import main as explore
        return explore(a)
    if cmd == "help" and a in (["recheck"], ["workbench"]):
        cmd, a = a[0], ["--help"]
    if cmd == "workbench":
        from repohunter_explorer.workbench import main as workbench_main
        return workbench_main(a)
    if cmd == "recheck":
        from repohunter_explorer.recheck import main as recheck_main
        return recheck_main(a)
    if cmd == "verify-scope":
        from repohunter_explorer.verify_scope import main as verify_scope
        return verify_scope(a)
    if cmd == "man":
        return man_mode(a)
    if cmd == "guard":
        import repohunter_guard
        return repohunter_guard.main(a)
    if cmd == "doctor":
        return doctor_mode()
    if cmd in ("help", "-h", "--help"):
        print(USAGE)
        return 0
    if _private_scan(argv):
        from repohunter_explorer.private_scan import run
        return run(a)
    # Strict here even though import-time selection is lenient: scoring a repo against
    # the wrong project is a confidently wrong answer, and those are the expensive kind.
    want = os.environ.get("REPOHUNTER_PROFILE") or _argv_profile(argv)
    if want:
        try:
            resolve_profile(CFG, want)
        except KeyError:
            known = ", ".join(profile_names(CFG)) or "(none defined)"
            sys.stderr.write("error: unknown profile '%s'. Known profiles: %s\n" % (want, known))
            return 2

    if cmd == "scan" and a:
        options = ("--full", "--json")
        targets = [v for v in a if v not in options]
        if len(targets) != 1 or targets[0].startswith("-"):
            sys.stderr.write("Usage: repohunter scan <owner/repo> [--full] [--json]\n")
            return 2
        a = targets + [v for v in a if v in options]
    needs = {"evaluate": 1, "plan": 1, "ingest-video": 1, "decide": 2, "scan": 1, "trending": 0, "report": 0}
    if cmd in needs and len(a) < needs[cmd]:
        line = next((l.strip() for l in USAGE.splitlines() if l.strip().startswith("repohunter " + cmd)), "")
        sys.stderr.write("error: '%s' needs %d argument(s).\n  %s\n" % (cmd, needs[cmd], line))
        return 2
    if cmd in ("evaluate", "plan", "decide", "scan") and _GITLAB_URL.match(a[0]) \
            and not GITLAB.parse_path(a[0]):
        sys.stderr.write("error: not a gitlab.com project URL. Use https://gitlab.com/GROUP/PROJECT "
                         "(subgroups allowed).\n")
        return 2
    fn = {"evaluate": lambda: evaluate(a[0]), "plan": lambda: plan_mode(a[0]),
          "decide": lambda: decide_mode(a[0], a[1]), "ingest-video": lambda: ingest_video(a[0]),
          "scan": lambda: scan_mode(a[0], as_json="--json" in a, full="--full" in a),
          "trending": lambda: trending_mode(a), "report": lambda: report_mode(a),
          "serve": serve, "refresh": refresh, "profiles": profiles_mode}.get(cmd)
    if fn is None:
        import difflib
        near = difflib.get_close_matches(cmd, COMMANDS, n=1)
        hint = "Did you mean `repohunter %s`?" % near[0] if near else "See them all: repohunter help"
        sys.stderr.write("error: unknown command '%s'. %s\n" % (cmd, hint))
        return 2
    return fn() or 0


if __name__ == "__main__":
    sys.exit(main())
