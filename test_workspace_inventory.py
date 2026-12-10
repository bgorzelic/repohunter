import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repohunter_explorer.inventory import catalog, view


class WorkspaceInventoryTest(unittest.TestCase):
    def test_discovers_projects_without_opening_excluded_roots_or_files(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent)
            for name in ("My <App>", "only-git", "company", "not-a-project", "worktree"):
                (root / name).mkdir()
            (root / "My <App>" / "package.json").write_text("not valid JSON")
            (root / "My <App>" / "go.mod").touch()
            (root / "only-git" / ".git").mkdir()
            (root / "worktree" / ".git").write_text("not a valid Git file")
            (root / "company" / "Dockerfile").touch()
            (root / "link").symlink_to(root / "company", target_is_directory=True)
            iterdir = Path.iterdir

            def checked(path):
                if path == root / "company":
                    self.fail("excluded folder was inspected")
                return iterdir(path)

            with patch.object(Path, "iterdir", checked), patch.object(
                Path, "read_text", side_effect=AssertionError("project content read")
            ):
                result = catalog(root, ["COMP*"])
            self.assertEqual(result["excluded_count"], 1)
            self.assertEqual([project["name"] for project in result["projects"]], ["My <App>", "only-git", "worktree"])
            self.assertEqual(result["ecosystems"], {"Go": 1, "JavaScript / TypeScript": 1})
            self.assertIn("My &lt;App&gt;", view(result))
            with patch.object(Path, "iterdir", checked):
                allowed = catalog(root, included=["WORK*"])
            self.assertEqual([p["name"] for p in allowed["projects"]], ["worktree"])
