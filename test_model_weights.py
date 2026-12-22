"""Model repos: the repo's code license is not evidence about its weights, so a GO is capped until checked."""
import unittest

import repohunter_mcp as mcp
import test_gitlab_evaluate  # module import, so its test classes are not collected twice


class ModelWeightsSignalTest(unittest.TestCase):
    def test_flags_repos_that_ship_or_point_to_weights(self):
        cases = [
            {"description": "Instant voice cloning by MIT and MyShell. Audio foundation model."},
            {"description": "High-quality multi-lingual text-to-speech library"},
            {"description": "Pretrained checkpoints for image segmentation"},
            {"description": "A library", "topics": ["text-to-speech"]},
            {"description": "Robust Speech Recognition via Large-Scale Weak Supervision"},
            {"description": "A library", "topics": ["speech-recognition"]},
            {"description": "Open-weight 8B language model for local inference"},
            {"description": "Download model weights and run inference locally"},
            {"description": "Diffusion checkpoints for image generation"},
        ]
        for d in cases:
            flag = mcp.model_weights_signal(d)
            self.assertIsNotNone(flag, d)
            self.assertEqual("model-weights-license-unverified", flag["kind"])
            self.assertTrue(flag["caps_verdict"])

    def test_leaves_ordinary_and_framework_repos_alone(self):
        for d in ({"description": "A CLI tool", "topics": ["cli"]},
                  {"description": "Tensors and Dynamic neural networks in Python with strong GPU acceleration",
                   "topics": ["deep-learning", "machine-learning"]},
                  {"description": "FFmpeg is a collection of libraries and tools to process multimedia content"},
                  {"description": "Variable font weights and optical sizing for CSS"},
                  {"description": "Fast SQLite WAL checkpoints and replication"},
                  {"description": "Durable workflow execution with automatic checkpoints"},
                  {"description": "Shortest-path graph algorithms with custom edge weights"},
                  {"description": None, "topics": None}, {}):
            self.assertIsNone(mcp.model_weights_signal(d), d)


class EvaluateModelRepoTest(unittest.TestCase):
    _run = test_gitlab_evaluate.EvaluateGitLabTest._run

    def test_model_repo_go_is_capped_and_says_why(self):
        out = self._run(repo={"description": "Instant voice cloning. Audio foundation model."})
        self.assertEqual("MIT", out["license"])
        self.assertEqual("MAYBE", out["verdict"])
        self.assertIn("model-weights-license-unverified", out["signals"]["capped_by"])
        self.assertTrue(any("weights" in limit for limit in out["evidence"]["limits"]))

    def test_ordinary_repo_keeps_go(self):
        out = self._run()
        self.assertEqual("GO", out["verdict"])
        self.assertNotIn("model-weights-license-unverified",
                         {f["kind"] for f in out["signals"]["flags"]})


if __name__ == "__main__":
    unittest.main()
