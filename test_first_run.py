"""First run as a brand-new user: no config, no LLM, no tokens.

These pin three first-run defects found by testing every documented install route on v0.4.0:
placeholder project keywords scoring a repo's fit, a raw LLM connection error as the first
line a new user sees, and the Claude Code install checks failing on folder trust.
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import repohunter as rh

HERE = os.path.dirname(os.path.abspath(__file__))

def _ago(days):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))


# rtk-ai/rtk as a tokenless `evaluate` fetched it on 2026-12-17 (the example on
# site/install.html). Dates are relative so the scores don't drift as the calendar moves.
RTK = {"id": "rtk-ai/rtk", "name": "rtk", "owner": "rtk-ai", "url": "https://github.com/rtk-ai/rtk",
       "desc": "CLI proxy that reduces LLM token consumption by 60-90% on common dev commands. "
               "Single Rust binary, zero dependencies",
       "language": "Rust", "license": "Apache-2.0", "stars": 90200, "forks": 900, "issues": 50,
       "topics": ["agentic-coding", "ai-coding", "anthropic", "claude-code", "cli", "command-line-tool",
                  "cost-reduction", "developer-tools", "llm", "open-source", "productivity", "rust",
                  "token-optimization"],
       "pushed": _ago(1), "created": _ago(330), "archived": False,
       "contributors": 234, "latest_release": "", "release_date": ""}


def _new_user(code, config=None):
    """Run `code` in a fresh interpreter as a new user: empty HOME, empty working folder,
    no tokens. Optionally drop a config.json in the working folder. Returns stdout."""
    if os.path.exists(os.path.join(HERE, "config.json")):
        raise unittest.SkipTest("this checkout has a config.json next to the module")
    with tempfile.TemporaryDirectory() as tmp:
        home, work = os.path.join(tmp, "home"), os.path.join(tmp, "work")
        os.makedirs(home), os.makedirs(work)
        if config is not None:
            with open(os.path.join(work, "config.json"), "w") as f:
                json.dump(config, f)
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_TOKEN", "GH_TOKEN", "REPOHUNTER_CONFIG", "REPOHUNTER_PROFILE")}
        env.update(HOME=home, PYTHONPATH=HERE)
        r = subprocess.run([sys.executable, "-c", code], cwd=work, env=env,
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(r.stderr)
        return r.stdout


SCORE_RTK = "import json, repohunter as rh; print(json.dumps(rh.score(%r)))" % (RTK,)


class CycleHelp(unittest.TestCase):
    def test_recheck_help_explains_the_original_pin(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(rh.main(["help", "recheck"]), 0)
        self.assertIn("exact bytes", output.getvalue())
        self.assertIn("--pin", output.getvalue())


class NewUserScoring(unittest.TestCase):
    """Item 1: with no project configured, fit is not scored at all."""

    def test_no_config_scores_without_relevance(self):
        s = json.loads(_new_user(SCORE_RTK))
        self.assertNotIn("relevance", s)
        expect = int(s["popularity"] * 0.3 + s["freshness"] * 0.25 + s["health"] * 0.25
                     + s["maturity"] * 0.2)
        self.assertEqual(s["overall"], expect)
        self.assertGreaterEqual(s["overall"], 68)  # GO, as the site's report says

    def test_placeholder_keywords_were_the_cause(self):
        # The same repo scored against the old placeholder keywords lands in MAYBE.
        cfg = {"project": {"relevance_keywords": ["library", "cli", "api", "self-hosted", "local"]}}
        s = json.loads(_new_user(SCORE_RTK, cfg))
        self.assertIn("relevance", s)
        self.assertLess(s["overall"], 68)

    def test_config_without_project_keywords_is_unchanged(self):
        # A user who configured a project but left keywords out keeps today's scoring.
        s = json.loads(_new_user(SCORE_RTK, {"project": {"name": "Mine"}}))
        self.assertIn("relevance", s)

    def test_profiles_config_is_unchanged(self):
        cfg = {"profiles": {"a": {"relevance_keywords": ["rust"]}}}
        self.assertIn("relevance", json.loads(_new_user(SCORE_RTK, cfg)))

    def test_evaluate_says_fit_was_not_scored(self):
        rec = dict(RTK, scores={"popularity": 100, "freshness": 100, "health": 95, "maturity": 55,
                                "overall": 89},
                   dossier={"verdict": "GO", "scores_only": True, "recommendation": "Scores only."},
                   commercial={"license": "Apache-2.0", "verdict": "clear"},
                   safety={"level": "low", "files_scanned": 10}, resource_fit={"verdict": "runs easily"})
        out = io.StringIO()
        with mock.patch.dict(rh.CFG, {"project": {"_defaults_only": True}}), \
                mock.patch.object(rh, "build_one", return_value=rec), \
                mock.patch.object(rh, "machine_specs", return_value={}), \
                mock.patch.object(rh, "store_txn", return_value=contextlib.nullcontext({"repos": []})), \
                mock.patch.object(rh, "_signal_lines", return_value=[]), \
                contextlib.redirect_stdout(out):
            self.assertEqual(rh.evaluate("rtk-ai/rtk"), 0)
        self.assertIn("project fit  not scored", out.getvalue())

    def test_evaluate_with_a_project_has_no_not_scored_line(self):
        rec = dict(RTK, scores={"relevance": 50, "overall": 70}, dossier={"verdict": "GO"})
        out = io.StringIO()
        with mock.patch.dict(rh.CFG, {"project": {"relevance_keywords": ["rust"]}}), \
                mock.patch.object(rh, "build_one", return_value=rec), \
                mock.patch.object(rh, "machine_specs", return_value={}), \
                mock.patch.object(rh, "store_txn", return_value=contextlib.nullcontext({"repos": []})), \
                mock.patch.object(rh, "_signal_lines", return_value=[]), \
                contextlib.redirect_stdout(out):
            rh.evaluate("rtk-ai/rtk")
        self.assertNotIn("not scored", out.getvalue())


class NewUserLlm(unittest.TestCase):
    """Item 2: the optional write-up is quiet when nobody configured one, and a configured
    backend's error never becomes the recommendation."""

    def test_no_config_marks_llm_as_defaults_only(self):
        flags = json.loads(_new_user("import json, repohunter as rh; print(json.dumps("
                                     "[bool(rh.CFG['llm'].get('_defaults_only')), "
                                     "bool(rh.CFG['project'].get('_defaults_only'))]))"))
        self.assertEqual(flags, [True, True])

    def test_configured_llm_is_not_marked(self):
        out = _new_user("import repohunter as rh; print(bool(rh.CFG['llm'].get('_defaults_only')))",
                        {"llm": {"backend": "ollama"}})
        self.assertEqual(out.strip(), "False")

    def test_unconfigured_llm_failure_is_quiet(self):
        llm_cfg = {"backend": "ollama", "base_url": "http://127.0.0.1:1", "_defaults_only": True}
        buf = io.StringIO()
        with mock.patch.dict(rh.CFG, {"llm": llm_cfg}), mock.patch.object(rh, "_LLM_HINTED", False), \
                contextlib.redirect_stderr(buf):
            self.assertEqual(rh.llm("system", "prompt", timeout=2), "")
        self.assertNotIn("failed", buf.getvalue())
        self.assertIn("optional", buf.getvalue())  # the one-line hint still says how to enable it

    def test_configured_cli_failure_returns_empty_not_its_error(self):
        done = subprocess.CompletedProcess([], 1, stdout="Failed to authenticate: OAuth session expired\n",
                                           stderr="")
        buf = io.StringIO()
        with mock.patch.dict(rh.CFG, {"llm": {"backend": "claude-cli"}}), \
                mock.patch.object(rh.subprocess, "run", return_value=done), \
                contextlib.redirect_stderr(buf):
            self.assertEqual(rh.llm("system", "prompt"), "")
        self.assertIn("llm[claude-cli] failed: exit 1", buf.getvalue())  # still visible
        self.assertIn("OAuth session expired", buf.getvalue())           # with the reason

    def test_dossier_recommendation_is_not_a_backend_error(self):
        done = subprocess.CompletedProcess([], 1, stdout="Failed to authenticate: OAuth session expired\n",
                                           stderr="")
        specs = {"chip": "c", "cores": 1, "ram_gb": 1, "disk_free": "1G", "os": "macOS"}
        with tempfile.TemporaryDirectory() as cache, \
                mock.patch.object(rh, "CACHE", cache), \
                mock.patch.dict(rh.CFG, {"llm": {"backend": "claude-cli"}}), \
                mock.patch.object(rh.subprocess, "run", return_value=done), \
                contextlib.redirect_stderr(io.StringIO()):
            d = rh.make_dossier(dict(RTK, scores={"overall": 89}), specs)
        self.assertNotIn("authenticate", d["recommendation"])
        self.assertTrue(d.get("scores_only"))


