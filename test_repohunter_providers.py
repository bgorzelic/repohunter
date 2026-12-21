"""The code-host provider layer: GitHub URLs, auth and rate limits live in one place."""
import email.message
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

import repohunter as rh
import repohunter_mcp as mcp
from repohunter_providers import GITHUB, GITLAB, GitLabProvider, RepoRef, provider_for


def _http_error(code, headers):
    msg = email.message.Message()
    for k, v in headers.items():
        msg[k] = v
    # fp is required on Python 3.9, or the error cannot be read or closed.
    return urllib.error.HTTPError("https://api.github.com/x", code, "err", msg, io.BytesIO(b"{}"))


class _Resp(io.BytesIO):
    def __init__(self, body=b"", headers=None):
        super().__init__(body)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class GitHubProviderTest(unittest.TestCase):
    def test_urls(self):
        self.assertEqual("https://api.github.com/repos/a/b", GITHUB.api_url("/repos/a/b"))
        self.assertEqual("https://github.com/a/b", GITHUB.html_url("a/b"))
        self.assertEqual("https://github.com/a/b.git", GITHUB.clone_url("a/b"))

    def test_strip_web_prefix_keeps_the_repo_path(self):
        self.assertEqual("a/b/tree/main", GITHUB.strip_web_prefix("https://github.com/a/b/tree/main"))
        self.assertEqual("a/b", GITHUB.strip_web_prefix("a/b"))

    def test_request_headers(self):
        req = GITHUB.request("/repos/a/b", ua="UA/1", token="t0k")
        self.assertEqual("https://api.github.com/repos/a/b", req.full_url)
        self.assertEqual("UA/1", req.get_header("User-agent"))
        self.assertEqual(GITHUB.JSON, req.get_header("Accept"))
        self.assertEqual("Bearer t0k", req.get_header("Authorization"))

    def test_request_without_token_sends_no_auth(self):
        req = GITHUB.request("/x", ua="UA/1", accept=GITHUB.RAW)
        self.assertIsNone(req.get_header("Authorization"))
        self.assertEqual(GITHUB.RAW, req.get_header("Accept"))

    def test_rate_limit_reset(self):
        self.assertEqual(123, GITHUB.rate_limit_reset(
            _http_error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "123"})))
        self.assertEqual(0, GITHUB.rate_limit_reset(_http_error(429, {"X-RateLimit-Remaining": "0"})))
        # A 403 with quota left is a permission problem, not a rate limit.
        self.assertIsNone(GITHUB.rate_limit_reset(_http_error(403, {"X-RateLimit-Remaining": "12"})))
        self.assertIsNone(GITHUB.rate_limit_reset(_http_error(404, {"X-RateLimit-Remaining": "0"})))

    def test_ref_and_lookup(self):
        self.assertEqual(RepoRef("github.com", "a/b"), GITHUB.ref("a/b"))
        self.assertEqual("a/b", GITHUB.ref("a/b").slug)
        self.assertIs(GITHUB, provider_for("github.com"))
        with self.assertRaises(KeyError):
            provider_for("bitbucket.org")


