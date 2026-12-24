"""The explorer page leads with the map: one plain line, one row of controls, then the picture."""
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
PAGES = [ROOT / "repohunter_explorer/static/index.html", ROOT / "site/explorer/index.html"]
ORDER = ['class="intro"', 'class="toolbar"', 'id="role-summary"', 'class="workspace"',
         'id="lens-status"', 'class="status-bar"', 'class="snapshot"', 'id="investigation"']


class MapFirstLayout(unittest.TestCase):
    def test_map_comes_before_notes_and_snapshot(self) -> None:
        for page in PAGES:
            with self.subTest(page=page.parent.name):
                text = page.read_text(encoding="utf-8")
                positions = [text.index(marker) for marker in ORDER]
                self.assertEqual(positions, sorted(positions))

    def test_view_options_start_closed(self) -> None:
        for page in PAGES:
            with self.subTest(page=page.parent.name):
                self.assertIn('<details id="map-options" class="toolbar-more">', page.read_text(encoding="utf-8"))

    def test_secondary_header_actions_live_in_the_more_menu(self) -> None:
        for page in PAGES:
            with self.subTest(page=page.parent.name):
                text = page.read_text(encoding="utf-8")
                menu = text[text.index('id="more-menu"'):text.index("</header>")]
                for button in ('id="work-open"', 'id="review-open"', 'id="download"'):
                    self.assertIn(button, menu)
                self.assertNotIn('id="diligence-open"', menu)

    def test_site_copy_shares_the_packaged_script_and_styles(self) -> None:
        for name in ("app.js", "style.css"):
            with self.subTest(file=name):
                self.assertEqual((ROOT / "repohunter_explorer/static" / name).read_bytes(),
                                 (ROOT / "site/explorer" / name).read_bytes())

    def test_orbit_is_user_started_and_respects_reduced_motion(self) -> None:
        script = (ROOT / "repohunter_explorer/static/app.js").read_text(encoding="utf-8")
        orbit = script[script.index("function setupOrbit()"):script.index("async function boot()")]
        self.assertIn("button.onclick", orbit)
        self.assertIn("reducedMotion.matches", orbit)
        self.assertIn('"pointerdown", "wheel", "keydown"', orbit)
        for page in PAGES:
            self.assertIn('id="orbit-toggle"', page.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
