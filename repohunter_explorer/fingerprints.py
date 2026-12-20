"""fingerprints.py: Deterministic bottom-k SHA-256 shingles for RepoHunter 0.6.0."""

from collections import deque
import hashlib
import heapq
import re

SHINGLE_SIZE = 5
MAX_HASHES = 256
MAX_CHARS = 262_144
MAX_LINES = 10_000
MAX_SHINGLES = 10_000
_MIN_LINE_LEN = 4
_MIN_ALNUM_CHARS = 3

_WS_RE = re.compile(r"\s+")
_COMMENT_PREFIXES = ("//", "#", "--", "*/", "-->", "* ")
_TRIVIAL_TOKENS = frozenset({
    "pass", "break", "continue", "else", "try", "finally", "except", "catch",
    "do", "then", "fi", "done", "end", "begin", "return", "true", "false", "none", "null",
})


def _strip_block_comments(line: str, in_block: str) -> tuple[str, str]:
    while True:
        if in_block:
            end_tok = "*/" if in_block == "c" else "-->"
            idx = line.find(end_tok)
            if idx == -1:
                return "", in_block
            line, in_block = line[idx + len(end_tok):].strip(), ""
            if not line:
                return "", ""
            continue
        if line.startswith("/*"):
            in_block, line = "c", line[2:]
        elif line.startswith("<!--"):
            in_block, line = "html", line[4:]
        else:
            return line, ""


def _normalize_line(raw: str, in_block: str) -> tuple[str, str]:
    line = raw.strip()
    if not line:
        return "", in_block
    line, in_block = _strip_block_comments(line, in_block)
    if not line or line.startswith(_COMMENT_PREFIXES):
        return "", in_block
    for q in ('"""', "'''"):
        if len(line) >= 6 and line.startswith(q) and line.endswith(q) and line.count(q) == 2:
            return "", in_block
    norm = _WS_RE.sub(" ", line)
    if len(norm) < _MIN_LINE_LEN or norm.rstrip(":;").lower() in _TRIVIAL_TOKENS:
        return "", in_block
    if sum(ch.isalnum() for ch in norm) < _MIN_ALNUM_CHARS:
        return "", in_block
    return norm, in_block


def fingerprints(text: str) -> list[str]:
    """Return sorted unique bottom-k SHA-256 hex hashes of 5-line shingles."""
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if not text:
        return []
    chunk = text[:MAX_CHARS]
    lines = chunk.splitlines()
    if len(text) > MAX_CHARS and lines and not chunk.endswith(("\n", "\r")):
        lines.pop()

    window: deque[str] = deque(maxlen=SHINGLE_SIZE)
    heap: list[tuple[int, str]] = []
    seen: set[str] = set()
    in_block, shingles = "", 0

    for raw in lines[:MAX_LINES]:
        norm, in_block = _normalize_line(raw, in_block)
        if not norm:
            continue
        window.append(norm)
        if len(window) < SHINGLE_SIZE:
            continue
        shingles += 1
        digest = hashlib.sha256("\n".join(window).encode("utf-8", "replace")).hexdigest()
        if digest not in seen:
            key = -int(digest, 16)
            if len(heap) < MAX_HASHES:
                heapq.heappush(heap, (key, digest))
                seen.add(digest)
            elif key > heap[0][0]:
                _, evicted = heapq.heapreplace(heap, (key, digest))
                seen.remove(evicted)
                seen.add(digest)
        if shingles >= MAX_SHINGLES:
            break
    return sorted(seen)
