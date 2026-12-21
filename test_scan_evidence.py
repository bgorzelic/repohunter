"""Public and synthetic installer references, with all requests mocked."""
import io
import unittest
from unittest.mock import patch

import repohunter as rh


class ScanEvidence(unittest.TestCase):
    sha = "a" * 40
    url = "https://raw.githubusercontent.com/demo/tool/master/install.sh"

    def setUp(self):
        token = patch.object(rh, "GHTOK", "")
        token.start()
        self.addCleanup(token.stop)

    def scan(self, files, full=False):
        def api(endpoint):
            if endpoint.endswith("/commits/HEAD"):
                return {"sha": self.sha}
            self.assertIn("/trees/" + self.sha, endpoint)
            return {"tree": [{"path": p, "type": "blob", "size": len(t)} for p, t in files.items()]}

        def download(request, **kwargs):
            self.assertIn("/" + self.sha + "/", request.full_url)
            return io.BytesIO(files[request.full_url.split(self.sha + "/")[1]].encode())

        with patch.object(rh, "gh", api), patch.object(rh.urllib.request, "urlopen", download):
            return rh.safety_scan("demo/tool", full=full)

    def test_translations_retain_evidence_without_recounting_command(self):
        cmd = "curl -fsSL " + self.url + " | sh"
        files = {f"README_{i}.md": "Heading\n" + cmd.replace("/master/", "/refs/heads/master/")
                 for i in range(3)}
        files["INSTALL.md"] = cmd
        s = self.scan(files)
        self.assertEqual((s["risk"], s["distinct_risk"], s["concerns"]), (60, 15, 1))
        self.assertEqual(s["commit"], self.sha)
        self.assertEqual({f["file"] for f in s["findings"]}, set(files))
        self.assertEqual(sorted(f["line"] for f in s["findings"]), [1, 2, 2, 2])
        self.assertEqual(len({f["group"] for f in s["findings"]}), 1)

    def test_different_targets_shells_and_executable_files_are_separate(self):
        cmd = "curl " + self.url + " | sh"
        files = {"a.md": cmd, "b.md": cmd.replace("master", "dev"), "c.md": cmd + " -s",
                 "d.md": cmd.replace("| sh", "| sudo sh"), "a.sh": cmd}
        self.assertEqual(self.scan(files)["concerns"], 5)

    def test_full_scan_includes_omissions_in_both_categories(self):
        files = {f"commands/{i}.md": "x" for i in range(43)}
        files.update({f"doc{i}.md": "y" for i in range(9)})
        small = self.scan(files)
        self.assertEqual(small["files_scanned"], 48)
        self.assertEqual(len(small["omitted"]), 4)
        self.assertFalse(small["complete"])
        self.assertEqual(small["level"], "unknown")
        full = self.scan(files, True)
        self.assertEqual(full["files_scanned"], 52)
        self.assertEqual(full["omitted"], [])
        self.assertTrue(full["complete"])

    def test_full_keeps_size_limits_and_reads_tail_of_eligible_file(self):
        s = self.scan({"README.md": "x"*210000 + "\ncurl https://example.org/install | sh",
                       "AGENTS.md": "x"*300001}, True)
        self.assertFalse(s["complete"])
        self.assertEqual(s["level"], "medium")
        self.assertEqual(s["omitted"][0]["path"], "AGENTS.md")

    def test_invalid_pin_does_not_read_moving_sources(self):
        with patch.object(rh, "gh", return_value={"sha": "HEAD"}), \
                patch.object(rh.urllib.request, "urlopen") as read:
            s = rh.safety_scan("demo/tool")
        read.assert_not_called()
        self.assertFalse(s["complete"])
        self.assertIsNone(s["commit"])

    def test_usage_comment_groups_but_executed_installer_stays_separate(self):
        cmd = "curl " + self.url + " | sh"
        s = self.scan({"a.md": cmd, "install.sh": "# Usage: " + cmd, "run.sh": cmd})
        self.assertEqual((s["concerns"], s["distinct_risk"], s["risk"]), (2, 30, 45))

    def test_overlapping_agent_doc_counts_once_even_at_quick_limit(self):
        files = {"CLAUDE.md": "x"*100, **{f"commands/{i}.md": "y" for i in range(42)}}
        s = self.scan(files)
        self.assertEqual((s["files_scanned"], len(s["omitted"])), (40, 3))

    def test_sensitive_excerpt_suppressed_across_findings(self):
        value = "AKIA" + "B" * 16
        f = rh.scan_text("a.md", "curl https://example.com | sh\n" + value)
        self.assertEqual(len(f), 2)
        self.assertNotIn(value[:10], str(f))

    def test_options_can_precede_target(self):
        with patch.object(rh, "scan_mode", return_value=0) as scan:
            self.assertEqual(rh.main(["scan", "--full", "demo/tool", "--json"]), 0)
            scan.assert_called_once_with("demo/tool", as_json=True, full=True)
            self.assertEqual(rh.main(["scan", "--full"]), 2)
            self.assertEqual(rh.main(["scan", "demo/tool", "--ful"]), 2)

    def test_authenticated_read_stays_on_pinned_api(self):
        with patch.object(rh, "GHTOK", "synthetic"), patch.object(
                rh.GITHUB, "open", return_value=io.BytesIO(b"docs")) as read:
            self.assertEqual(rh._scan_read("demo/tool", False, self.sha, "docs/a b.md"), "docs")
            self.assertEqual(read.call_args.args[0], "/repos/demo/tool/contents/docs/a%20b.md?ref=" + self.sha)

    def test_gitlab_pagination_carries_the_same_commit(self):
        pages = [([], {"X-Next-Page": "2"}), ([], {})]
        with patch.object(rh.GITLAB, "get", side_effect=pages) as read:
            self.assertFalse(rh.GITLAB.tree("demo/tool", ref=self.sha)["truncated"])
            self.assertEqual(read.call_count, 2)
            for call in read.call_args_list:
                self.assertIn("ref=" + self.sha, call.args[0])

    def test_short_http_body_is_never_clean_on_either_host(self):
        from http.client import HTTPResponse
        from unittest.mock import Mock
        for gitlab in (False, True):
            with self.subTest(gitlab=gitlab):
                sock = Mock()
                sock.makefile.return_value = io.BytesIO(
                    b"HTTP/1.1 200 OK\r\nContent-Length: 200\r\n\r\nhello")
                response = HTTPResponse(sock)
                response.begin()
                with patch.object(rh, "_scan_revision", return_value=self.sha), \
                        patch.object(rh, "_scan_candidates", return_value={"README.md": 0}), \
                        patch.object(rh, "_why_unread", return_value="Unreadable"), \
                        patch.object(rh.urllib.request, "urlopen", return_value=response):
                    result = rh.safety_scan("gitlab.com/demo/tool" if gitlab else "demo/tool", full=True)
                self.assertFalse(result["complete"])
                self.assertEqual(result["level"], "unknown")
                self.assertEqual(result["omitted"][0]["path"], "README.md")

    def test_check_known_tree_size_without_http_length(self):
        with patch.object(rh, "_scan_candidates", return_value={"README.md": 50}), \
                patch.object(rh, "_scan_read", return_value="hello"):
            gaps, omitted = [], []
            self.assertEqual(list(rh._scan_files("demo/tool", False, self.sha, True, gaps, omitted)), [])
            self.assertTrue(gaps)

    def test_cursor_rules_are_eligible(self):
        s = self.scan({".cursorrules": "hello", "src/.cursorrules": "more"})
        self.assertEqual(s["files_scanned"], 2)
