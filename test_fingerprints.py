"""test_fingerprints.py: Unit tests for RepoHunter 0.6.0 fingerprints module."""

import hashlib
import re
import unittest

from repohunter_explorer.fingerprints import MAX_CHARS, MAX_HASHES, MAX_LINES, fingerprints

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

BASE_CODE = """
def calculate_invoice(items, tax_rate):
    subtotal = 0.0
    for item in items:
        if item.active and item.price > 0:
            subtotal += item.price * item.quantity
    discount = subtotal * 0.1 if subtotal > 100 else 0.0
    taxable_amount = subtotal - discount
    tax_due = taxable_amount * tax_rate
    return round(taxable_amount + tax_due, 2)
"""

UNRELATED_CODE = """
class GraphWalker:
    def __init__(self, adjacency):
        self.adjacency = adjacency
        self.visited = set()
    def traverse(self, start_node):
        queue = [start_node]
        while queue:
            current = queue.pop(0)
            self.visited.add(current)
            queue.extend(self.adjacency.get(current, []))
"""


class TestFingerprints(unittest.TestCase):
    def _assert_valid_hashes(self, result: list[str]) -> None:
        self.assertIsInstance(result, list)
        self.assertLessEqual(len(result), MAX_HASHES)
        self.assertEqual(result, sorted(set(result)))
        for digest in result:
            self.assertRegex(digest, _SHA256_HEX_RE)

    def test_exact_shingle_hash(self) -> None:
        lines = [
            "subtotal = 0.0",
            "for item in items:",
            "if item.active and item.price > 0:",
            "subtotal += item.price * item.quantity",
            "return round(subtotal, 2)",
        ]
        expected = [hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()]
        self.assertEqual(fingerprints("\n".join(lines)), expected)

    def test_whitespace_and_comment_normalization(self) -> None:
        reformatted = """
        # leading comment
        def   calculate_invoice(items,   tax_rate):

            subtotal\t=\t0.0
            // inline standalone comment
            for   item   in   items:
                /* block comment
                 * middle line
                 */
                if   item.active   and   item.price > 0:
                    subtotal += item.price * item.quantity

            discount   =   subtotal * 0.1 if subtotal > 100 else 0.0
            taxable_amount = subtotal - discount
            tax_due = taxable_amount * tax_rate
            return round(taxable_amount + tax_due, 2)
        """
        base_fp = fingerprints(BASE_CODE)
        self._assert_valid_hashes(base_fp)
        self.assertEqual(fingerprints(reformatted), base_fp)

    def test_insertions_preserve_partial_matches(self) -> None:
        inserted = BASE_CODE.replace(
            "    for item in items:\n",
            "    # inserted comment\n\n    audit_log.append(len(items))\n    for item in items:\n",
        )
        base_fp = set(fingerprints(BASE_CODE))
        ins_fp = set(fingerprints(inserted))
        self.assertTrue(base_fp)
        self.assertGreaterEqual(len(base_fp & ins_fp), 3)

    def test_changed_function_name_preserves_body_matches(self) -> None:
        renamed = BASE_CODE.replace("calculate_invoice", "compute_total_bill")
        base_fp = set(fingerprints(BASE_CODE))
        renamed_fp = set(fingerprints(renamed))
        self.assertEqual(len(base_fp), 5)
        self.assertEqual(len(base_fp & renamed_fp), 4)

    def test_unrelated_code_has_no_overlap(self) -> None:
        fp_a = fingerprints(BASE_CODE)
        fp_b = fingerprints(UNRELATED_CODE)
        self._assert_valid_hashes(fp_a)
        self._assert_valid_hashes(fp_b)
        self.assertTrue(fp_a and fp_b)
        self.assertTrue(set(fp_a).isdisjoint(fp_b))

    def test_boilerplate_and_short_inputs_return_empty(self) -> None:
        samples = [
            "",
            "   \n\t\r\n",
            (
                "# python comment\n"
                "// js comment\n"
                "-- sql comment\n"
                "/* c block start\n"
                " * c block middle\n"
                " */\n"
                "<!-- html comment -->\n"
                '"""single line docstring"""\n'
                "'''another docstring'''\n"
            ),
            "{\n}\n};\n});\npass\nbreak\ncontinue\nelse:\ntry:\nfinally:\nexcept:\nreturn\nend\nx = 1\ni = 0\n...\n---\n",
            "\n".join([
                "alpha_val = 10",
                "# comment",
                "beta_val = 20",
                "pass",
                "gamma_val = 30",
                "delta_val = 40",
            ]),
        ]
        for sample in samples:
            self.assertEqual(fingerprints(sample), [])

    def test_deduplication_and_determinism(self) -> None:
        repeated = BASE_CODE + "\n" + BASE_CODE + "\n" + BASE_CODE
        first = fingerprints(repeated)
        second = fingerprints(repeated)
        self._assert_valid_hashes(first)
        self.assertEqual(first, second)
        self.assertEqual(len(first), len(set(first)))

    def test_bottom_k_cap_and_ordering(self) -> None:
        lines = [f"metric_{i:04d} = compute_value({i}, scale={i + 1})" for i in range(300)]
        expected_all = {
            hashlib.sha256("\n".join(lines[i:i + 5]).encode("utf-8")).hexdigest()
            for i in range(len(lines) - 4)
        }
        expected = sorted(expected_all)[:MAX_HASHES]
        result = fingerprints("\n".join(lines))
        self._assert_valid_hashes(result)
        self.assertEqual(len(result), MAX_HASHES)
        self.assertEqual(result, expected)

    def test_long_input_caps(self) -> None:
        short_lines = [f"v_{i:05d}=1" for i in range(MAX_LINES + 500)]
        capped_lines_fp = fingerprints("\n".join(short_lines))
        self._assert_valid_hashes(capped_lines_fp)
        self.assertEqual(capped_lines_fp, fingerprints("\n".join(short_lines[:MAX_LINES])))

        long_text = "\n".join(
            f"entry_{i:06d} = transform_payload({i}, factor={i % 7})"
            for i in range(MAX_LINES + 500)
        )
        self.assertGreater(len(long_text), MAX_CHARS)
        long_fp = fingerprints(long_text)
        self._assert_valid_hashes(long_fp)
        self.assertEqual(len(long_fp), MAX_HASHES)
        chunk = long_text[:MAX_CHARS]
        kept = chunk if chunk.endswith(("\n", "\r")) else chunk.rsplit("\n", 1)[0]
        self.assertEqual(long_fp, fingerprints(kept))

        self.assertEqual(fingerprints("x" * (MAX_CHARS + 1000)), [])

    def test_invalid_input_type(self) -> None:
        with self.assertRaises(TypeError):
            fingerprints(None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