class CallersUseTheProviderTest(unittest.TestCase):
    def test_cli_gh_sends_token_and_parses_json(self):
        seen = {}

        def fake_urlopen(req, timeout):
            seen["req"], seen["timeout"] = req, timeout
            return _Resp(json.dumps({"full_name": "a/b"}).encode())

        with patch.object(rh, "GHTOK", "cli-token"), patch("urllib.request.urlopen", fake_urlopen):
            self.assertEqual({"full_name": "a/b"}, rh.gh("/repos/a/b"))
        self.assertEqual("https://api.github.com/repos/a/b", seen["req"].full_url)
        self.assertEqual("Bearer cli-token", seen["req"].get_header("Authorization"))
        self.assertEqual(20, seen["timeout"])

    def test_mcp_gh_turns_rate_limit_into_clear_error(self):
        err = _http_error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "0"})
        with patch.object(mcp, "GHTOK", ""), patch.object(mcp, "_token", return_value=""), \
                patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaisesRegex(RuntimeError, "GitHub rate limit reached .*unauthenticated"):
                mcp.gh("/repos/a/b")

    def test_mcp_gh_reraises_other_http_errors(self):
        err = _http_error(404, {})
        with patch.object(mcp, "GHTOK", "t"), patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(urllib.error.HTTPError):
                mcp.gh("/repos/a/missing")

    def test_mcp_gh_text_asks_for_raw(self):
        seen = {}

        def fake_urlopen(req, timeout):
            seen["accept"] = req.get_header("Accept")
            return _Resp(b"# readme")

        with patch.object(mcp, "GHTOK", "t"), patch("urllib.request.urlopen", fake_urlopen):
            self.assertEqual("# readme", mcp.gh_text("/repos/a/b/readme"))
        self.assertEqual(GITHUB.RAW, seen["accept"])

    def test_evidence_names_the_provider(self):
        ev = mcp._evidence("/repos/a/b", method="m", inputs=[], scope="s")
        self.assertEqual([{"provider": "GitHub REST API", "endpoint": "https://api.github.com/repos/a/b",
                           "scope": "s"}], ev["sources"])

    def test_repo_slug_parsers_unchanged(self):
        self.assertEqual("bgorzelic/bgorzelic.github.io",
                         rh._repo_slug("https://github.com/bgorzelic/bgorzelic.github.io"))
        self.assertEqual("a/b", rh._repo_slug("https://github.com/a/b.git"))
        self.assertEqual("a/b", mcp._repo_slug("https://github.com/a/b/tree/main"))
        self.assertIsNone(mcp._repo_slug("not a repo"))


PID = "group%2Fsub%2Ftool"


def _gitlab_routes(routes, seen=None):
    """fake urlopen: the first route whose key is in the URL answers with (body, headers)."""
    def fake(req, timeout):
        url = req.full_url
        if seen is not None:
            seen.append(req)
        for key, (body, headers) in routes.items():
            if key in url:
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                return _Resp(raw, headers)
        raise _http_error(404, {})
    return fake


