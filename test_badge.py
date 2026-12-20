import copy
import unittest
import xml.etree.ElementTree as ET

from repohunter_explorer.badge import badge_svg

NS = "{http://www.w3.org/2000/svg}"
XMLNS = 'xmlns="http://www.w3.org/2000/svg"'
HEAD = "A1B2C3D4E5f60718293a4b5c6d7e8f9012345678"


def node(i, analysis="python-ast"):
    return {"id": f"src/pkg/module_{i}.py", "analysis": analysis}


def graph(nodes, head=None, state=None):
    g = {"nodes": nodes}
    if head is not None or state is not None:
        g["snapshot"] = {"head": head, "state": state}
    return g


def visible_value(svg):
    texts = [t.text for t in ET.fromstring(svg).iter(NS + "text")]
    return texts[-1]


def title(svg):
    return ET.fromstring(svg).find(NS + "title").text


class BadgeTests(unittest.TestCase):
    def assert_safe_svg(self, svg):
        self.assertIsInstance(svg, str)
        root = ET.fromstring(svg)
        self.assertEqual(root.tag, NS + "svg")
        self.assertEqual(svg.count(XMLNS), 1)
        body = svg.replace(XMLNS, "").lower()
        for banned in ("http", "href", "url(", "<script", "<!doctype", "<!entity",
                       "<?xml", "<style", "<foreignobject", "onload", "javascript:"):
            self.assertNotIn(banned, body)
        for claim in ("pass", "coverage", "quality", "%"):
            self.assertNotIn(claim, body)

    def test_counts_parsed_vs_mapped(self):
        nodes = [node(1), node(2, "typescript-ast"), node(3, None), node(4, "regex")]
        svg = badge_svg(graph(nodes))
        self.assert_safe_svg(svg)
        self.assertEqual(visible_value(svg), "2 parsed / 4 mapped")
        self.assertIn("2 of 4 mapped files parsed", title(svg))

    def test_parse_errors_shown_only_when_nonzero(self):
        svg = badge_svg(graph([node(1), node(2, "parse-error"), node(3, "parse-error")]))
        self.assertIn("2 parse errors", visible_value(svg))
        one = badge_svg(graph([node(1), node(2, "parse-error")]))
        self.assertIn("1 parse error", visible_value(one))
        self.assertNotIn("parse errors", visible_value(one))
        none = badge_svg(graph([node(1)]))
        self.assertNotIn("error", none)

    def test_valid_head_shows_short_lowercase_prefix(self):
        svg = badge_svg(graph([node(1)], head=HEAD, state="clean"))
        self.assert_safe_svg(svg)
        self.assertIn("a1b2c3d", visible_value(svg))
        self.assertNotIn(HEAD.lower(), svg.lower())
        self.assertNotIn("modified", svg)

    def test_invalid_head_is_omitted(self):
        for bad in (HEAD[:39], HEAD + "0", HEAD + "\n", "g" * 40, "<script>" * 5, 12345,
                    ["a" * 40], None):
            svg = badge_svg(graph([node(1)], head=bad, state="clean"))
            self.assert_safe_svg(svg)
            self.assertEqual(visible_value(svg), "1 parsed / 1 mapped")
            self.assertNotIn("a1b2c3", svg.lower())

    def test_modified_state(self):
        both = badge_svg(graph([node(1)], head=HEAD, state="modified"))
        self.assertIn("a1b2c3d modified", visible_value(both))
        only = badge_svg(graph([node(1)], head="nothex", state="modified"))
        self.assertIn("modified", visible_value(only))
        for state in ("clean", "unmodified", "", 1, None):
            self.assertNotIn("modified", badge_svg(graph([node(1)], head=HEAD, state=state)))

    def test_no_names_paths_or_free_text_leak(self):
        sentinel = "SENTINEL_secret_token_/home/someone"
        g = {
            "repo": sentinel,
            "name": sentinel,
            "nodes": [
                {"id": sentinel, "analysis": "python-ast", "path": sentinel, "name": sentinel},
                {"id": "x", "analysis": sentinel + "<b>&"},
            ],
            "snapshot": {"head": HEAD, "state": "modified", "branch": sentinel},
        }
        svg = badge_svg(g)
        self.assert_safe_svg(svg)
        for fragment in ("SENTINEL", "secret", "token", "home", "someone", "src/", ".py"):
            self.assertNotIn(fragment, svg)

    def test_malformed_input_is_safe(self):
        unhashable = {"id": "a", "analysis": ["python-ast"]}
        cases = [
            None, [], "graph", 42, {}, {"nodes": "abc"}, {"nodes": None},
            {"nodes": [1, None, "x", {"id": 5}, {"id": ""}, {"id": "  "}, {}]},
            {"nodes": [unhashable, {"id": ["list"], "analysis": "python-ast"}]},
            {"nodes": [], "snapshot": "abc"}, {"snapshot": {"head": {}, "state": []}},
        ]
        for case in cases:
            svg = badge_svg(case)
            self.assert_safe_svg(svg)
            self.assertIn("0 parsed", visible_value(svg))

    def test_duplicate_ids_counted_once(self):
        svg = badge_svg(graph([node(1), node(1), node(2, None)]))
        self.assertEqual(visible_value(svg), "1 parsed / 2 mapped")

    def test_compact_counts(self):
        cases = [(999, "999"), (1000, "1k"), (1500, "1.5k"), (9999, "9.9k"), (12345, "12k")]
        for count, text in cases:
            svg = badge_svg(graph([node(i) for i in range(count)]))
            self.assertEqual(visible_value(svg), f"{text} parsed / {text} mapped")
            self.assertIn(f"{count} of {count} mapped files parsed", title(svg))

    def test_accessible_structure(self):
        svg = badge_svg(graph([node(1)], head=HEAD, state="modified"))
        root = ET.fromstring(svg)
        self.assertEqual(root.get("role"), "img")
        self.assertEqual(root.get("aria-labelledby"), "rh-badge-title rh-badge-desc")
        self.assertEqual(root.find(NS + "title").get("id"), "rh-badge-title")
        self.assertEqual(root.find(NS + "desc").get("id"), "rh-badge-desc")
        self.assertTrue(title(svg).startswith("RepoHunter: "))
        self.assertEqual(len(root.findall(NS + "path")), 2)

    def test_deterministic_and_does_not_mutate(self):
        g = graph([node(1), node(2, "parse-error")], head=HEAD, state="modified")
        before = copy.deepcopy(g)
        self.assertEqual(badge_svg(g), badge_svg(g))
        self.assertEqual(g, before)


if __name__ == "__main__":
    unittest.main()
