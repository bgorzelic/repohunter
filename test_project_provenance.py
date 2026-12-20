"""Regression tests for RepoHunter's public ownership identity."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent
TEXT_SUFFIXES = {".html", ".js", ".json", ".md", ".py", ".toml", ".txt", ".yml"}
IGNORED_PARTS = {".git", ".venv", "__pycache__"}


class ProjectProvenance(unittest.TestCase):
    def test_public_files_use_canonical_owner(self) -> None:
        legacy = ("meetziggy/repohunter", "Chris Gorzelic", "chrisgorzelic", "Ziggy")
        violations: list[str] = []

        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
                continue
            if path.name == Path(__file__).name:
                continue
            if any(part in IGNORED_PARTS for part in path.parts):
                continue
            text = path.read_text(encoding="utf-8")
            for value in legacy:
                if value.casefold() in text.casefold():
                    violations.append(f"{path.relative_to(ROOT)}: {value}")

        self.assertEqual([], violations)

    def test_package_and_plugin_name_brian_gorzelic(self) -> None:
        self.assertIn('authors = [{ name = "Brian Gorzelic" }]', (ROOT / "pyproject.toml").read_text())
        self.assertIn('"name": "Brian Gorzelic"', (ROOT / ".claude-plugin/plugin.json").read_text())


if __name__ == "__main__":
    unittest.main()
