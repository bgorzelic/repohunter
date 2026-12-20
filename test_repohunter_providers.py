"""The code-host provider layer: GitHub URLs, auth and rate limits live in one place."""
import email.message
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

import repohunter as rh
import repohunter_mcp as mcp
from repohunter_providers import GITHUB, RepoRef, provider_for


def _http_error(code, headers):
    msg = email.message.Message()
    for k, v in headers.items():
        msg[k] = v
    # fp is required on Python 3.9, or the error cannot be read or closed.
    return urllib.error.HTTPError("https://api.github.com/x", code, "err", msg, io.BytesIO(b"{}"))


class _Resp(io.BytesIO):
    headers = {}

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
            provider_for("gitlab.com")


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


if __name__ == "__main__":
    unittest.main()
