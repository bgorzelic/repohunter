"""The hosted MCP worker (worker/mcp) and the ChatGPT plugin package that points at it."""
import json
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

import repohunter_guard as guard
from repohunter_mcp import __version__

ROOT = Path(__file__).parent
WORKER = ROOT / "worker" / "mcp"
PLUGIN = ROOT / "chatgpt-plugin"
NODE = shutil.which("node")


def iso(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - days_ago * 86400 - 3600)) + ".000Z"


def pypi(name, days_ago, wheel=True):
    f = {"upload_time_iso_8601": iso(days_ago), "packagetype": "bdist_wheel" if wheel else "sdist"}
    return {"info": {"name": name, "version": "1.0"}, "releases": {"1.0": [f]}, "urls": [f]}


def npm(name, days_ago, scripts=None, created=True):
    doc = {"name": name, "dist-tags": {"latest": "1.0.0"}, "versions": {"1.0.0": {"scripts": scripts or {}}}}
    doc["time"] = {"created": iso(days_ago), "1.0.0": iso(days_ago)} if created else {}
    return doc


def history(name, releases):
    """npm record with several releases: [(version, days_ago, scripts, publisher)], latest last."""
    doc = {"name": name, "dist-tags": {"latest": releases[-1][0]}, "versions": {},
           "time": {"created": iso(releases[0][1])}}
    for version, days_ago, scripts, who in releases:
        doc["time"][version] = iso(days_ago)
        doc["versions"][version] = {"scripts": scripts or {}, "_npmUser": {"name": who}}
    return doc


def pypi_history(name, releases):
    doc = {"info": {"name": name, "version": releases[-1][0]}, "releases": {}}
    for version, days_ago, wheel in releases:
        doc["releases"][version] = [{"upload_time_iso_8601": iso(days_ago),
                                     "packagetype": "bdist_wheel" if wheel else "sdist"}]
    doc["urls"] = doc["releases"][releases[-1][0]]
    return doc


CASES = [
    {"ecosystem": "pypi", "name": "requests", "doc": pypi("requests", 5000)},
    {"ecosystem": "pypi", "name": "reqeusts", "doc": None},
    {"ecosystem": "pypi", "name": "reqeusts", "doc": pypi("reqeusts", 40)},
    {"ecosystem": "pypi", "name": "python-requests", "doc": pypi("python-requests", 2000)},
    {"ecosystem": "pypi", "name": "Typing_Extensions", "doc": pypi("typing_extensions", 3000)},
    {"ecosystem": "pypi", "name": "brand-new-thing", "doc": pypi("brand-new-thing", 3)},
    {"ecosystem": "pypi", "name": "source-only", "doc": pypi("source-only", 900, wheel=False)},
    {"ecosystem": "pypi", "name": "no-files", "doc": {"info": {"name": "no-files"}, "releases": {}, "urls": []}},
    {"ecosystem": "pypi", "name": "flaky", "doc": "error"},
    {"ecosystem": "pypi", "name": "not a name", "doc": None},
    {"ecosystem": "npm", "name": "left-pad", "doc": npm("left-pad", 4000)},
    {"ecosystem": "npm", "name": "lodahs", "doc": npm("lodahs", 3000)},
    {"ecosystem": "npm", "name": "lodash-js", "doc": npm("lodash-js", 100)},
    {"ecosystem": "npm", "name": "esbuild", "doc": npm("esbuild", 2000, {"postinstall": "node install.js"})},
    {"ecosystem": "npm", "name": "@scope/pkg", "doc": npm("@scope/pkg", 500)},
    {"ecosystem": "npm", "name": "unpublished", "doc": {"name": "unpublished", "time": {"created": iso(900)}}},
    {"ecosystem": "npm", "name": "dateless", "doc": npm("dateless", 0, created=False)},
    {"ecosystem": "npm", "name": "zzz-invented", "doc": None},
    {"ecosystem": "cargo", "name": "serde", "doc": None},
    {"ecosystem": "npm", "name": "settled", "doc": history("settled", [("1.0.0", 900, None, "ann"), ("1.1.0", 30, None, "ann")])},
    {"ecosystem": "npm", "name": "fresh", "doc": history("fresh", [("1.0.0", 900, None, "ann"), ("1.1.0", 2, None, "ann")])},
    {"ecosystem": "npm", "name": "wormed", "doc": history("wormed", [("4.0.0", 900, None, "ann"),
                                                                    ("4.0.1", 0, {"preinstall": "node s.mjs"}, "ann")])},
    {"ecosystem": "npm", "name": "hooked", "doc": history("hooked", [("1.0.0", 900, None, "ann"),
                                                                    ("1.1.0", 60, {"postinstall": "x"}, "ann")])},
    {"ecosystem": "npm", "name": "handover", "doc": history("handover", [("1.0.0", 900, None, "ann"), ("1.1.0", 60, None, "bob")])},
    {"ecosystem": "pypi", "name": "nowheel", "doc": pypi_history("nowheel", [("1.0", 900, True), ("1.1", 60, False)])},
    {"ecosystem": "pypi", "name": "freshpy", "doc": pypi_history("freshpy", [("1.0", 900, True), ("1.1", 1, True)])},
]


