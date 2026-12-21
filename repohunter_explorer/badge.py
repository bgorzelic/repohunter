"""Static, self-contained RepoHunter badge SVG.

Stdlib only, Python 3.9 compatible. The single public entry point is
``badge_svg(graph)``; it never raises on malformed input, never mutates its
argument, and never copies node ids, names, paths or other free text from the
graph into the output. Only computed integers, fixed wording and a validated
short commit prefix are emitted.
"""

import re
from typing import Any, List, Optional, Tuple
from html import escape

__all__ = ["badge_svg"]

# Analysis values that count a mapped file as parsed.
PARSED_ANALYSES = frozenset({"python-ast", "typescript-ast"})
PARSE_ERROR_SUFFIX = "parse-error"

_HEX40 = re.compile(r"[0-9a-fA-F]{40}")

_LABEL = "RepoHunter"
_LABEL_BG = "#2d333b"
_VALUE_BG = "#0969da"  # neutral blue; white text contrast ~5.2:1
_HEIGHT = 20
_PAD = 6
_FONT = "Verdana,Geneva,DejaVu Sans,sans-serif"

# Approximate Verdana 11px advance widths; textLength pins final rendering.
_WIDTHS = {
    " ": 3.9, ".": 4.0, "/": 4.9, "\u00b7": 4.0, "a": 6.7, "b": 6.9, "c": 5.8,
    "d": 6.9, "e": 6.6, "f": 3.9, "g": 6.9, "h": 7.0, "i": 3.0, "j": 3.8,
    "k": 6.5, "l": 3.0, "m": 10.7, "n": 7.0, "o": 6.7, "p": 6.9, "q": 6.9,
    "r": 4.7, "s": 5.7, "t": 4.3, "u": 7.0, "v": 6.5, "w": 9.0, "x": 6.5,
    "y": 6.5, "z": 5.8, "H": 8.4, "M": 8.6, "B": 7.6, "R": 7.7,
}
_DIGIT_WIDTH = 7.0
_DEFAULT_WIDTH = 7.5


def _compact(n: int) -> str:
    """Format a non-negative count compactly, truncating (never rounding up)."""
    for base, suffix in ((10**9, "B"), (10**6, "M"), (10**3, "k")):
        if n >= base:
            whole = n // base
            if whole < 10:
                tenth = (n % base) * 10 // base
                return f"{whole}.{tenth}{suffix}" if tenth else f"{whole}{suffix}"
            return f"{whole}{suffix}"
    return str(n)


def _text_width(text: str) -> int:
    total = 0.0
    for ch in text:
        if ch.isdigit():
            total += _DIGIT_WIDTH
        else:
            total += _WIDTHS.get(ch, _DEFAULT_WIDTH)
    return int(total + 0.5)


def _summarize(graph: Any) -> Tuple[int, int, int, Optional[str], bool]:
    """Return (mapped, parsed, errors, short_commit, modified) from a graph."""
    mapped = parsed = errors = 0
    commit: Optional[str] = None
    modified = False
    if not isinstance(graph, dict):
        return mapped, parsed, errors, commit, modified

    nodes = graph.get("nodes")
    if isinstance(nodes, (list, tuple)):
        seen = set()
        for node in nodes:
            if not isinstance(node, dict):
                continue
            node_id = node.get("id")
            if not isinstance(node_id, str) or not node_id.strip() or node_id in seen:
                continue
            seen.add(node_id)
            mapped += 1
            analysis = node.get("analysis")
            if not isinstance(analysis, str):
                continue
            if analysis in PARSED_ANALYSES:
                parsed += 1
            elif analysis.strip().lower().endswith(PARSE_ERROR_SUFFIX):
                errors += 1

    snapshot = graph.get("snapshot")
    if isinstance(snapshot, dict):
        head = snapshot.get("head")
        if isinstance(head, str) and _HEX40.fullmatch(head):
            commit = head[:7].lower()
        state = snapshot.get("state")
        modified = isinstance(state, str) and state.strip().lower() == "modified"

    return mapped, parsed, errors, commit, modified


