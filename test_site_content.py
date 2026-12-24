import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

from repohunter_mcp import __version__


ROOT = Path(__file__).parent
SITE_DIR = ROOT / "site"
# The Web Analytics site *token*. Cloudflare's site *tag* looks the same but its beacon is rejected.
ANALYTICS_TOKEN = "942706a7f7a74a36b1b326ee7131da37"


class HomepagePositioning(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.homepage = (SITE_DIR / "index.html").read_text(encoding="utf-8")

    def test_explains_general_assistant_comparison_without_unmeasured_claims(self) -> None:
        self.assertIn("Why use RepoHunter instead of ChatGPT or Claude Code?", self.homepage)
        self.assertIn("We do not yet claim RepoHunter is cheaper or faster.", self.homepage)
        self.assertIn("provider-reported tokens", self.homepage)
        self.assertIn("the measured benefit is still an open question", self.homepage)

    def test_preserves_limits_and_maintainer_respect(self) -> None:
        self.assertIn(
            "not a security audit, a guarantee, or a verdict on a maintainer",
            self.homepage,
        )
        self.assertIn("Missing or stale evidence should remain visible", self.homepage)


class PagesWorkUnderTheirOwnPolicy(unittest.TestCase):
    def test_remote_images_are_allowed_by_the_csp(self) -> None:
        headers = (SITE_DIR / "_headers").read_text(encoding="utf-8")
        allowed = re.search(r"img-src ([^;]+);", headers).group(1).split()
        for page in sorted(SITE_DIR.rglob("*.html")):
            for src in re.findall(r'<img[^>]*\ssrc="(https://[^"\']+)"', page.read_text(encoding="utf-8")):
                with self.subTest(page=page.name, src=src):
                    self.assertIn("https://" + urlparse(src).netloc, allowed)

    def test_every_page_has_one_beacon_with_the_site_token(self) -> None:
        for page in sorted(SITE_DIR.rglob("*.html")):
            if page.name in ("r.html", "connect.html"):
                self.assertNotIn("cloudflareinsights", page.read_text())
                continue
            if page.name == "404.html":
                continue
            with self.subTest(page=page.name):
                tokens = re.findall(r"""data-cf-beacon='{"token":"(\w+)"}'""", page.read_text(encoding="utf-8"))
                self.assertEqual(tokens, [ANALYTICS_TOKEN])


class ScoreExplanation(unittest.TestCase):
    """The report page shows how the score adds up, so it must use the scorer's own numbers."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.report = (SITE_DIR / "r.html").read_text(encoding="utf-8")
        cls.worker = (ROOT / "worker" / "badge-worker.js").read_text(encoding="utf-8")

    def test_browser_metadata_scorer_matches_worker(self):
        lookup = (SITE_DIR / "lookup.js").read_text()
        for start, end in (("function days(", "const vColor"), ("function apiJSON(", "function notFound(")):
            self.assertIn(self.worker[self.worker.index(start):self.worker.index(end)].strip(), lookup)

    def test_weights_match_the_scorer(self) -> None:
        scorer = re.search(r"pop \* ([\d.]+) \+ fresh \* ([\d.]+) \+ health \* ([\d.]+) \+ mat \* ([\d.]+)", self.worker)
        shown = re.findall(r'\["(?:popularity|freshness|health|maturity)",s\.\w+,([\d.]+),', self.report)
        self.assertEqual([float(w) for w in scorer.groups()], [float(w) for w in shown])

    def test_cutoffs_match_the_scorer(self) -> None:
        scorer = re.search(r'overall >= (\d+) \? "GO" : overall >= (\d+) \? "MAYBE"', self.worker)
        shown = re.search(r"GO_AT=(\d+), MAYBE_AT=(\d+)", self.report)
        self.assertEqual(scorer.groups(), shown.groups())

    def test_homepage_check_uses_the_same_cutoffs(self) -> None:
        scorer = re.search(r'overall >= (\d+) \? "GO" : overall >= (\d+) \? "MAYBE"', self.worker)
        homepage = (SITE_DIR / "index.html").read_text(encoding="utf-8")
        check = re.search(r"overall>=(\d+)\?'GO':overall>=(\d+)\?'MAYBE'", homepage)
        self.assertEqual(scorer.groups(), check.groups())


class PublicExplorer(unittest.TestCase):
    def test_workbench_is_a_synthetic_example(self) -> None:
        demo = SITE_DIR / "explorer"
        graph = json.loads((demo / "api" / "workbench.json").read_text())
        self.assertEqual(graph["repository"], "storefront")
        self.assertEqual(graph["snapshot"]["state"], "clean")
        self.assertEqual({n["id"] for n in graph["nodes"] if n["decisions"]["untested_hotspot"]},
                         {"checkout.py", "pricing.py", "shipping.py", "tax.py"})
        self.assertIn("pricing.py", graph["agent_scopes"]["checkout.py"]["read_only_paths"])
        self.assertIn("/explorer/?workbench=demo", (SITE_DIR / "index.html").read_text())

    def test_public_cycle_uses_only_the_checkout_fixture(self) -> None:
        demo = SITE_DIR / "explorer"
        graph = json.loads((demo / "api" / "cycle.json").read_text())
        self.assertEqual({n["id"] for n in graph["nodes"]}, {"pricing.py", "checkout.py", "test_checkout.py"})
        result = graph["recheck"]
        self.assertEqual(result["selected"], "pricing.py")
        self.assertEqual(result["head"], graph["snapshot"]["head"])
        self.assertEqual(result["changed_count"], 1)
        self.assertEqual(result["before"], result["after"])
        self.assertEqual(result["after"], {"importers": 1, "direct_tests": 0})
        self.assertIn("/explorer/?cycle=demo", (SITE_DIR / "index.html").read_text())

    def test_public_demo_uses_native_assets(self) -> None:
        demo = SITE_DIR / "explorer"
        native = ROOT / "repohunter_explorer" / "static"
        for name in ("app.js", "style.css", "cycle.js", "queue.js", "workbench.js", "control.js", "control.css", "review.js", "recommend.js", "assignment.js", "metrics.js", "buyer.js", "diligence.js", "investigation.js"):
            self.assertEqual((demo / name).read_bytes(), (native / name).read_bytes())
        graph = json.loads((demo / "api" / "map.json").read_text())
        self.assertEqual(graph["schema"], "repohunter.map.v1")
        self.assertEqual(graph["snapshot"]["state"], "clean")
        self.assertTrue(graph["nodes"])
        self.assertTrue(graph["edges"])
        self.assertIn('href="/explorer/"', (SITE_DIR / "index.html").read_text())


class OneLogo(unittest.TestCase):
    def test_every_page_uses_the_same_logo_link(self) -> None:
        link = '<a class="brand" href="/"><img src="/logo-mark.svg" alt="" width="34" height="34">RepoHunter</a>'
        for page in SITE_DIR.rglob("*.html"):
            if page.relative_to(SITE_DIR).parts[0] == "explorer":
                continue  # the exported explorer app carries its own header
            with self.subTest(page=page.name):
                html = page.read_text(encoding="utf-8")
                self.assertEqual(html.count(link), 1)
                self.assertIn('<link rel="stylesheet" href="/brand.css">', html)

    def test_site_logo_is_the_master_logo(self) -> None:
        self.assertEqual((SITE_DIR / "logo.svg").read_bytes(), (ROOT / "logo.svg").read_bytes())

    def test_header_mark_keeps_the_master_geometry(self) -> None:
        shapes = re.compile(r'<(?:ellipse|circle) [^>]*?(?= fill=|/>)')
        master = set(shapes.findall((ROOT / "logo.svg").read_text(encoding="utf-8")))
        mark = set(shapes.findall((SITE_DIR / "logo-mark.svg").read_text(encoding="utf-8")))
        # Wings, head and eyes are the master's. Only the thorax is drawn a touch heavier for small sizes.
        self.assertGreaterEqual(len(master & mark), 7)

    def test_raster_icons_are_whole_images(self) -> None:
        sizes = {"favicon-16.png": 16, "favicon-32.png": 32, "apple-touch-icon.png": 180, "icon-512.png": 512}
        for name, size in sizes.items():
            with self.subTest(icon=name):
                data = (SITE_DIR / name).read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual((int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")), (size, size))


class SharedChrome(unittest.TestCase):
    def test_every_page_carries_the_current_header_and_footer(self) -> None:
        check = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "site_chrome.py"), "--check"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(check.returncode, 0, check.stderr)


class InnerPages(unittest.TestCase):
    GUIDES = ("ai-agent-safely ai-gave-you-code dependency-hell deploy-free dont-reinvent first-contribution "
              "is-this-repo-good read-a-readme read-errors self-hosting-101 stop-leaking-secrets "
              "supply-chain-basics terminal-guide vibe-coding-safely what-is-mcp git-guide reuse-it-right").split()
    RESTYLED = ("learn", "free", "lineage", "r", "about", "terms", "dickie-integration")

    def test_guides_share_one_stylesheet(self) -> None:
        for name in self.GUIDES:
            with self.subTest(page=name):
                html = (ROOT / "site" / f"{name}.html").read_text(encoding="utf-8")
                self.assertIn('<link rel="stylesheet" href="/guide.css">', html)
                self.assertNotIn("<style>", html)

    def test_inner_pages_keep_to_the_design_system(self) -> None:
        emoji = re.compile("[\U0001F000-\U0001FAFF\u2600-\u26FF\u2B50]")
        for name in self.GUIDES + list(self.RESTYLED):
            with self.subTest(page=name):
                html = (ROOT / "site" / f"{name}.html").read_text(encoding="utf-8")
                self.assertIsNone(emoji.search(html))
                for banned in ("background:var(--grad)", "radial-gradient", "text-transform:uppercase", "box-shadow", "border-radius:999px"):
                    self.assertNotIn(banned, html)


class ConnectPrivacy(unittest.TestCase):
    def test_scanner_entry_points_and_data_boundary(self):
        for name in ("index", "install", "r"):
            self.assertIn('href="/connect', (SITE_DIR / f"{name}.html").read_text())
        page = (SITE_DIR / "connect.html").read_text()
        self.assertIn("connect-src https://repohunter.dev/api/github-device;", page)
        self.assertIn('name="referrer" content="no-referrer"', page)
        self.assertEqual(re.findall(r'<script[^>]+src="([^"]+)"', page), ["/connect.js"])
        self.assertIn("/scan-worker.js\n  Content-Security-Policy: default-src 'none'; connect-src https://api.github.com",
                      (SITE_DIR / "_headers").read_text())
        worker = (SITE_DIR / "scan-worker.js").read_text()
        for setting in ('cache: "no-store"', 'credentials: "omit"', 'redirect: "error"', 'referrerPolicy: "no-referrer"'):
            self.assertIn(setting, worker)
        for forbidden in ("localStorage", "sessionStorage", "indexedDB", "console.", "innerHTML", "sendBeacon"):
            self.assertNotIn(forbidden, worker + (SITE_DIR / "connect.js").read_text())


class LaunchCounts(unittest.TestCase):
    def test_every_page_loads_the_counter_and_it_identifies_nobody(self):
        for page in sorted(SITE_DIR.rglob("*.html")):
            if page.name == "connect.html":
                self.assertNotIn("/track.js", page.read_text())
                continue
            if "explorer" in page.relative_to(SITE_DIR).parts:
                continue
            with self.subTest(page=str(page.relative_to(SITE_DIR))):
                self.assertEqual(1, page.read_text(encoding="utf-8").count('<script defer src="/track.js"></script>'))
        js = (SITE_DIR / "track.js").read_text(encoding="utf-8")
        for banned in ("document.cookie", "localStorage", "randomUUID", "getRandomValues", "userAgent", "referrer"):
            self.assertNotIn(banned, js)
        self.assertIn("doNotTrack", js)
        self.assertIn("globalPrivacyControl", js)
        self.assertIn("https://img.repohunter.dev", (SITE_DIR / "_headers").read_text(encoding="utf-8"))
        self.assertIn("Anonymous action counts", (SITE_DIR / "terms.html").read_text(encoding="utf-8"))

    def test_every_counted_word_is_on_the_worker_allowlist(self):
        worker = (ROOT / "worker" / "badge-worker.js").read_text(encoding="utf-8")
        block = worker[worker.index("const EVENTS = {"):worker.index("const EVENT_ORIGINS")]
        allowed = {name: set(re.findall(r'"([^"]*)"', words))
                   for name, words in re.findall(r"(\w+): \[([^\]]*)\]", block)}
        used = set()
        for path in list(SITE_DIR.rglob("*.html")) + [SITE_DIR / "rh.js"]:
            if "explorer" in path.relative_to(SITE_DIR).parts:
                continue
            text = path.read_text(encoding="utf-8")
            used |= set(re.findall(r'data-track="(\w+):([\w-]+)"', text))
            used |= set(re.findall(r"""rhTrack\(['"](\w+)['"],\s*['"]([\w-]+)['"]\)""", text))
        self.assertGreater(len(used), 10)
        for event, detail in sorted(used):
            with self.subTest(event=event, detail=detail):
                self.assertIn(detail, allowed.get(event, ()))

    @unittest.skipUnless(shutil.which("node"), "Node required for the endpoint check")
    def test_endpoint_stores_only_fixed_words(self):
        result = subprocess.run(["node", "--test", "tests/test_events.mjs"], cwd=ROOT,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


class StartPage(unittest.TestCase):
    def test_plain_language_page_is_wired_in(self) -> None:
        html = (ROOT / "site" / "start.html").read_text(encoding="utf-8")
        for verdict in ("Fine to build on", "Check this first", "Avoid, or look for another"):
            self.assertIn(verdict, html)
        self.assertIn("not a security check", html)
        for href in ("/free", "/learn", "/explorer/", "/install", "/is-this-repo-good"):
            self.assertIn('href="%s"' % href, html)
        self.assertIn("https://repohunter.dev/start<", (ROOT / "site" / "sitemap.xml").read_text(encoding="utf-8"))
        self.assertIn('href="/start"', (ROOT / "site" / "index.html").read_text(encoding="utf-8"))


class RepoAnalysisPages(unittest.TestCase):
    PAGES = ("compare", "trending")

    def test_pages_are_wired_in(self) -> None:
        sitemap = (ROOT / "site" / "sitemap.xml").read_text(encoding="utf-8")
        home = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        for name in self.PAGES:
            self.assertIn("https://repohunter.dev/%s<" % name, sitemap)
            self.assertIn('href="/%s"' % name, home)

    def test_pages_score_with_the_shared_scorer_and_never_inject_markup(self) -> None:
        for name in self.PAGES:
            html = (ROOT / "site" / (name + ".html")).read_text(encoding="utf-8")
            self.assertIn('<script src="/lookup.js"></script>', html)
            for unsafe in ("innerHTML", "insertAdjacentHTML", "document.write"):
                self.assertNotIn(unsafe, html, name)
            self.assertIn("not a security", html)

    def test_trending_does_not_claim_to_be_githubs_trending(self) -> None:
        html = (ROOT / "site" / "trending.html").read_text(encoding="utf-8")
        self.assertIn("not GitHub's own trending page", html)


class InstallPins(unittest.TestCase):
    def test_install_commands_pin_the_current_version(self) -> None:
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
        found = 0
        for name in filter(None, files):
            if name in ("CHANGELOG.md", "test_site_content.py") or not (ROOT / name).is_file():
                continue
            text = (ROOT / name).read_text(encoding="utf-8", errors="ignore")
            for pin in re.findall(r"bgorzelic/repohunter@v(\d+\.\d+\.\d+)", text):
                found += 1
                with self.subTest(file=name):
                    self.assertEqual(pin, __version__)
        self.assertGreater(found, 0)


class PublishedScoringExample(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required to run the Worker")
    def test_published_result_matches_worker_report(self) -> None:
        page = (SITE_DIR / "scoring.html").read_text(encoding="utf-8")
        published = re.search(r"(\d+)/100, giving (GO|MAYBE|SKIP)\b", page)
        if published is None:
            self.fail("The scoring page must show the example's score and verdict")

        # Replay the GitHub snapshot cited by the page as of December 7, 2026.
        completed = subprocess.run(
            ["node", "--input-type=module", "-"],
            input="""
import { readFileSync } from 'node:fs';
const source = readFileSync('worker/badge-worker.js');
const { default: worker } = await import(
  'data:text/javascript;base64,' + source.toString('base64')
);
Date.now = () => Date.parse('2026-12-07T12:00:00Z');
globalThis.caches = { default: { match: async () => undefined, put: async () => {} } };
globalThis.fetch = async (url) => {
  if (url !== 'https://api.github.com/repos/octocat/Hello-World') {
    throw new Error('Unexpected GitHub URL: ' + url);
  }
  return new Response(JSON.stringify({
    full_name: 'octocat/Hello-World',
    html_url: 'https://github.com/octocat/Hello-World',
    stargazers_count: 4104,
    created_at: '2011-01-26T19:01:12Z',
    pushed_at: '2024-08-20T23:54:42Z',
    archived: false,
    license: null,
  }));
};
const response = await worker.fetch(
  new Request('https://example.test/api/repo/octocat/Hello-World'),
  {},
  { waitUntil() {} }
);
if (!response.ok) throw new Error('Worker returned HTTP ' + response.status);
console.log(await response.text());
""",
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(report["scores"]["overall"], int(published[1]), "Published score drifted")
        self.assertEqual(report["verdict"], published[2], "Published verdict drifted")


class OneLineInstaller(unittest.TestCase):
    """site/install.sh is piped into a shell by strangers, so it stays small and predictable."""

    def setUp(self):
        self.root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
        with open(os.path.join(self.root, "install.sh"), encoding="utf-8") as f:
            self.script = f.read()

    def test_parses_as_posix_sh(self):
        done = subprocess.run(["sh", "-n", os.path.join(self.root, "install.sh")], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_runs_nothing_until_the_whole_file_arrived(self):
        self.assertTrue(self.script.rstrip().endswith('main "$@"'))

    def _run(self, *args, **env):
        base = {k: v for k, v in os.environ.items() if not k.startswith("REPOHUNTER_")}
        return subprocess.run(["sh", os.path.join(self.root, "install.sh"), *args], capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, env=dict(base, **env))

    def test_reaches_only_known_hosts_and_asks_for_no_privileges(self):
        hosts = set(re.findall(r"https?://([^/\s\"')]+)", self.script))
        self.assertEqual(hosts, {"repohunter.dev", "docs.astral.sh", "astral.sh", "github.com",
                                 "raw.githubusercontent.com"})
        self.assertNotIn("sudo ", self.script.replace("no sudo", ""))
        self.assertNotRegex(self.script, r"\brm\s+-")
        self.assertNotIn("eval ", self.script)

    def test_pins_no_release_so_it_never_goes_stale(self):
        self.assertNotRegex(self.script, r"repohunter==\d")

    def test_dry_run_prints_the_commands_and_runs_none(self):
        done = self._run("--dry-run", "--method", "uv", "--version", "0.13.1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("$ uv tool install --upgrade repohunter==0.13.1", done.stdout)
        self.assertIn("First things to try", done.stdout)

    def test_with_no_terminal_it_connects_no_agent_unless_told(self):
        done = self._run("--dry-run", "--method", "uv")
        self.assertNotIn("Connecting", done.stdout)
        told = self._run("--dry-run", "--method", "uv", REPOHUNTER_CONNECT="all")
        self.assertEqual(told.returncode, 0, told.stderr)

    def test_bad_input_stops_before_anything_runs(self):
        for args in (["--method", "brew"], ["--frob"], ["--version", "latest; rm"], ["--method"]):
            done = self._run(*args)
            self.assertEqual(done.returncode, 1, args)
            self.assertNotIn("$ ", done.stdout)

    def test_a_first_run_target_that_is_not_a_repo_is_skipped(self):
        done = self._run("--dry-run", "--method", "uv", "--try", "x; touch /tmp/pwned")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("is not owner/repo", done.stdout)
        good = self._run("--dry-run", "--method", "uv", "--try", "fastapi/fastapi")
        self.assertRegex(good.stdout, r"\$ \S*repohunter fastapi/fastapi")

    def test_help_lists_every_option_the_script_reads(self):
        text = self._run("--help").stdout
        for flag in set(re.findall(r"^\s+(--[a-z-]+)[)|=]", self.script, re.M)) - {"--help"}:
            self.assertIn(flag, text)

    def test_install_page_and_readme_show_the_same_command(self):
        command = "curl -fsSL https://repohunter.dev/install.sh | sh"
        with open(os.path.join(self.root, "install.html"), encoding="utf-8") as f:
            self.assertIn(command, f.read())
        with open(os.path.join(self.root, "..", "README.md"), encoding="utf-8") as f:
            self.assertIn(command, f.read())
        with open(os.path.join(self.root, "_headers"), encoding="utf-8") as f:
            self.assertIn("/install.sh\n  Content-Type: text/plain", f.read())


class SiteDeploy(unittest.TestCase):
    """The site only reaches repohunter.dev through this workflow, so its order is pinned."""

    def setUp(self):
        root = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(root, ".github", "workflows", "deploy-site.yml"), encoding="utf-8") as f:
            self.workflow = f.read()
        sys.path.insert(0, os.path.join(root, "scripts"))
        import smoke_check_site
        self.smoke = smoke_check_site

    def test_release_check_runs_before_the_deploy_and_smoke_check_after(self):
        order = [self.workflow.index(text) for text in (
            "Check the deploy secrets exist", "smoke_check_site.py --release-published",
            "pages deploy site --project-name=repohunter", "smoke_check_site.py --wait")]
        self.assertEqual(order, sorted(order))

    def test_deploys_after_the_pypi_workflow_by_its_real_name(self):
        root = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(root, ".github", "workflows", "publish.yml"), encoding="utf-8") as f:
            name = re.search(r"^name:\s*(.+)$", f.read(), re.M).group(1).strip()
        self.assertIn('workflows: ["%s"]' % name, self.workflow)

    def test_smoke_check_reads_the_version_the_package_ships(self):
        import repohunter_mcp
        self.assertEqual(self.smoke.pinned_version(), repohunter_mcp.__version__)

    def test_smoke_check_covers_both_installers(self):
        self.assertEqual([path for path, _ in self.smoke.FILES], ["/install.sh", "/install.ps1"])


class WindowsInstaller(unittest.TestCase):
    """site/install.ps1 mirrors install.sh. CI has no PowerShell, so these read the text."""

    def setUp(self):
        self.root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
        with open(os.path.join(self.root, "install.ps1"), encoding="utf-8") as f:
            self.script = f.read()
        with open(os.path.join(self.root, "install.sh"), encoding="utf-8") as f:
            self.shell = f.read()

    def test_reaches_the_same_hosts_as_the_shell_installer(self):
        hosts = lambda text: set(re.findall(r"https?://([^/\s\"')]+)", text))
        self.assertEqual(hosts(self.script), hosts(self.shell))

    def test_never_closes_the_terminal_it_was_piped_into(self):
        exits = [line.strip() for line in self.script.splitlines()
                 if re.search(r"\bexit\b", line) and not line.lstrip().startswith("#")]
        self.assertEqual(exits, ["if ($MyInvocation.MyCommand.Path) { exit 1 }"])

    def test_runs_on_windows_powershell_5(self):
        code = "\n".join(line for line in self.script.splitlines() if not line.lstrip().startswith("#"))
        for newer in ("&&", "||", "??", "?.", " ? "):
            self.assertNotIn(newer, code, "%r needs PowerShell 7" % newer)

    def test_pins_no_release_and_asks_for_no_privileges(self):
        self.assertNotRegex(self.script, r"repohunter==\d")
        for word in ("RunAs", "Set-ExecutionPolicy", "Remove-Item", "Start-Process"):
            self.assertNotIn(word, self.script)

    def test_offers_the_same_choices_and_commands_as_the_shell_installer(self):
        for name in ("METHOD", "VERSION", "CONNECT", "TRY", "YES"):
            self.assertIn("REPOHUNTER_" + name, self.script)
            self.assertIn("REPOHUNTER_" + name, self.shell)
        for words in (("mcp", "add", "repohunter"), ("extensions", "install"), ("tool", "install", "--upgrade"),
                      ("scan", "--repo")):
            self.assertRegex(self.shell, r"\W+".join(words))
            self.assertRegex(self.script, r"\W+".join(words))

    def test_install_page_and_readme_show_the_command(self):
        command = "irm https://repohunter.dev/install.ps1 | iex"
        for path in (os.path.join(self.root, "install.html"), os.path.join(self.root, "..", "README.md")):
            with open(path, encoding="utf-8") as f:
                self.assertIn(command, f.read())
        with open(os.path.join(self.root, "_headers"), encoding="utf-8") as f:
            self.assertIn("/install.ps1\n  Content-Type: text/plain", f.read())


class PinnedInstallCommandsSurviveCloudflare(unittest.TestCase):
    """Cloudflare's email obfuscation reads `repohunter@v0.13.1` as an address and replaces it
    with a link that only JavaScript restores. Agents, crawlers and curl then see a broken
    install command. Markup between <!--email_off--> and <!--/email_off--> is left alone."""

    def test_every_pinned_ref_in_markup_is_inside_email_off(self):
        import glob, re
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
        pages = glob.glob(os.path.join(root, "**", "*.html"), recursive=True)
        self.assertTrue(pages)
        for page in pages:
            with open(page, encoding="utf-8") as f:
                text = f.read()
            markup = re.sub(r"<script\b.*?</script>", "", text, flags=re.S)
            exposed = re.sub(r"<!--email_off-->.*?<!--/email_off-->", "", markup, flags=re.S)
            self.assertIsNone(re.search(r"[\w.-]+@v\d", exposed),
                              "%s has a pinned ref outside <!--email_off-->" % os.path.relpath(page, root))



if __name__ == "__main__":
    unittest.main()
