"""A small line diff for the human approval gate.

The gate already shows a hash and an excerpt. Neither answers the question a reviewer
actually has when a draft comes back for a second decision: *what changed since the draft
I just read?* The full previous draft is not kept in the preview, and diffing on the
client would mean shipping both documents to a page that only needs the delta.

This module is deliberately presentation-sized: one line of context, a cap on rendered
lines and line length, and counts for everything the cap omitted. The approval record
keeps the preview JSON, so every value here must be serializable.
"""

from __future__ import annotations

import difflib
from typing import Literal, TypedDict

#: More than this is not a review aid; it is a second copy of the draft.
MAX_DIFF_LINES = 40
#: Long paragraphs are one line in Markdown. Clipping keeps a table cell readable.
MAX_DIFF_LINE_CHARS = 240


class DiffLine(TypedDict):
    kind: Literal["added", "removed", "context"]
    text: str


class DraftDiff(TypedDict):
    from_round: int
    to_round: int
    added: int
    removed: int
    truncated: bool
    lines: list[DiffLine]


def _lines(value: str) -> list[str]:
    return value.replace("\r\n", "\n").replace("\r", "\n").splitlines()


def _clip(value: str) -> str:
    if len(value) <= MAX_DIFF_LINE_CHARS:
        return value
    return value[: MAX_DIFF_LINE_CHARS - 1].rstrip() + "\u2026"


def build_draft_diff(
    previous: str,
    current: str,
    *,
    from_round: int,
    to_round: int,
) -> DraftDiff | None:
    """Return what changed, or ``None`` when there is nothing useful to show.

    A first draft has no predecessor, so an empty `previous` is not treated as a
    document that lost all its lines. Identical documents return ``None`` as well: the
    gate should not render an empty diff block just because a revision happened to
    produce the same text.
    """
    before = _lines(previous)
    after = _lines(current)
    if not previous.strip() or before == after:
        return None

    added = 0
    removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1

    lines: list[DiffLine] = []
    truncated = False
    # One line of context is enough to locate a change without turning the preview into
    # the whole document. Headers are dropped; the round pair already identifies it.
    unified = list(
        difflib.unified_diff(
            before, after, fromfile="previous", tofile="current", n=1, lineterm=""
        )
    )
    for line in unified[2:]:
        if line.startswith("@@"):
            continue
        prefix, text = line[:1], line[1:]
        if prefix == "+":
            kind: Literal["added", "removed", "context"] = "added"
        elif prefix == "-":
            kind = "removed"
        elif prefix == " ":
            kind = "context"
        else:
            continue
        if len(lines) >= MAX_DIFF_LINES:
            truncated = True
            break
        lines.append({"kind": kind, "text": _clip(text)})

    return {
        "from_round": from_round,
        "to_round": to_round,
        "added": added,
        "removed": removed,
        "truncated": truncated,
        "lines": lines,
    }
