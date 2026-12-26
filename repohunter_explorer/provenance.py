"""Parse explicit AI-provenance declarations from structured Git commit trailers.

Pure stdlib string handling: no Git, file, network or logging access. Only allowlisted ``Key: value``
trailers in the final paragraph are read. Results hold canonical tool names and allowlisted model
labels rebuilt from a fixed grammar, never raw trailer text, names or addresses. Declarations are
self-reported and unverified, and the absence of one is not evidence of human authorship.
"""

from __future__ import annotations

import re

__all__ = ["parse_declarations"]

TRAILER = re.compile(r"([A-Za-z][A-Za-z0-9-]*):[ \t]*(\S.*)")
COAUTHOR_KEYS = frozenset({"co-authored-by"})
TOOL_KEYS = frozenset({"ai-tool", "ai-assistant", "x-ai-tool", "assisted-by", "generated-by",
                       "generated-with"})
MODEL_KEYS = frozenset({"model", "ai-model", "x-ai-model"})
HUMAN_KEYS = frozenset({"human-involvement", "human-reviewed", "human-edited", "human-authored"})
AI_USE_KEYS = frozenset({"ai-assisted", "ai-used", "ai-generated"})
AFFIRMATIVE = frozenset({"yes", "true", "reviewed", "edited", "authored", "modified", "partial",
                         "full"})
NEGATIVE = frozenset({"no", "none", "false"})

# Whole-value matches only, so "Gemini Lopez" or "openapi-generator" never name a tool.
TOOLS = {
    "aider": "Aider", "chatgpt": "ChatGPT", "claude": "Claude", "claude code": "Claude Code",
    "codex": "Codex", "copilot": "Copilot", "github copilot": "Copilot", "cursor": "Cursor",
    "devin": "Devin", "gemini": "Gemini", "jules": "Jules", "windsurf": "Windsurf",
}

_FLAGS = re.IGNORECASE | re.ASCII
_VERSION = r"[0-9]{1,3}(?:\.[0-9]{1,3}){0,2}"
# Display name and bot address must both match exactly; extra words or another address never count.
CLAUDE_COAUTHOR = re.compile(
    rf"Claude(?: (?:Code|(Opus|Sonnet|Haiku|Fable)))?(?: ({_VERSION}))?[ \t]+<noreply@anthropic\.com>",
    _FLAGS)
COPILOT_COAUTHOR = re.compile(
    r"Copilot[ \t]+<(?:[0-9]+\+)?Copilot@users\.noreply\.github\.com>", _FLAGS)
CLAUDE_LABEL = re.compile(rf"Claude (Opus|Sonnet|Haiku|Fable) ({_VERSION})", _FLAGS)
MODEL_IDS = re.compile(
    r"claude-(?:opus|sonnet|haiku|fable)-[0-9]{1,2}(?:-[0-9]{1,2})?(?:-[0-9]{8})?"
    r"|claude-[0-9](?:-[0-9])?-(?:opus|sonnet|haiku|fable)(?:-[0-9]{8})?"
    r"|gpt-[0-9](?:\.[0-9]{1,2})?o?(?:-(?:mini|nano|turbo|pro|codex))?"
    r"|o[0-9](?:-(?:mini|pro))?"
    r"|gemini-[0-9](?:\.[0-9])?-(?:pro|flash|flash-lite|ultra)",
    _FLAGS)
DATE_SUFFIX = re.compile(r"-[0-9]{8}$")


def _norm(value: str) -> str:
    return " ".join(value.lower().split())


def _model(value: str) -> tuple[str, str] | None:
    """Return ``(label, comparison key)`` for an allowlisted model, else None."""
    value = value.strip()
    label = CLAUDE_LABEL.fullmatch(value)
    if label:
        family, version = label.group(1).lower(), label.group(2)
        return (f"Claude {family.capitalize()} {version}",
                f"claude-{family}-{version.replace('.', '-')}")
    if MODEL_IDS.fullmatch(value):
        model = value.lower()
        return model, DATE_SUFFIX.sub("", model)
    return None


def _trailer_block(text: str) -> list[str]:
    """Return the stripped lines of the final non-empty paragraph, where Git keeps trailers."""
    block: list[str] = []
    for line in reversed(text.splitlines()):
        if line.strip():
            block.append(line.strip())
        elif block:
            break
    return block[::-1]


def parse_declarations(trailers: str) -> dict:
    """Read explicit tool, model and human-involvement declarations from commit trailers.

    Args:
        trailers: A commit message or its trailer block. Only the final paragraph is read.

    Returns:
        ``tools``: sorted canonical tool names. ``models``: sorted allowlisted model labels.
        ``human``: True only for an explicit affirmative ``Human-*`` trailer.
        ``conflict``: True when a no-AI declaration accompanies AI evidence, or when more than one
        distinct model is declared.
    """
    if not isinstance(trailers, str):
        raise TypeError("trailers must be a str")
    tools: set[str] = set()
    models: dict[str, str] = {}
    human = no_ai = ai_yes = False
    for line in _trailer_block(trailers):
        match = TRAILER.fullmatch(line)
        if not match:
            continue
        key, value = match.group(1).lower(), match.group(2).strip()
        first = value.split()[0].lower().strip(".,;")
        found = None
        if key in COAUTHOR_KEYS:  # Signed-off-by is a legal statement and is never read
            claude = CLAUDE_COAUTHOR.fullmatch(value)
            if claude:
                tools.add("Claude")
                if claude.group(1) and claude.group(2):
                    found = _model(f"Claude {claude.group(1)} {claude.group(2)}")
            elif COPILOT_COAUTHOR.fullmatch(value):
                tools.add("Copilot")
        elif key in TOOL_KEYS:
            tool, _, model = value.partition(":")  # also accepts "Agent:model-id"
            if _norm(tool) in TOOLS:
                tools.add(TOOLS[_norm(tool)])
            found = _model(model) if model else None
        elif key in MODEL_KEYS:
            found = _model(value)
        elif key in HUMAN_KEYS:
            human = human or first in AFFIRMATIVE
        elif key in AI_USE_KEYS:
            if first in NEGATIVE:
                no_ai = True
            elif first in AFFIRMATIVE:
                ai_yes = True
            elif _norm(value) in TOOLS:
                tools.add(TOOLS[_norm(value)])
        if found:
            models[found[0]] = found[1]
    if ai_yes and not tools and not models:
        tools.add("AI (tool unspecified)")
    conflict = (no_ai and bool(tools or models or ai_yes)) or len(set(models.values())) > 1
    return {"tools": sorted(tools), "models": sorted(models), "human": human,
            "conflict": conflict}
