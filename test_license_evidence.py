import unittest

from repohunter_explorer.license_evidence import license_signal

MIT = """MIT License

Copyright (c) 2026 Jane Example

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction.

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED.
"""

APACHE = """
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION
"""

BSD3 = """Copyright (c) 2026, Jane Example
Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:
3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.
"""


def src(*lines):
    return "\n".join(lines) + "\n"


class SpdxHeaderTests(unittest.TestCase):
    def check(self, text, label, line, path="src/a.py"):
        self.assertEqual(license_signal(path, text),
                         {"path": path, "line": line, "label": label, "basis": "spdx-header"})

    def test_comment_styles(self):
        self.check(src("#!/usr/bin/env python3", "# SPDX-License-Identifier: MIT"), "MIT", 2)
        self.check(src("// SPDX-License-Identifier: Apache-2.0"), "Apache-2.0", 1, "a.ts")
        self.check(src("/* SPDX-License-Identifier: BSD-3-Clause */"), "BSD-3-Clause", 1, "a.c")
        self.check(src("/*", " * Copyright", " * SPDX-License-Identifier: GPL-2.0-only", " */"),
                   "GPL-2.0-only", 3, "a.c")
        self.check(src("-- SPDX-License-Identifier: ISC"), "ISC", 1, "a.sql")
        self.check(src("<!-- SPDX-License-Identifier: MPL-2.0 -->"), "MPL-2.0", 1, "a.html")

    def test_case_insensitive_id_is_canonicalized(self):
        self.check(src("# SPDX-License-Identifier: apache-2.0"), "Apache-2.0", 1)

    def test_line_40_boundary(self):
        self.check(src(*["x = 1"] * 39, "# SPDX-License-Identifier: MIT"), "MIT", 40)
        self.assertIsNone(license_signal("a.py", src(*["x = 1"] * 40, "# SPDX-License-Identifier: MIT")))

    def test_complex_or_unknown_is_unresolved(self):
        for value in ("MIT OR Apache-2.0", "GPL-2.0-only WITH Classpath-exception-2.0",
                      "(MIT)", "GPL-2.0+", "GPL-2.0", "LicenseRef-Acme-Secret", "Made-Up-1.0"):
            with self.subTest(value=value):
                self.check(src("# SPDX-License-Identifier: " + value), "Unresolved", 1)

    def test_conflicting_declarations_unresolved_at_first_line(self):
        self.check(src("# x", "# SPDX-License-Identifier: MIT", "# SPDX-License-Identifier: ISC"),
                   "Unresolved", 2)
        self.check(src("# SPDX-License-Identifier: MIT", "# SPDX-License-Identifier: LicenseRef-X"),
                   "Unresolved", 1)

    def test_repeated_same_declaration_is_kept(self):
        self.check(src("# SPDX-License-Identifier: MIT", "# SPDX-License-Identifier: mit"), "MIT", 1)

    def test_quoted_strings_are_not_declarations(self):
        for text in (src('x = "SPDX-License-Identifier: MIT"'),
                     src('#define TAG "SPDX-License-Identifier: MIT"'),
                     src('# "SPDX-License-Identifier: MIT"'),
                     src("x = 1  # SPDX-License-Identifier: MIT"),
                     src('FIXTURE = """', "# SPDX-License-Identifier: GPL-3.0-only", '"""'),
                     src("const t = `", "// SPDX-License-Identifier: MIT", "`;")):
            with self.subTest(text=text):
                self.assertIsNone(license_signal("a.py", text))

    def test_string_after_closed_string_still_scans(self):
        self.check(src('X = """a"""', "# SPDX-License-Identifier: MIT"), "MIT", 2)

    def test_false_positives(self):
        for text in ("", src("# This project uses the MIT license."),
                     src("* SPDX-License-Identifier: MIT"),
                     src("# SPDX-License-Identifier:"),
                     src("# see SPDX-License-Identifier: MIT")):
            with self.subTest(text=text):
                self.assertIsNone(license_signal("a.py", text))

    def test_nested_license_file_is_treated_as_source(self):
        self.assertIsNone(license_signal("docs/LICENSE", MIT))


class LicenseFileTests(unittest.TestCase):
    def check(self, text, label, line, path="LICENSE"):
        self.assertEqual(license_signal(path, text),
                         {"path": path, "line": line, "label": label, "basis": "license-text"})

    def test_strong_cues(self):
        self.check(MIT, "MIT", 5)
        self.check(APACHE, "Apache-2.0", 2, "LICENSE.md")
        self.check(BSD3, "BSD-3-Clause", 2)
        self.check(MIT, "MIT", 5, "./LICENSE")

    def test_rewrapped_text_still_matches(self):
        self.check(" ".join(MIT.split()), "MIT", 1)

    def test_weak_or_variant_text_is_unidentified(self):
        for text in ("", "Licensed under MIT.", "Apache License, Version 2.0",
                     MIT + "\nExcept as contained in this notice, the name shall not be used.",
                     MIT.replace("The above copyright notice", "The copyright notice"),
                     BSD3 + "All advertising materials mentioning features must display it.",
                     MIT + APACHE):
            with self.subTest(text=text[:40]):
                self.check(text, "Unidentified", 1)

    def test_spdx_tag_in_license_file_is_ignored(self):
        self.check("SPDX-License-Identifier: MIT\n", "Unidentified", 1)


class PrivacyTests(unittest.TestCase):
    def test_no_names_raw_text_or_custom_ids_echoed(self):
        cases = [("a.py", src("# Copyright Jane Example", "# SPDX-License-Identifier: LicenseRef-Acme-Secret")),
                 ("a.py", src("# SPDX-License-Identifier: MIT OR Jane-Example-1.0")),
                 ("LICENSE", "Jane Example proprietary terms. LicenseRef-Acme-Secret"),
                 ("LICENSE", MIT)]
        for path, text in cases:
            out = license_signal(path, text)
            self.assertEqual(set(out), {"path", "line", "label", "basis"})
            self.assertIsInstance(out["line"], int)
            blob = " ".join(str(v) for k, v in out.items() if k != "path")
            for secret in ("Jane", "Acme", "LicenseRef", "Permission"):
                self.assertNotIn(secret, blob)

    def test_non_string_input_returns_none(self):
        self.assertIsNone(license_signal("a.py", None))
        self.assertIsNone(license_signal(None, "# SPDX-License-Identifier: MIT"))


if __name__ == "__main__":
    unittest.main()
