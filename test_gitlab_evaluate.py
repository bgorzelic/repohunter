"""evaluate_repo on gitlab.com URLs: parsing, routing to the GitLab provider, and fail-closed signals."""
import argparse
import io
import unittest
from unittest.mock import patch

import repohunter as rh
import repohunter_mcp as mcp
from repohunter_explorer import github_slug

NOW_ISO = mcp.time.strftime("%Y-%m-%dT%H:%M:%SZ", mcp.time.gmtime(mcp.NOW))

GL_REPO = {
    "full_name": "group/sub/tool", "name": "tool", "owner": {"login": "group/sub"},
    "html_url": "https://gitlab.com/group/sub/tool", "description": "A CLI tool",
    "language": "Python", "license": {"spdx_id": "MIT", "key": "mit", "name": "MIT License"},
    "stargazers_count": 50000, "forks_count": 10, "open_issues_count": 3, "topics": ["cli"],
    "pushed_at": NOW_ISO, "created_at": "2018-01-01T00:00:00Z", "archived": False,
    "default_branch": "main", "readme_path": "README.md",
}


def _not_checked(*_a, **_k):
    return {"checked": False, "flags": [], "endpoints": []}


class GitLabPathTest(unittest.TestCase):
    def test_accepts_gitlab_urls(self):
        cases = {
            "https://gitlab.com/group/tool": "group/tool",
            "gitlab.com/group/sub/tool": "group/sub/tool",
            "https://www.gitlab.com/group/sub/tool.git": "group/sub/tool",
            "https://gitlab.com/group/sub/tool/-/tree/main/src": "group/sub/tool",
            "https://gitlab.com/group/tool?tab=readme#x": "group/tool",
            "HTTPS://GITLAB.COM/Group/Tool/": "Group/Tool",
        }
        for text, path in cases.items():
            self.assertEqual(path, mcp._gitlab_path(text), text)

    def test_rejects_non_gitlab_and_bad_paths(self):
        for text in ("owner/name", "https://github.com/a/b", "https://gitlab.com/onlyone",
                     "https://gitlab.com/a/../b", "https://gitlab.com/a/b c", "https://evilgitlab.com/a/b",
                     None, 42):
            self.assertIsNone(mcp._gitlab_path(text), text)


