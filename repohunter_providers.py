"""Code hosts RepoHunter reads from.

One place for what is host-specific: API base, auth header, media types, HTTP, rate-limit detection and
web/clone URLs. GitHub is wired into the CLI and MCP server; the GitLab provider reads gitlab.com but is
not reachable from user input yet. New hosts add a provider here rather than hard-coded URLs at call
sites. Stdlib only, like the rest of RepoHunter.
"""
import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class RepoRef:
    """A repository on a code host. `path` is the host's own repo path ('owner/name' on GitHub)."""
    host: str
    path: str

    @property
    def slug(self):
        return self.path


class GitHubProvider:
    name = "github"
    host = "github.com"
    label = "GitHub REST API"
    api_base = "https://api.github.com"
    web_base = "https://github.com"
    JSON = "application/vnd.github+json"
    RAW = "application/vnd.github.raw"
    token_env = "GITHUB_TOKEN"

    def api_url(self, endpoint):
        return self.api_base + endpoint

    def html_url(self, path):
        return self.web_base + "/" + path

    def clone_url(self, path):
        return self.web_base + "/" + path + ".git"

    def strip_web_prefix(self, text):
        """Drop everything up to and including 'github.com/', leaving the repo path and anything after it."""
        return re.sub(r".*github\.com/", "", text)

    def ref(self, path):
        return RepoRef(self.host, path)

    def request(self, endpoint, *, ua, token="", accept=None):
        req = urllib.request.Request(self.api_url(endpoint),
                                     headers={"User-Agent": ua, "Accept": accept or self.JSON})
        if token:
            req.add_header("Authorization", "Bearer " + token)
        return req

    def open(self, endpoint, *, ua, token="", accept=None, timeout=20):
        """urlopen() the API endpoint. Callers own error handling: the CLI and the MCP server differ."""
        return urllib.request.urlopen(self.request(endpoint, ua=ua, token=token, accept=accept),
                                      timeout=timeout)

    def rate_limit_reset(self, http_error):
        """Epoch seconds when the limit resets if this HTTPError is a rate limit, else None."""
        headers = getattr(http_error, "headers", None)
        if http_error.code in (403, 429) and headers is not None \
                and headers.get("X-RateLimit-Remaining") == "0":
            return int(headers.get("X-RateLimit-Reset") or 0)
        return None


