import re
import subprocess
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


class OneLogo(unittest.TestCase):
    def test_every_page_uses_the_same_logo_link(self) -> None:
        link = '<a class="brand" href="/"><img src="/logo.svg" alt="" width="30" height="30">RepoHunter</a>'
        for page in SITE_DIR.rglob("*.html"):
            with self.subTest(page=page.name):
                html = page.read_text(encoding="utf-8")
                self.assertEqual(html.count(link), 1)
                self.assertIn('<link rel="stylesheet" href="/brand.css">', html)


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


if __name__ == "__main__":
    unittest.main()