def _load_verify():
    spec = importlib.util.spec_from_file_location(
        "verify_install", os.path.join(HERE, "scripts", "verify_install.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


NOT_TRUSTED = "Not checked (folder not trusted; run `claude` here)"


class VerifyInstallClaudeRoutes(unittest.TestCase):
    """Item 5: without folder trust, Claude Code won't start the server, so handshake the
    command Claude Code saved instead of failing the route."""

    def setUp(self):
        self.vi = _load_verify()
        self.tmp = tempfile.mkdtemp()
        self.cfg_dir = os.path.join(self.tmp, "claude")
        self.calls = []

    def fake_run(self, cmd, env=None, timeout=300, cwd=None):
        sub = cmd[1:3]
        if sub == ["mcp", "add"]:
            os.makedirs(self.cfg_dir, exist_ok=True)
            args = cmd[cmd.index("--") + 2:]
            with open(os.path.join(self.cfg_dir, ".claude.json"), "w") as f:
                json.dump({"mcpServers": {"repohunter": {"type": "stdio", "command": "uvx",
                                                         "args": args, "env": {}}}}, f)
            out = "Added stdio MCP server repohunter"
        elif sub == ["plugin", "install"]:
            root = os.path.join(self.cfg_dir, "plugins", "cache", "repohunter", "repohunter", "0.12.0")
            os.makedirs(os.path.join(root, ".claude-plugin"))
            with open(os.path.join(root, ".claude-plugin", "plugin.json"), "w") as f:
                json.dump({"mcpServers": {"repohunter": {"command": "uvx", "args": [
                    "--from", "git+https://github.com/bgorzelic/repohunter@v0.12.0", "repohunter-mcp"]}}}, f)
            with open(os.path.join(self.cfg_dir, "plugins", "installed_plugins.json"), "w") as f:
                json.dump({"version": 2, "plugins": {"repohunter@repohunter": [{"installPath": root}]}}, f)
            out = "Successfully installed plugin"
        elif sub == ["mcp", "list"]:
            name = "plugin:repohunter:repohunter" if os.path.isdir(
                os.path.join(self.cfg_dir, "plugins")) else "repohunter"
            out = "Checking MCP server health…\n\n%s: uvx … - %s\n" % (name, NOT_TRUSTED)
        else:
            out = "ok"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    def fake_handshake(self, command, args, env=None):
        self.calls.append([command] + list(args))
        return True, "tools: evaluate_repo, find_repos, portfolio_scan"

    def test_claude_mcp_add_handshakes_saved_command(self):
        with mock.patch.object(self.vi, "run", self.fake_run), \
                mock.patch.object(self.vi, "handshake", self.fake_handshake):
            ok, detail = self.vi.m_claude_mcp_add("/src", self.tmp)
        self.assertTrue(ok, detail)
        self.assertEqual(self.calls, [["uvx", "--from", "/src", "repohunter-mcp"]])
        self.assertIn("folder not trusted", detail)        # says what was not tested
        self.assertIn("saved command", detail)             # and what was

    def test_claude_plugin_handshakes_saved_command(self):
        with mock.patch.object(self.vi, "run", self.fake_run), \
                mock.patch.object(self.vi, "handshake", self.fake_handshake):
            ok, detail = self.vi.m_claude_plugin("/src", self.tmp)
        self.assertTrue(ok, detail)
        self.assertEqual(self.calls[0][-2:], ["git+https://github.com/bgorzelic/repohunter@v0.12.0",
                                              "repohunter-mcp"])
        self.assertIn("folder not trusted", detail)
        self.assertIn("@v0.12.0", detail)  # the plugin pins the release, not --source

    def test_a_real_connection_failure_is_not_masked(self):
        def failing_list(cmd, env=None, timeout=300, cwd=None):
            if cmd[1:3] == ["mcp", "list"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="repohunter: uvx … - ✗ Failed to connect\n",
                                                   stderr="")
            return self.fake_run(cmd, env, timeout, cwd)
        for method in (self.vi.m_claude_mcp_add, self.vi.m_claude_plugin):
            with mock.patch.object(self.vi, "run", failing_list), \
                    mock.patch.object(self.vi, "handshake", self.fake_handshake):
                ok, detail = method("/src", tempfile.mkdtemp())
            self.assertFalse(ok, detail)
        self.assertEqual(self.calls, [])

    def test_failed_handshake_still_fails(self):
        with mock.patch.object(self.vi, "run", self.fake_run), \
                mock.patch.object(self.vi, "handshake", lambda *a, **k: (False, "could not start")):
            ok, _ = self.vi.m_claude_mcp_add("/src", self.tmp)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
