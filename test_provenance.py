"""Tests for provenance. Run from this directory: python -m unittest test_provenance"""

from __future__ import annotations

import unittest

from repohunter_explorer.provenance import parse_declarations

EMPTY = {"tools": [], "models": [], "human": False, "conflict": False}


class Shape(unittest.TestCase):
    def test_missing_input_returns_all_keys_empty(self):
        for text in ("", "\n\n", "Fix typo in README"):
            with self.subTest(text=text):
                self.assertEqual(parse_declarations(text), EMPTY)

    def test_rejects_non_string(self):
        with self.assertRaises(TypeError):
            parse_declarations(None)  # type: ignore[arg-type]


class CoauthorLabels(unittest.TestCase):
    def test_claude_coauthor_version_label(self):
        result = parse_declarations("Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>")
        self.assertEqual(result, {"tools": ["Claude"], "models": ["Claude Opus 4.8"],
                                  "human": False, "conflict": False})

    def test_fable_family_is_a_model(self):
        self.assertEqual(parse_declarations("Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>")["models"],
                         ["Claude Fable 5.2"])
        self.assertEqual(parse_declarations("AI-Model: claude-fable-5-2")["models"], ["claude-fable-5-2"])

    def test_label_case_is_canonical(self):
        result = parse_declarations("co-authored-by: claude sonnet 4.5 <NoReply@Anthropic.com>")
        self.assertEqual(result["models"], ["Claude Sonnet 4.5"])

    def test_unversioned_or_non_family_labels_give_tool_only(self):
        for line in ("Co-authored-by: Claude <noreply@anthropic.com>",
                     "Co-authored-by: Claude Opus <noreply@anthropic.com>",
                     "Co-authored-by: Claude Code 5 <noreply@anthropic.com>"):
            with self.subTest(line=line):
                self.assertEqual(parse_declarations(line)["tools"], ["Claude"])
                self.assertEqual(parse_declarations(line)["models"], [])

    def test_unrecognized_address_extra_words_and_signoff_give_nothing(self):
        for line in ("Co-Authored-By: Claude Opus 4.8 <person@example.invalid>",
                     "Co-authored-by: Claude Opus 4.8 Someone <noreply@anthropic.com>",
                     "Signed-off-by: Claude Opus 4.8 <noreply@anthropic.com>",
                     "Co-authored-by: Claude Smith <12345+claude-smith@users.noreply.github.com>"):
            with self.subTest(line=line):
                self.assertEqual(parse_declarations(line), EMPTY)

    def test_copilot_exact_bot_address(self):
        line = "Co-authored-by: Copilot <198982749+Copilot@users.noreply.github.com>"
        self.assertEqual(parse_declarations(line)["tools"], ["Copilot"])


class Declarations(unittest.TestCase):
    def test_tool_and_model_fields(self):
        result = parse_declarations("AI-Tool: Gemini\nAssisted-by: Codex\nModel: gpt-4o\n"
                                    "AI-Model: gemini-2.5-pro")
        self.assertEqual(result["tools"], ["Codex", "Gemini"])
        self.assertEqual(result["models"], ["gemini-2.5-pro", "gpt-4o"])
        self.assertTrue(result["conflict"])  # two distinct models

    def test_agent_colon_model_form(self):
        result = parse_declarations("Assisted-by: Claude:claude-opus-4-1-20250805")
        self.assertEqual(result["tools"], ["Claude"])
        self.assertEqual(result["models"], ["claude-opus-4-1-20250805"])

    def test_model_alone_does_not_infer_tool(self):
        self.assertEqual(parse_declarations("Model: gpt-4o")["tools"], [])


class Negatives(unittest.TestCase):
    def test_unlisted_models_and_tools_are_denied(self):
        for line in ("Model: resnet50", "Model: Claude Opus", "Model: sonnet",
                     "Model: gpt-4o; rm -rf /", "AI-Tool: openapi-generator",
                     "Assisted-by: Gemini Lopez", "Generated-by: protoc",
                     "AI-Model: llama-3-70b"):
            with self.subTest(line=line):
                self.assertEqual(parse_declarations(line), EMPTY)

    def test_prose_and_unknown_keys_are_not_trailers(self):
        for text in ("Ask Copilot to review later", "fix: copilot crash on start",
                     "Refs: discussed with the gemini team",
                     "\U0001f916 Generated with [Claude Code](https://claude.com/claude-code)",
                     "  Model gpt-4o"):
            with self.subTest(text=text):
                self.assertEqual(parse_declarations(text), EMPTY)

    def test_only_final_paragraph_is_read(self):
        text = "Subject\n\nModel: gpt-4o\nAI-Tool: Claude\n\nReviewed-on: https://example.invalid/1"
        self.assertEqual(parse_declarations(text), EMPTY)


class Human(unittest.TestCase):
    def test_only_explicit_affirmative_counts(self):
        self.assertTrue(parse_declarations("Human-Involvement: reviewed and edited")["human"])
        for text in ("Human-Reviewed: no", "AI-Used: no",
                     "Signed-off-by: Jane Roe <jane@example.com>",
                     "Co-authored-by: Jane Roe <jane@example.com>"):
            with self.subTest(text=text):
                self.assertEqual(parse_declarations(text), EMPTY)


class MixedAndConflicts(unittest.TestCase):
    def test_ai_plus_human_is_mixed_not_conflict(self):
        result = parse_declarations("Co-Authored-By: Claude <noreply@anthropic.com>\n"
                                    "Human-Reviewed: yes")
        self.assertEqual(result, {"tools": ["Claude"], "models": [], "human": True,
                                  "conflict": False})

    def test_no_ai_with_ai_evidence_conflicts(self):
        for text in ("Co-Authored-By: Claude <noreply@anthropic.com>\nAI-Used: no",
                     "Model: gpt-4o\nAI-Generated: false", "AI-Assisted: yes\nAI-Used: none"):
            with self.subTest(text=text):
                self.assertTrue(parse_declarations(text)["conflict"])

    def test_same_model_in_two_forms_is_not_a_conflict(self):
        result = parse_declarations("Co-Authored-By: Claude Opus 4.1 <noreply@anthropic.com>\n"
                                    "Model: claude-opus-4-1-20250805")
        self.assertFalse(result["conflict"])
        self.assertEqual(result["models"], ["Claude Opus 4.1", "claude-opus-4-1-20250805"])

    def test_two_models_conflict(self):
        self.assertTrue(parse_declarations("Model: gpt-5\nModel: claude-opus-4-1")["conflict"])


class Privacy(unittest.TestCase):
    def test_no_raw_trailer_names_or_addresses_in_result(self):
        text = ("Co-authored-by: Devin Smith <devin@example.com>\n"
                "Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>\n"
                "Signed-off-by: Jane Roe <jane@example.com>\n"
                "Model: alice2@example.com\nModel: Alice Example\nAI-Tool: Bob\n"
                "Human-Reviewed: yes by Carol")
        out = repr(parse_declarations(text))
        for token in ("Devin", "Smith", "Jane", "Roe", "example", "alice", "Alice", "Bob",
                      "Carol", "noreply", "@", "Co-", "Signed", "Model:"):
            self.assertNotIn(token, out)

    def test_result_values_are_only_allowlisted_types(self):
        result = parse_declarations("AI-Tool: Claude Code\nModel: o3-mini\nHuman-Edited: true")
        self.assertEqual(result, {"tools": ["Claude Code"], "models": ["o3-mini"],
                                  "human": True, "conflict": False})


if __name__ == "__main__":
    unittest.main()
