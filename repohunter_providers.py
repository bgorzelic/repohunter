"""Code hosts RepoHunter reads from.

One place for what is host-specific: API base, auth header, media types, HTTP, rate-limit detection and
web/clone URLs. Only GitHub exists today; other hosts (GitLab first) add a provider here rather than new
hard-coded URLs at call sites. Stdlib only, like the rest of RepoHunter.
"""
import re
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


GITHUB = GitHubProvider()
PROVIDERS = {GITHUB.host: GITHUB}


def provider_for(host):
    """The provider for a host name; KeyError for hosts RepoHunter cannot read yet."""
    return PROVIDERS[host]
