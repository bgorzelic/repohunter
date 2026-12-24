"""Plans must remain bound to the evidence the user reviewed."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from contextlib import redirect_stderr
from unittest.mock import patch

import repohunter as rh


class StoreApproval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "store.json"
        for name, value in (("OUT", str(self.out)), ("STORE_LOCK", str(self.out) + ".lock"),
                            ("PROFILE", {"name": "test"})):
            p = patch.object(rh, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.repo = {"id": "a/b", "pushed": "2026-12-01", "license": "MIT",
                     "dossier": {"verdict": "GO"}, "scores": {"overall": 80}}
        self.out.write_text(json.dumps({"repos": [self.repo], "machine": {"chip": "test"}}))

    def read(self):
        return json.loads(self.out.read_text())["repos"][0]

    def plan(self, callback=None):
        with patch.object(rh, "make_plan", side_effect=callback or
                          (lambda *args: {"verdict": "GO", "steps": ["review"]})):
            return rh.plan_mode("a/b")

    def test_changed_evidence_invalidates_approved_plan(self):
        self.plan()
        self.assertEqual(0, rh.decide_mode("a/b", "approve"))
        old = self.read()
        for key, value in (("pushed", "2026-12-03"), ("license", "GPL-3.0"),
                           ("dossier", {"verdict": "SKIP"}),
                           ("safety", {"level": "unknown"})):
            new = copy.deepcopy(self.repo)
            new[key] = value
            rh._carry_over(old, new)
            self.assertEqual("stale", new["integration"]["status"], key)

    def test_unchanged_evidence_preserves_approval_and_discovery(self):
        self.plan()
        rh.decide_mode("a/b", "approve")
        old = self.read()
        old.update(category="Video", why="Useful", sources=["source"])
        new = copy.deepcopy(self.repo)
        rh._carry_over(old, new)
        self.assertEqual("approved", new["integration"]["status"])
        self.assertEqual(["source"], new["sources"])

    def test_legacy_approval_requires_new_plan(self):
        old = dict(self.repo, integration={"status": "approved", "plan": {"verdict": "GO"}})
        new = copy.deepcopy(self.repo)
        rh._carry_over(old, new)
        self.assertEqual("stale", new["integration"]["status"])

    def test_cannot_approve_without_a_current_plan(self):
        self.assertEqual(1, rh.decide_mode("a/b", "approve"))
        self.assertNotEqual("approved", self.read().get("integration", {}).get("status"))

    def test_direct_store_change_blocks_approval(self):
        self.plan()
        with rh.store_txn() as store:
            store["repos"][0]["license"] = "GPL-3.0"
        self.assertEqual(1, rh.decide_mode("a/b", "approve"))

    def test_inflight_plan_cannot_restore_changed_evidence(self):
        def changed(*args):
            with rh.store_txn() as store:
                store["repos"][0]["pushed"] = "2026-12-03"
            return {"verdict": "GO", "steps": ["review"]}
        self.assertEqual(1, self.plan(changed))
        self.assertEqual("stale", self.read()["integration"]["status"])

    def test_error_is_safe_in_store_and_console(self):
        sensitive = "fixture-only-private-request-detail"
        output = io.StringIO()
        def failed(*args):
            raise RuntimeError(sensitive)
        with redirect_stdout(output):
            self.assertEqual(1, self.plan(failed))
        self.assertNotIn(sensitive, output.getvalue() + self.out.read_text())
        self.assertEqual("PLANNER_FAILED", self.read()["integration"]["error_code"])

    def test_refresh_with_an_empty_seed_keeps_hand_checked_repos(self):
        self.plan()
        rh.decide_mode("a/b", "approve")
        output = io.StringIO()
        with patch.object(rh, "CFG", {"seed": []}), \
             patch.object(rh, "machine_specs", return_value={"chip": "test"}), redirect_stdout(output):
            rh.refresh()
        self.assertEqual("approved", self.read()["integration"]["status"])
        self.assertIn("Kept the 1 repo", output.getvalue())

    def test_reject_says_rejected(self):
        self.plan()
        output = io.StringIO()
        with redirect_stdout(output):
            rh.decide_mode("a/b", "reject")
        self.assertIn("rejected", output.getvalue())
        self.assertEqual("evaluated", self.read()["integration"]["status"])

    def test_refresh_invalidates_changed_approval(self):
        self.plan()
        rh.decide_mode("a/b", "approve")
        new = dict(self.repo, license="GPL-3.0")
        with patch.object(rh, "CFG", {"seed": ["a/b"]}), \
             patch.object(rh, "machine_specs", return_value={"chip": "test"}), \
             patch.object(rh, "build_one", return_value=new):
            rh.refresh()
        self.assertEqual("stale", self.read()["integration"]["status"])

    def test_project_change_invalidates_approval(self):
        self.plan()
        with patch.object(rh, "PROFILE", {"name": "different project"}):
            self.assertEqual(1, rh.decide_mode("a/b", "approve"))

    def test_older_plan_cannot_overwrite_newer_plan(self):
        def replaced(*args):
            self.assertEqual(0, self.plan())
            return {"verdict": "SKIP", "steps": ["obsolete"]}
        self.assertEqual(1, self.plan(replaced))
        self.assertEqual("GO", self.read()["integration"]["plan"]["verdict"])

    def test_refresh_does_not_restore_a_concurrently_rejected_approval(self):
        self.plan()
        rh.decide_mode("a/b", "approve")
        def rejected(*args):
            rh.decide_mode("a/b", "reject")
            return copy.deepcopy(self.repo)
        with patch.object(rh, "CFG", {"seed": ["a/b"]}), \
             patch.object(rh, "machine_specs", return_value={"chip": "test"}), \
             patch.object(rh, "build_one", side_effect=rejected):
            rh.refresh()
        self.assertEqual("evaluated", self.read()["integration"]["status"])

    def test_backend_exception_details_do_not_reach_planner_stderr(self):
        sensitive = "fixture-only-request-metadata"
        output = io.StringIO()
        specs = {"chip": "test", "ram_gb": 16, "os": "test"}
        with patch.object(rh, "CFG", {"llm": {"backend": "ollama"}}), \
             patch.object(rh.urllib.request, "urlopen", side_effect=RuntimeError(sensitive)), \
             redirect_stderr(output):
            rh.make_plan(self.repo, specs)
        self.assertNotIn(sensitive, output.getvalue())
