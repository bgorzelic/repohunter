"""Conservative license *evidence* signals for one file (no legal conclusions).

license_signal(path, text) -> {"path", "line", "label", "basis"} or None.
Labels are an allowlisted canonical SPDX ID, "Unresolved" (complex, conflicting or
unrecognized declaration) or "Unidentified" (root license file without clear cues).
Declared values, names and raw text are never echoed.
"""
import re
from typing import Dict, List, Optional, Tuple, Union

ALLOWED = (
    "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "0BSD", "MPL-2.0",
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later",
    "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later",
    "AGPL-3.0-only", "AGPL-3.0-or-later", "Unlicense", "CC0-1.0", "Zlib", "BSL-1.0",
    "EPL-2.0",
)
_CANON = {i.casefold(): i for i in ALLOWED}
UNRESOLVED, UNIDENTIFIED = "Unresolved", "Unidentified"
BASIS_SPDX, BASIS_TEXT = "spdx-header", "license-text"
ROOT_LICENSE_FILES = ("LICENSE", "LICENSE.md")
HEADER_LINES = 40

_LEADER = re.compile(r"(?:#+|//+|/\*+|--|;+|%+|<!--)[ \t]*")
_TAG = re.compile(r"SPDX-License-Identifier:[ \t]*(.*)$")
_TOKEN = re.compile(r"[A-Za-z0-9.\-]+")
_STRING_DELIMS = ('"""', "'''", "`")

# (id, required phrases, rejecting phrases, anchor phrase for the line number)
_CUES = (
    ("MIT", ("permission is hereby granted, free of charge, to any person obtaining a copy",
             "the above copyright notice and this permission notice shall be included in all copies or substantial portions of the software",
             'the software is provided "as is", without warranty of any kind'),
     ("except as contained in this notice",), "permission is hereby granted"),
    ("Apache-2.0", ("apache license", "version 2.0, january 2004", "www.apache.org/licenses/",
                    "terms and conditions for use, reproduction, and distribution"),
     (), "apache license"),
    ("BSD-3-Clause", ("redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met",
                      "neither the name of",
                      "endorse or promote products derived from this software without specific prior written permission"),
     ("all advertising materials mentioning",), "redistribution and use"),
)

Signal = Dict[str, Union[str, int]]


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


def _result(path: str, line: int, label: str, basis: str) -> Signal:
    return {"path": path, "line": line, "label": label, "basis": basis}


def _resolve(value: str) -> str:
    value = re.sub(r"\s*(?:\*/|-->)\s*$", "", value).strip()
    if not _TOKEN.fullmatch(value):
        return UNRESOLVED  # expressions (AND/OR/WITH), parentheses, "+", junk
    return _CANON.get(value.casefold(), UNRESOLVED)


def _spdx_header(path: str, text: str) -> Optional[Signal]:
    found: List[Tuple[int, str]] = []
    in_string: Optional[str] = None
    in_block = False
    for no, raw in enumerate(text.splitlines()[:HEADER_LINES], 1):
        s = raw.strip()
        if in_string:
            if raw.count(in_string) % 2:
                in_string = None
            continue
        body = None
        lead = _LEADER.match(s)
        if lead:
            body = s[lead.end():]
        elif in_block:
            body = re.sub(r"^\*+[ \t]*", "", s)
        if in_block and "*/" in s:
            in_block = False
        if s.startswith("/*") and "*/" not in s:
            in_block = True
        if body is None:
            in_string = next((d for d in _STRING_DELIMS if raw.count(d) % 2), None)
            continue
        tag = _TAG.match(body)
        if tag and tag.group(1).strip():
            found.append((no, _resolve(tag.group(1))))
    if not found:
        return None
    labels = {label for _, label in found}
    return _result(path, found[0][0], labels.pop() if len(labels) == 1 else UNRESOLVED, BASIS_SPDX)


def _license_text(path: str, text: str) -> Signal:
    norm = _norm(text)
    hits = [c for c in _CUES if all(p in norm for p in c[1]) and not any(p in norm for p in c[2])]
    if len(hits) != 1:
        return _result(path, 1, UNIDENTIFIED, BASIS_TEXT)
    ident, _, _, anchor = hits[0]
    line = next((n for n, l in enumerate(text.splitlines(), 1) if anchor in _norm(l)), 1)
    return _result(path, line, ident, BASIS_TEXT)


def license_signal(path: str, text: str) -> Optional[Signal]:
    if not isinstance(path, str) or not isinstance(text, str):
        return None
    text = text.lstrip("\ufeff")
    rel = path[2:] if path.startswith("./") else path
    if rel in ROOT_LICENSE_FILES:
        return _license_text(path, text)
    return _spdx_header(path, text)