def badge_svg(graph: dict) -> str:
    """Render a two-tone RepoHunter badge for a canonical graph.

    Args:
        graph: Mapping with ``nodes`` (list of dicts with ``id`` and
            ``analysis``) and ``snapshot`` (dict with ``head`` and ``state``).
            Anything malformed is treated as absent.

    Returns:
        A self-contained SVG document string (no scripts, links or external
        references).
    """
    mapped, parsed, errors, commit, modified = _summarize(graph)

    visible: List[str] = [f"{_compact(parsed)} parsed / {_compact(mapped)} mapped"]
    spoken: List[str] = [f"{parsed} of {mapped} mapped files parsed"]
    if errors:
        noun = "parse error" if errors == 1 else "parse errors"
        visible.append(f"{_compact(errors)} {noun}")
        spoken.append(f"{errors} {'file' if errors == 1 else 'files'} with parse errors")
    if commit and modified:
        visible.append(f"{commit} modified")
        spoken.append(f"commit {commit} with local modifications")
    elif commit:
        visible.append(commit)
        spoken.append(f"commit {commit}")
    elif modified:
        visible.append("modified")
        spoken.append("working tree modified")

    value = " \u00b7 ".join(visible)
    title = f"{_LABEL}: " + ", ".join(spoken)
    desc = "Parsed counts files analysed with python-ast or typescript-ast."

    label_tw = _text_width(_LABEL)
    value_tw = _text_width(value)
    lw = label_tw + 2 * _PAD
    vw = value_tw + 2 * _PAD
    w = lw + vw
    h = _HEIGHT
    lx = lw / 2
    vx = lw + vw / 2

    left = f"M3 0H{lw}V{h}H3A3 3 0 0 1 0 {h - 3}V3A3 3 0 0 1 3 0Z"
    right = f"M{lw} 0H{w - 3}A3 3 0 0 1 {w} 3V{h - 3}A3 3 0 0 1 {w - 3} {h}H{lw}Z"

    def text(x: float, y: int, length: int, body: str, shadow: bool) -> str:
        fill = ' fill="#010101" fill-opacity=".3"' if shadow else ""
        return (
            f'<text x="{x:g}" y="{y}"{fill} textLength="{length}" '
            f'lengthAdjust="spacing">{escape(body)}</text>'
        )

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="rh-badge-title rh-badge-desc">',
        f'<title id="rh-badge-title">{escape(title)}</title>',
        f'<desc id="rh-badge-desc">{escape(desc)}</desc>',
        f'<path d="{left}" fill="{_LABEL_BG}"/>',
        f'<path d="{right}" fill="{_VALUE_BG}"/>',
        f'<g fill="#fff" text-anchor="middle" font-family="{_FONT}" '
        f'font-size="11" aria-hidden="true">',
        text(lx, 15, label_tw, _LABEL, True),
        text(lx, 14, label_tw, _LABEL, False),
        text(vx, 15, value_tw, value, True),
        text(vx, 14, value_tw, value, False),
        "</g>",
        "</svg>",
    ]
    return "".join(parts)


def badge_mode(argv):
    """Write one static SVG without uploading the map or replacing another file."""
    import argparse
    from pathlib import Path
    import subprocess
    from . import build_map

    parser = argparse.ArgumentParser(prog="repohunter badge", description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="Local Git checkout")
    parser.add_argument("-o", "--output", type=Path, required=True, help="New .svg path")
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".svg":
        parser.error("Choose a new .svg file.")
    try:
        svg = badge_svg(build_map(args.repo))
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(svg + "\n")
    except FileExistsError:
        parser.error("Output already exists. Choose a new file.")
    except (OSError, subprocess.SubprocessError, ValueError):
        parser.error("Cannot generate badge. Check the Git checkout and output directory.")
    return 0
