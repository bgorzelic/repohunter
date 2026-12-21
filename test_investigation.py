"""Regression checks for the local-only investigation preview."""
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
