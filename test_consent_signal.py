"""Likeness-cloning repos: adopting one obliges a consent record from the person cloned. Informational, never a cap."""
import unittest

import repohunter_mcp as mcp
import test_gitlab_evaluate  # module import, so its test classes are not collected twice


class ConsentSignalTest(unittest.TestCase):
    def test_flags_voice_and_face_cloning(self):
        for d in ({"description": "Instant voice cloning by MIT and MyShell. Audio foundation model."},
                  {"description": "Zero-shot voice conversion in real time"},
                  {"description": "One-click face swap for video"},
                  {"description": "A library", "topics": ["deepfake"]},
                  {"description": "A library", "topics": ["voice-cloning"]}):
            flag = mcp.consent_signal(d)
            self.assertIsNotNone(flag, d)
            self.assertEqual("likeness-consent-required", flag["kind"])
            self.assertFalse(flag["caps_verdict"])

    def test_leaves_plain_tts_and_ordinary_repos_alone(self):
        for d in ({"description": "High-quality multi-lingual text-to-speech library"},
                  {"description": "Robust Speech Recognition via Large-Scale Weak Supervision"},
                  {"description": "Face detection for photo libraries"},
                  {"description": "A CLI tool", "topics": ["cli"]},
                  {"description": None, "topics": None}, {}):
            self.assertIsNone(mcp.consent_signal(d), d)


class EvaluateConsentTest(unittest.TestCase):
    _run = test_gitlab_evaluate.EvaluateGitLabTest._run

    def test_cloning_repo_carries_the_flag_without_changing_the_cap_reason(self):
        out = self._run(repo={"description": "Instant voice cloning. Audio foundation model."})
        kinds = {f["kind"] for f in out["signals"]["flags"]}
        self.assertIn("likeness-consent-required", kinds)
        self.assertNotIn("likeness-consent-required", out["signals"]["capped_by"])

    def test_ordinary_repo_has_no_consent_flag(self):
        kinds = {f["kind"] for f in self._run()["signals"]["flags"]}
        self.assertNotIn("likeness-consent-required", kinds)


if __name__ == "__main__":
    unittest.main()