class EvaluateGitLabTest(unittest.TestCase):
    def _run(self, repo=None, **patches):
        repo = dict(GL_REPO, **(repo or {}))
        defaults = {
            "repo": lambda path: repo,
            "releases": lambda path, n=30: [],
            "commits": lambda path, since, n=100: [],
            "issues": lambda path, n=50: [],
            "file_text": lambda *a, **k: "",
        }
        defaults.update(patches)
        cms = [patch.object(mcp.GITLAB, name, fn) for name, fn in defaults.items()]
        cms += [patch.object(mcp, "adoption_signals", _not_checked),
                patch.object(mcp, "scorecard_signal", _not_checked),
                patch.object(mcp, "gh", side_effect=AssertionError("GitHub must not be called")),
                patch.object(mcp, "gh_text", side_effect=AssertionError("GitHub must not be called"))]
        for cm in cms:
            cm.start()
        try:
            return mcp.skill_evaluate_repo({"repo": "https://gitlab.com/group/sub/tool"})
        finally:
            for cm in reversed(cms):
                cm.stop()

    def test_routes_to_gitlab_and_names_it_in_evidence(self):
        out = self._run()
        self.assertEqual("group/sub/tool", out["repo"])
        self.assertEqual("gitlab.com", out["host"])
        self.assertEqual("MIT", out["license"])
        self.assertEqual("GO", out["verdict"])
        providers = {s["provider"] for s in out["evidence"]["sources"]}
        self.assertEqual({"GitLab REST API"}, providers)
        self.assertTrue(out["evidence"]["sources"][0]["endpoint"].startswith(
            "https://gitlab.com/api/v4/projects/group%2Fsub%2Ftool"))
        self.assertIn("security advisories are not published per project", out["evidence"]["limits"][-1])

    def test_advisories_are_not_checked_never_clean(self):
        sig = self._run()["signals"]
        self.assertTrue(sig["release_notes_checked"])
        self.assertFalse(sig["advisories_checked"])

    def test_unreadable_releases_are_not_checked(self):
        sig = self._run(releases=lambda path, n=30: None)["signals"]
        self.assertFalse(sig["release_notes_checked"])

    def test_unknown_archive_state_caps_go(self):
        out = self._run(repo={"archived": None})
        self.assertIsNone(out["archived"])
        self.assertEqual("MAYBE", out["verdict"])
        self.assertEqual(["archived-status-unknown"], out["signals"]["capped_by"])
        self.assertIn("GITLAB_TOKEN", out["signals"]["flags"][-1]["excerpt"])

    def test_unreadable_maintainer_data_is_not_checked(self):
        maint = self._run(commits=lambda path, since, n=100: None, issues=lambda path, n=50: None)["maintainers"]
        self.assertFalse(maint["checked"])

    def test_bus_factor_counts_gitlab_author_names(self):
        commit = lambda name: {"sha": "x", "author": None, "commit": {"author": {"name": name}}}  # noqa: E731
        commits = [commit("ada")] * 8 + [commit("bob")] * 2 + [commit("renovate-bot")] * 5
        maint = self._run(commits=lambda path, since, n=100: commits)["maintainers"]
        self.assertEqual((1, 2, 10), (maint["bus_factor"], maint["active_authors"], maint["commits_sampled"]))

    def test_unmapped_license_never_go(self):
        out = self._run(repo={"license": {"spdx_id": None, "key": "other", "name": "Other"}})
        self.assertIsNone(out["license"])
        self.assertEqual("MAYBE", out["verdict"])

    def test_third_party_signals_get_the_gitlab_host(self):
        seen = {}

        def adoption(slug, language=None, host="github.com"):
            seen["adoption"] = (slug, host)
            return _not_checked()

        def card(slug, host="github.com"):
            seen["card"] = (slug, host)
            return _not_checked()

        with patch.object(mcp, "adoption_signals", adoption), patch.object(mcp, "scorecard_signal", card), \
                patch.object(mcp.GITLAB, "repo", lambda path: dict(GL_REPO)), \
                patch.object(mcp.GITLAB, "releases", lambda path, n=30: []), \
                patch.object(mcp.GITLAB, "commits", lambda path, since, n=100: []), \
                patch.object(mcp.GITLAB, "issues", lambda path, n=50: []):
            mcp.skill_evaluate_repo({"repo": "https://gitlab.com/group/sub/tool"})
        self.assertEqual(("group/sub/tool", "gitlab.com"), seen["adoption"])
        self.assertEqual(("group/sub/tool", "gitlab.com"), seen["card"])
        self.assertEqual("gitlab.com%2Fgroup%2Fsub%2Ftool", mcp._project_id("group/sub/tool", "gitlab.com"))

    def test_github_input_still_goes_to_github(self):
        with patch.object(mcp, "gh", return_value=dict(GL_REPO, full_name="a/b")) as gh, \
                patch.object(mcp, "release_signals", lambda slug: dict(_not_checked(), **{
                    "release_notes_checked": False, "release_notes_fully_checked": False,
                    "advisories_checked": False})), \
                patch.object(mcp, "maintainer_signals", _not_checked), \
                patch.object(mcp, "adoption_signals", _not_checked), \
                patch.object(mcp, "scorecard_signal", _not_checked), \
                patch.object(mcp.GITLAB, "repo", side_effect=AssertionError("GitLab must not be called")):
            out = mcp.skill_evaluate_repo({"repo": "a/b"})
        gh.assert_called_once_with("/repos/a/b")
        self.assertNotIn("host", out)
        self.assertEqual("GitHub REST API", out["evidence"]["sources"][0]["provider"])


class NotYetOnCliAndExplorerTest(unittest.TestCase):
    def test_cli_refuses_gitlab_urls_clearly(self):
        for cmd in ("evaluate", "plan", "scan"):
            err = io.StringIO()
            with patch("sys.stderr", err), patch.object(rh, "evaluate", side_effect=AssertionError), \
                    patch.object(rh, "plan_mode", side_effect=AssertionError), \
                    patch.object(rh, "scan_mode", side_effect=AssertionError):
                self.assertEqual(2, rh.main([cmd, "https://gitlab.com/group/tool"]))
            self.assertIn("evaluate_repo, which accepts gitlab.com URLs", err.getvalue())

    def test_explorer_points_gitlab_users_at_repo_flag(self):
        with self.assertRaisesRegex(argparse.ArgumentTypeError, "pass its folder with --repo"):
            github_slug("https://gitlab.com/group/tool")
        self.assertEqual("a/b", github_slug("https://github.com/a/b"))


if __name__ == "__main__":
    unittest.main()