class GitLabProviderTest(unittest.TestCase):
    def setUp(self):
        self.gl = GitLabProvider(ua="UA/1", token="")

    def test_identity_and_urls(self):
        self.assertEqual(PID, self.gl.project_id("group/sub/tool"))
        self.assertEqual("https://gitlab.com/group/sub/tool.git", self.gl.clone_url("group/sub/tool"))
        self.assertEqual("group/sub/tool", self.gl.strip_web_prefix("https://gitlab.com/group/sub/tool"))
        self.assertIs(GITLAB, provider_for("gitlab.com"))
        self.assertEqual(RepoRef("gitlab.com", "a/b"), GITLAB.ref("a/b"))

    def test_token_is_sent_as_private_token(self):
        req = GitLabProvider(ua="UA/1", token="glpat").request("/projects/1")
        self.assertEqual("glpat", req.get_header("Private-token"))
        self.assertIsNone(req.get_header("Authorization"))
        self.assertIsNone(self.gl.request("/projects/1").get_header("Private-token"))

    def test_token_defaults_to_env(self):
        with patch.dict("os.environ", {"GITLAB_TOKEN": "from-env"}):
            self.assertEqual("from-env", GitLabProvider().token)

    def test_repo_is_github_shaped(self):
        routes = {
            "/languages": ({"Go": 80.5, "Shell": 19.5}, {}),
            "/issues?state=opened": ([{}], {"X-Total": "7"}),
            "/merge_requests?state=opened": ([{}], {"X-Total": "3"}),
            "/projects/%s?license=true" % PID: ({
                "path_with_namespace": "group/sub/tool", "path": "tool",
                "namespace": {"full_path": "group/sub"}, "web_url": "https://gitlab.com/group/sub/tool",
                "description": "A tool", "star_count": 42, "forks_count": 5, "topics": ["cli"],
                "last_activity_at": "2026-12-01T00:00:00Z", "created_at": "2020-01-01T00:00:00Z",
                "default_branch": "main", "license": {"key": "mit", "name": "MIT License"},
                "readme_url": "https://gitlab.com/group/sub/tool/-/blob/main/docs/READ%20ME.md"}, {}),
        }
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            r = self.gl.repo("group/sub/tool")
        self.assertEqual("group/sub/tool", r["full_name"])
        self.assertEqual({"login": "group/sub"}, r["owner"])
        self.assertEqual("Go", r["language"])
        self.assertEqual(42, r["stargazers_count"])
        self.assertEqual(10, r["open_issues_count"])  # issues plus merge requests, as GitHub counts
        self.assertEqual({"spdx_id": "MIT", "key": "mit", "name": "MIT License"}, r["license"])
        self.assertEqual("docs/READ ME.md", r["readme_path"])
        self.assertIsNone(r["archived"])  # not visible unauthenticated: unknown, not False

    def test_open_items_unknown_when_a_count_is_missing(self):
        routes = {
            "/merge_requests?state=opened": ([{}], {}),  # no X-Total
            "/issues?state=opened": ([{}], {"X-Total": "7"}),
            "/projects/%s?license=true" % PID: ({"path_with_namespace": "group/sub/tool"}, {}),
        }
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            self.assertIsNone(self.gl.repo("group/sub/tool")["open_issues_count"])

    def test_contributor_count_and_latest_release(self):
        routes = {
            "/repository/contributors": ([{}], {"X-Total": "253"}),
            "/releases?per_page=1": ([{"tag_name": "v1.2.0", "name": "v1.2.0", "description": "notes",
                                       "released_at": "2026-12-16T11:20:35Z"}], {}),
        }
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            self.assertEqual(253, self.gl.contributor_count("group/sub/tool"))
            self.assertEqual({"tag_name": "v1.2.0", "name": "v1.2.0", "body": "notes",
                              "published_at": "2026-12-16T11:20:35Z"}, self.gl.latest_release("group/sub/tool"))

    def test_no_releases_and_failed_counts_are_none(self):
        with patch("urllib.request.urlopen", _gitlab_routes({"/releases": ([], {})})):
            self.assertIsNone(self.gl.latest_release("group/sub/tool"))
            self.assertIsNone(self.gl.contributor_count("group/sub/tool"))  # 404 -> unknown

    def test_tree_follows_pages_and_reports_truncation(self):
        routes = {
            "&page=1": ([{"path": "src", "type": "tree"}, {"path": "src/a.py", "type": "blob"}],
                        {"X-Next-Page": "2"}),
            "&page=2": ([{"path": "README.md", "type": "blob"}], {"X-Next-Page": "3"}),
        }
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            full = self.gl.tree("group/sub/tool", max_pages=2)
        self.assertEqual(["src", "src/a.py", "README.md"], [t["path"] for t in full["tree"]])
        self.assertEqual(["tree", "blob", "blob"], [t["type"] for t in full["tree"]])
        self.assertTrue(full["truncated"])
        routes["&page=2"] = ([{"path": "README.md", "type": "blob"}], {"X-Next-Page": ""})
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            self.assertFalse(self.gl.tree("group/sub/tool", max_pages=5)["truncated"])

    def test_tree_stops_when_next_page_does_not_advance(self):
        stuck = {"&page=": ([{"path": "a", "type": "blob"}], {"X-Next-Page": "1"})}
        with patch("urllib.request.urlopen", _gitlab_routes(stuck)):
            self.assertEqual({"tree": [{"path": "a", "type": "blob"}], "truncated": False},
                             self.gl.tree("group/sub/tool", max_pages=50))

    def test_file_text_encodes_path_and_ref(self):
        seen = []
        routes = {"/raw": (b"hello", {})}
        with patch("urllib.request.urlopen", _gitlab_routes(routes, seen)):
            self.assertEqual("hello", self.gl.file_text("group/sub/tool", "docs/a b.md", ref="v1/x"))
        self.assertIn("/projects/%s/repository/files/docs%%2Fa%%20b.md/raw?ref=v1%%2Fx" % PID, seen[0].full_url)
        with patch("urllib.request.urlopen", _gitlab_routes({})):
            self.assertEqual("", self.gl.file_text("group/sub/tool", "missing.md"))

    def test_commits_are_github_shaped(self):
        routes = {"/repository/commits": ([{"id": "abc", "author_name": "Ada", "author_email": "a@x",
                                            "authored_date": "2026-12-01T00:00:00Z", "message": "fix"}], {})}
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            c = self.gl.commits("group/sub/tool", "2026-01-01T00:00:00Z")
        self.assertEqual([{"sha": "abc", "author": None,
                           "commit": {"author": {"name": "Ada", "email": "a@x", "date": "2026-12-01T00:00:00Z"},
                                      "message": "fix"}}], c)

    def test_issues_merge_issues_and_merge_requests_newest_first(self):
        routes = {
            "/merge_requests?state=all": ([{"author": {"username": "bob"}, "created_at": "2026-12-03",
                                            "state": "merged", "merged_at": "2026-12-04",
                                            "user_notes_count": 2}], {}),
            "/issues?state=all": ([{"author": {"username": "ann"}, "created_at": "2026-12-05",
                                    "state": "opened", "user_notes_count": 0},
                                   {"author": {"username": "cy"}, "created_at": "2026-12-01",
                                    "state": "closed", "closed_at": "2026-12-02", "user_notes_count": 1}], {}),
        }
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            rows = self.gl.issues("group/sub/tool", n=50)
        self.assertEqual(["ann", "bob", "cy"], [r["user"]["login"] for r in rows])
        self.assertEqual(["open", "closed", "closed"], [r["state"] for r in rows])
        self.assertEqual("2026-12-04", rows[1]["closed_at"])  # a merge closes the request
        self.assertIn("pull_request", rows[1])
        self.assertNotIn("pull_request", rows[0])
        self.assertEqual([0, 2, 1], [r["comments"] for r in rows])

    def test_unmapped_license_stays_unidentified(self):
        routes = {"/projects/%s?license=true" % PID: ({"license": {"key": "other", "name": "Other"}}, {})}
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            self.assertEqual({"spdx_id": None, "key": "other", "name": "Other"},
                             self.gl.repo("group/sub/tool")["license"])

    def test_failed_reads_are_none_not_empty(self):
        # Fail closed: 'could not read' must never look like 'nothing there'.
        with patch("urllib.request.urlopen", _gitlab_routes({})):
            self.assertIsNone(self.gl.releases("group/sub/tool"))
            self.assertIsNone(self.gl.latest_release("group/sub/tool"))
            self.assertIsNone(self.gl.commits("group/sub/tool", "2026-01-01T00:00:00Z"))
            self.assertIsNone(self.gl.issues("group/sub/tool"))
        empty = {"/releases": ([], {}), "/repository/commits": ([], {})}
        with patch("urllib.request.urlopen", _gitlab_routes(empty)):
            self.assertEqual([], self.gl.releases("group/sub/tool"))
            self.assertEqual([], self.gl.commits("group/sub/tool", "2026-01-01T00:00:00Z"))

    def test_issues_none_when_merge_requests_unreadable(self):
        routes = {"/issues?state=all": ([{"author": {"username": "a"}, "created_at": "2026-12-01",
                                          "state": "opened"}], {})}
        with patch("urllib.request.urlopen", _gitlab_routes(routes)):
            self.assertIsNone(self.gl.issues("group/sub/tool"))

    def test_security_advisories_not_available(self):
        self.assertIsNone(self.gl.security_advisories("group/sub/tool"))

    def test_rate_limit_reset(self):
        self.assertEqual(99, self.gl.rate_limit_reset(
            _http_error(429, {"RateLimit-Remaining": "0", "RateLimit-Reset": "99"})))
        self.assertIsNone(self.gl.rate_limit_reset(_http_error(429, {"RateLimit-Remaining": "5"})))


if __name__ == "__main__":
    unittest.main()
