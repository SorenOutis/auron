"""The delta recorded by a writer revision."""

from __future__ import annotations

from app.workflows.draft_diff import MAX_DIFF_LINE_CHARS, MAX_DIFF_LINES, build_draft_diff


def test_a_first_draft_has_no_diff():
    assert build_draft_diff("", "# Draft\n", from_round=0, to_round=1) is None


def test_an_identical_revision_has_no_diff():
    draft = "# Draft\n\nSame text.\n"
    assert build_draft_diff(draft, draft, from_round=0, to_round=1) is None


def test_a_revision_reports_added_removed_and_context_lines():
    previous = "# Nitrate\n\nAverage was 4.1 mg/L [S1].\n"
    current = "# Nitrate\n\nAverage was 4.1 mg/L [S1], below the limit.\n"

    diff = build_draft_diff(previous, current, from_round=0, to_round=1)

    assert diff is not None
    assert diff["from_round"] == 0
    assert diff["to_round"] == 1
    assert diff["added"] == 1
    assert diff["removed"] == 1
    assert diff["truncated"] is False
    assert [line["kind"] for line in diff["lines"]] == ["context", "removed", "added"]
    assert "below the limit" in diff["lines"][-1]["text"]


def test_a_long_diff_is_capped_but_still_counts_every_change():
    previous = "line\n"
    current = previous + "".join(f"new line {index}\n" for index in range(MAX_DIFF_LINES + 10))

    diff = build_draft_diff(previous, current, from_round=1, to_round=2)

    assert diff is not None
    assert diff["truncated"] is True
    assert diff["added"] == MAX_DIFF_LINES + 10
    assert len(diff["lines"]) == MAX_DIFF_LINES


def test_a_long_line_is_clipped_to_the_preview_width():
    previous = "short\n"
    current = "x" * (MAX_DIFF_LINE_CHARS + 50) + "\n"

    diff = build_draft_diff(previous, current, from_round=0, to_round=1)

    assert diff is not None
    added = next(line for line in diff["lines"] if line["kind"] == "added")
    assert len(added["text"]) == MAX_DIFF_LINE_CHARS
    assert added["text"].endswith("\u2026")