class GitLabProvider:
    """gitlab.com (REST API v4). Methods return GitHub-shaped payloads so the scoring and maintenance code
    can read them unchanged. Fields GitLab does not expose to the caller come back as None, never as a
    made-up value: unauthenticated requests do not see `archived`, for instance."""
    name = "gitlab"
    host = "gitlab.com"
    label = "GitLab REST API"
    api_base = "https://gitlab.com/api/v4"
    web_base = "https://gitlab.com"
    token_env = "GITLAB_TOKEN"
    TREE_PAGE = 100

    def __init__(self, ua="RepoHunter", token=None):
        self.ua = ua
        self.token = os.environ.get(self.token_env, "") if token is None else token

    # identity and URLs
    def project_id(self, path):
        """Project path ('group/subgroup/name') URL-encoded as one segment, the form the API accepts as :id."""
        return urllib.parse.quote(path.strip("/"), safe="")

    def api_url(self, endpoint):
        return self.api_base + endpoint

    def html_url(self, path):
        return self.web_base + "/" + path

    def clone_url(self, path):
        return self.web_base + "/" + path + ".git"

    def strip_web_prefix(self, text):
        return re.sub(r".*gitlab\.com/", "", text)

    def ref(self, path):
        return RepoRef(self.host, path)

    # transport
    def request(self, endpoint):
        req = urllib.request.Request(self.api_url(endpoint), headers={"User-Agent": self.ua})
        if self.token:
            req.add_header("PRIVATE-TOKEN", self.token)
        return req

    def get(self, endpoint, want_headers=False, raw=False, limit=None, timeout=20):
        with urllib.request.urlopen(self.request(endpoint), timeout=timeout) as r:
            body = r.read(limit) if limit else r.read()
            data = body.decode("utf-8", "ignore") if raw else json.loads(body.decode("utf-8", "ignore"))
            return (data, dict(r.headers)) if want_headers else data

    def rate_limit_reset(self, http_error):
        headers = getattr(http_error, "headers", None)
        if http_error.code in (403, 429) and headers is not None \
                and headers.get("RateLimit-Remaining") == "0":
            return int(headers.get("RateLimit-Reset") or 0)
        return None

    def count(self, endpoint):
        """Total items behind a list endpoint, from the X-Total header of a one-item page; None if unknown.
        GitLab omits X-Total on very large lists, so None means 'not counted', not zero."""
        sep = "&" if "?" in endpoint else "?"
        _, headers = self.get(endpoint + sep + "per_page=1", want_headers=True)
        total = {k.lower(): v for k, v in headers.items()}.get("x-total")
        return int(total) if total and total.isdigit() else None

    # GitHub-shaped reads
    def repo(self, path):
        pid = self.project_id(path)
        d = self.get("/projects/%s?license=true" % pid)
        lic = d.get("license") or {}
        langs = self._try("/projects/%s/languages" % pid) or {}
        top_lang = max(langs, key=langs.get) if isinstance(langs, dict) and langs else ""
        issues = self._try_count("/projects/%s/issues?state=opened" % pid)
        mrs = self._try_count("/projects/%s/merge_requests?state=opened" % pid)
        open_items = None if issues is None or mrs is None else issues + mrs
        return {
            "full_name": d.get("path_with_namespace", path),
            "name": d.get("path") or path.rsplit("/", 1)[-1],
            "owner": {"login": (d.get("namespace") or {}).get("full_path") or path.rsplit("/", 1)[0]},
            "html_url": d.get("web_url") or self.html_url(path),
            "description": d.get("description") or "",
            "language": top_lang,
            # GitLab's license key is lower-case (mit, apache-2.0); SPDX ids are not guaranteed.
            "license": {"spdx_id": None, "key": lic.get("key"), "name": lic.get("name")} if lic else None,
            "stargazers_count": d.get("star_count", 0),
            "forks_count": d.get("forks_count", 0),
            "open_issues_count": open_items,
            "topics": d.get("topics") or [],
            "pushed_at": d.get("last_activity_at", ""),
            "created_at": d.get("created_at", ""),
            "archived": d.get("archived"),
            "default_branch": d.get("default_branch"),
            "readme_path": self._readme_path(d),
        }

    def contributor_count(self, path):
        return self._try_count("/projects/%s/repository/contributors" % self.project_id(path))

    def releases(self, path, n=30):
        rows = self._try("/projects/%s/releases?per_page=%d" % (self.project_id(path), n)) or []
        return [{"tag_name": r.get("tag_name", ""), "name": r.get("name", ""),
                 "body": r.get("description") or "",
                 "published_at": r.get("released_at") or r.get("created_at") or ""}
                for r in rows if isinstance(r, dict)]

    def latest_release(self, path):
        rows = self.releases(path, n=1)
        return rows[0] if rows else None

    def tree(self, path, max_pages=20):
        """Recursive file list as GitHub's git/trees shape. Stops after max_pages and says so."""
        pid, items, page = self.project_id(path), [], 1
        for _ in range(max_pages):  # bounded by pages fetched, whatever X-Next-Page says
            rows, headers = self.get("/projects/%s/repository/tree?recursive=true&per_page=%d&page=%d"
                                     % (pid, self.TREE_PAGE, page), want_headers=True)
            items += [{"path": r["path"], "type": "blob" if r.get("type") == "blob" else "tree"}
                      for r in rows if isinstance(r, dict) and r.get("path")]
            nxt = {k.lower(): v for k, v in headers.items()}.get("x-next-page", "")
            if not nxt.isdigit() or int(nxt) <= page:
                return {"tree": items, "truncated": False}
            page = int(nxt)
        return {"tree": items, "truncated": True}

    def file_text(self, path, file_path, ref=None, limit=None):
        """Raw text of one file at ref (default branch if None); '' when it cannot be read."""
        ref_q = "?ref=" + urllib.parse.quote(ref, safe="") if ref else ""
        try:
            return self.get("/projects/%s/repository/files/%s/raw%s" % (
                self.project_id(path), urllib.parse.quote(file_path, safe=""), ref_q), raw=True, limit=limit)
        except Exception:
            return ""

    def readme_text(self, path, limit=6000):
        meta = self._try("/projects/%s" % self.project_id(path)) or {}
        readme = self._readme_path(meta)
        return self.file_text(path, readme, limit=limit) if readme else ""

    def commits(self, path, since, n=100):
        rows = self._try("/projects/%s/repository/commits?per_page=%d&since=%s" % (
            self.project_id(path), n, urllib.parse.quote(since, safe=""))) or []
        # GitLab commits carry no account login; the author name is what the bus factor counts.
        return [{"sha": c.get("id"), "author": None,
                 "commit": {"author": {"name": c.get("author_name"), "email": c.get("author_email"),
                                       "date": c.get("authored_date")},
                            "message": c.get("message") or ""}}
                for c in rows if isinstance(c, dict)]

    def issues(self, path, n=50):
        """Recent issues and merge requests, newest first, as GitHub's mixed issues list."""
        pid = self.project_id(path)
        q = "?state=all&order_by=created_at&sort=desc&per_page=%d" % n
        rows = []
        for kind, endpoint in (("issue", "/projects/%s/issues" % pid), ("mr", "/projects/%s/merge_requests" % pid)):
            for i in self._try(endpoint + q) or []:
                if not isinstance(i, dict):
                    continue
                state = "open" if i.get("state") == "opened" else "closed"
                row = {"user": {"login": (i.get("author") or {}).get("username")},
                       "created_at": i.get("created_at"), "state": state,
                       "closed_at": i.get("closed_at") or i.get("merged_at"),
                       "comments": i.get("user_notes_count") or 0}
                if kind == "mr":
                    row["pull_request"] = {"merged_at": i.get("merged_at")}
                rows.append(row)
        rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
        return rows[:n]

    def security_advisories(self, path):
        """GitLab has no public per-project advisory feed: None means 'not available', never 'none found'."""
        return None

    # helpers
    def _readme_path(self, d):
        url = d.get("readme_url") or ""
        m = re.search(r"/-/blob/[^/]+/(.+)$", url) or re.search(r"/blob/[^/]+/(.+)$", url)
        return urllib.parse.unquote(m.group(1)) if m else None

    def _try(self, endpoint):
        try:
            return self.get(endpoint)
        except Exception:
            return None

    def _try_count(self, endpoint):
        try:
            return self.count(endpoint)
        except Exception:
            return None


GITHUB = GitHubProvider()
GITLAB = GitLabProvider()
PROVIDERS = {GITHUB.host: GITHUB, GITLAB.host: GITLAB}


def provider_for(host):
    """The provider for a host name; KeyError for hosts RepoHunter cannot read yet."""
    return PROVIDERS[host]
