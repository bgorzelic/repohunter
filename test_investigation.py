"""Regression checks for the investigation command and its opt-in providers."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repohunter_explorer.investigation import coordinate, investigate, investigation_mode


def snapshot():
    return {
        "snapshot": {"digest": "abc"},
        "nodes": [{"analysis": "python-ast", "id": "private/engine.py", "role": "engine"},
                  {"analysis": "python-ast", "id": "private/feature.py", "role": "engine"},
                  {"analysis": "python-ast", "id": "private/feature_test.py", "role": "tests"}],
        "edges": [{"source": "private/feature.py", "target": "private/engine.py"}] * 2
                 + [{"source": "private/feature_test.py", "target": "private/feature.py"}],
    }


class InvestigationTest(unittest.TestCase):
    def test_offline_counts_unique_importers(self):
        with patch("http.client.HTTPConnection") as connection:
            result = investigate(snapshot())
        connection.assert_not_called()
        self.assertTrue(result["complete"])
        self.assertEqual(result["digest"], "abc")
        self.assertEqual(result["evidence"][0]["kind"], "Direct importers 1 · Direct test importers 0")
        self.assertEqual([f["evidence_ids"] for f in result["findings"]
                          if f["reviewer"] == "Test evidence"], [["E1"]])

    def test_bad_reviewers_are_isolated_and_cannot_invent_references(self):
        evidence = investigate(snapshot())["evidence"]

        def corrupt(rows):
            rows[0]["id"] = "foreign"
            return [{"evidence_ids": ["foreign"], "summary": "unsupported"}]

        def fail(rows):
            raise ValueError("private details")

        def good(rows):
            return [{"evidence_ids": [rows[0]["id"]], "summary": "review this"}]

        report = coordinate(evidence, {"bad": corrupt, "fail": fail, "ok": good})
        self.assertFalse(report["complete"])
        self.assertEqual(report["findings"][0]["evidence_ids"], ["E1"])
        self.assertEqual([e["reviewer"] for e in report["errors"]], ["bad", "fail"])
        self.assertNotIn("private details", str(report))
        with self.assertRaises(ValueError):
            coordinate(evidence + evidence, {"ok": good})

    def test_unavailable_or_invalid_model_does_not_erase_rule_reviews(self):
        with patch("http.client.HTTPConnection") as remote:
            report = investigate(snapshot(), "example:cloud")
            remote.assert_not_called()
        self.assertFalse(report["complete"])
        self.assertEqual(report["errors"][0]["reviewer"], "Local model")
        self.assertTrue(report["findings"])

    def test_loopback_gets_only_opaque_ids_and_counts(self):
        with patch("http.client.HTTPConnection") as connection:
            client = connection.return_value
            response = client.getresponse.return_value
            response.status = 200
            row = {"topic": "integration", "citation": "E1"}
            response.read.return_value = json.dumps({"done": True, "response": json.dumps(row)})
            report = investigate(snapshot(), "demo:1")
            self.assertTrue(report["complete"])
            connection.assert_called_once_with("127.0.0.1", 11434, timeout=45)
            self.assertNotIn("private/", str(client.request.call_args))
            self.assertIn("E1", str(client.request.call_args))
            self.assertTrue(any("integration test" in f["summary"] for f in report["findings"]))
            row["topic"] = "one question"
            response.read.return_value = json.dumps({"done": True, "response": json.dumps(row)})
            self.assertFalse(investigate(snapshot(), "demo:1")["complete"])

    def test_incomplete_model_still_yields_exclusive_offline_output(self):
        graph = json.loads((Path(__file__).parent / "site/explorer/api/map.json").read_bytes())
        with tempfile.TemporaryDirectory() as tmp, patch("repohunter_explorer.build_map", return_value=graph):
            out = Path(tmp) / "review.html"
            args = ["--repo", ".", "--model", "invalid/cloud", "-o", str(out)]
            self.assertEqual(investigation_mode(args), 1)
            original = out.read_bytes()
            self.assertNotIn(b"invalid/cloud", original)
            self.assertIn(b'"investigation":', original)
            self.assertIn(b'renderInvestigation', original)
            with self.assertRaises(SystemExit):
                investigation_mode(args)
            self.assertEqual(out.read_bytes(), original)

    def test_mocks_and_type_only_edges_are_not_direct_test_evidence(self):
        for detail in ({"kind": "mock"}, {"type_only": True}):
            g = snapshot()
            g["edges"][-1].update(detail)
            report = investigate(g)
            self.assertTrue(all(not row["test_importers"] for row in report["evidence"]))
            self.assertEqual(len(report["evidence"]), 1 if "kind" in detail else 2)

    def test_cloud_requires_consent_even_with_a_key(self):
        with patch("http.client.HTTPSConnection") as request, self.assertRaises(SystemExit):
            investigation_mode(["--repo", ".", "-o", "refuse.html", "--provider", "claude", "--model", "example"])
        request.assert_not_called()

    def test_remote_contracts_reject_unknown_ids_and_never_send_paths(self):
        for provider, host, envelope in [
            ("claude", "api.anthropic.com", lambda t: {"stop_reason": "end_turn", "content": [{"text": t}]}),
            ("gemini", "generativelanguage.googleapis.com", lambda t: {
                "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": t}]}}]}),
            ("openai", "api.openai.com", lambda t: {"choices": [{"finish_reason": "stop", "message": {"content": t}}]}),
        ]:
            with self.subTest(provider=provider), patch.dict("os.environ", {
                "ANTHROPIC_API_KEY": "fixture", "GEMINI_API_KEY": "fixture", "OPENAI_API_KEY": "fixture"
            }), patch("http.client.HTTPSConnection") as conn:
                response = conn.return_value.getresponse.return_value
                response.status = 200
                for key in ("E1", "E9"):
                    response.read.return_value = json.dumps(envelope(json.dumps({"citation": key, "topic": "rollback"})))
                    r = investigate(snapshot(), "demo", provider=provider, allow_remote=True)
                    self.assertEqual(r["complete"], key == "E1")
                    self.assertEqual(conn.call_args.args[0], host)
                    body = conn.return_value.request.call_args.args[2]
                    self.assertNotIn("private/", body)
                    self.assertNotIn("fixture", str(r))
                    self.assertIn("test_importers", body)

    def test_group_install_examples_and_separate_shell(self):
        from repohunter_explorer.investigation import scan_inputs
        text = "curl https://example.org/install | sh"
        scan = scan_inputs([("README.md", text), ("INSTALL.md", text), ("start.sh", text)])
        self.assertEqual(len(scan["groups"]), 2)
        self.assertEqual(scan["groups"][0]["files"], ["README.md", "INSTALL.md"])
        self.assertNotIn("example.org", str(scan))

    def test_challenge_disallows_foreign_or_inconsistent_claims(self):
        for bad in ("No tests exist", "Direct importers 212", "Covered by tests"):
            with patch("repohunter_explorer.investigation._architecture",
                       return_value=[{"summary": bad, "evidence_ids": ["E1"]}]):
                result = investigate(snapshot())
            self.assertFalse(result["complete"])
            self.assertNotIn(bad, str(result))
            self.assertEqual(result["errors"][0]["reviewer"], "Challenge")

    def test_missing_history_and_empty_sources_do_not_create_matches(self):
        g = snapshot()
        for n in g["nodes"]:
            n.update(authorship=None, declarations=None, sha256="fixture", bytes=0)
        r = investigate(g)
        self.assertTrue(r["complete"])
        self.assertEqual(r["provenance"]["matches"], [])
        self.assertEqual(r["provenance"]["markers"], [])
        self.assertEqual({e["reviewer"] for e in r["events"] if e["state"] == "complete"},
                         set(r["reviewers"]))

    def test_recorded_review_matches_public_snapshot(self):
        g = json.loads((Path(__file__).parent / "site/explorer/api/map.json").read_bytes())
        review = g["investigation"]
        expected = investigate(g)
        for key in ("digest", "evidence", "findings", "provenance", "challenge"):
            self.assertEqual(review[key], expected[key])
        files = {n["id"] for n in g["nodes"]}
        for group in review["security"]["groups"]:
            self.assertTrue(set(group["files"]) <= files)

    def test_partial_scan_is_visible_in_live_and_saved_states(self):
        seen = []
        r = investigate(snapshot(), skipped=2, publish=lambda event: seen.append(event["events"][-1]))
        self.assertFalse(r["complete"])
        self.assertIn("2", r["errors"][0]["error"])
        states = [e["state"] for e in seen if e["reviewer"] == "Security"]
        self.assertEqual(states, ["running", "incomplete"])
        self.assertEqual(r["events"], seen)