class SharedFilesAreCurrent(unittest.TestCase):
    def test_generated_copies_match_their_sources(self):
        check = subprocess.run([sys.executable, "scripts/gen_worker_shared.py", "--check"], cwd=ROOT,
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout + "\nRun: python3 scripts/gen_worker_shared.py")


@unittest.skipUnless(NODE, "Node.js is required to run the worker's guard")
class GuardMatchesTheCli(unittest.TestCase):
    def test_worker_and_cli_agree_on_every_case(self):
        done = subprocess.run([NODE, "tests/guard_parity.mjs"], cwd=ROOT, input=json.dumps({"cases": CASES}),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        theirs = json.loads(done.stdout)
        self.assertEqual(len(theirs), len(CASES))
        verdicts = set()
        for case, js in zip(CASES, theirs):
            def fetch(url, doc=case["doc"]):
                if doc is None:
                    raise guard.NotFound(url)
                if doc == "error":
                    raise OSError("boom")
                return doc
            py = guard.check_package(case["ecosystem"], case["name"], fetch)
            verdicts.add(py["verdict"])
            if case["doc"] == "error":      # the wording of a failed lookup differs; the outcome must not
                py.pop("reasons"), js.pop("reasons")
            self.assertEqual(js, py, "%s:%s" % (case["ecosystem"], case["name"]))
        self.assertEqual(verdicts, {"GO", "MAYBE", "SKIP"})


@unittest.skipUnless(NODE and (WORKER / "node_modules").is_dir(),
                     "run `npm ci --prefix worker/mcp --ignore-scripts` to test the endpoint")
class Endpoint(unittest.TestCase):
    def test_endpoint_suite_passes(self):
        done = subprocess.run([NODE, "--test", "tests/test_mcp_worker.mjs"], cwd=ROOT, capture_output=True,
                              text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-1000:])


class Package(unittest.TestCase):
    """What can be checked here of OpenAI's upload rules; the portal checks the rest."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        cls.openai = cls.manifest["extensions"]["com.openai"]
        cls.app = (WORKER / "src" / "app.js").read_text(encoding="utf-8")

    def test_versions_follow_the_release(self):
        self.assertEqual(self.manifest["version"], __version__)
        self.assertIn('export const VERSION = "%s";' % __version__, self.app)

    def test_one_public_server_with_no_sign_in_and_no_secrets(self):
        servers = json.loads((PLUGIN / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        self.assertEqual(list(servers), ["repohunter"])
        server = servers["repohunter"]
        self.assertEqual(server["type"], "streamable-http")
        self.assertEqual(server["url"], "https://mcp.repohunter.dev/mcp")
        self.assertEqual(server["extensions"]["com.openai"]["auth"], {"type": "none"})
        self.assertNotIn("headers", server)
        self.assertIn('pattern = "mcp.repohunter.dev"', (WORKER / "wrangler.toml").read_text(encoding="utf-8"))

    def test_listing_fields_fit_the_limits(self):
        face = self.openai["interface"]
        self.assertLessEqual(len(face["displayName"]), 30)
        self.assertLessEqual(len(face["shortDescription"]), 30)
        self.assertLessEqual(len(face["longDescription"]), 4000)
        self.assertIn("not a security audit", face["longDescription"])
        for key in ("composerIcon", "composerIconDark", "logo", "logoDark"):
            self.assertTrue((PLUGIN / face[key]).is_file(), key)
        self.assertTrue((PLUGIN / self.openai["onboardingSkill"]).is_file())
        for key in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
            self.assertTrue(face[key].startswith("https://"), key)
        self.assertNotIn("hooks", self.openai)
        self.assertNotIn("apps", self.openai)

    def test_review_cases_name_only_tools_the_server_has(self):
        cases = self.openai["review"]["test_cases"]
        self.assertEqual((len(cases["positive"]), len(cases["negative"])), (5, 3))
        tools = set()
        for case in cases["positive"]:
            tools.update(t.strip() for t in case["tools_triggered"].split(","))
        self.assertEqual(tools, {"check_repo", "compare_repos", "check_package"})
        for tool in tools:
            self.assertIn('server.registerTool("%s"' % tool, self.app)
        skill = (PLUGIN / "skills" / "check-before-you-build" / "SKILL.md").read_text(encoding="utf-8")
        for tool in tools:
            self.assertIn("`%s`" % tool, skill)

    def test_privacy_page_covers_the_hosted_endpoint(self):
        terms = (ROOT / "site" / "terms.html").read_text(encoding="utf-8")
        self.assertIn("mcp.repohunter.dev", terms)
        self.assertNotIn("slug)", self.app.split("console.error")[1].split("\n")[0])


if __name__ == "__main__":
    unittest.main()
