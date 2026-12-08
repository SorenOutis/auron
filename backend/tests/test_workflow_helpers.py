"""Small service helpers that are easy to change and expensive to get wrong."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.services.workflows import _clip, _cursor, _effective_objective, _start_lock_key


class _Payload:
    def __init__(self, *, objective: str, title: str, instructions: str | None) -> None:
        self.objective = objective
        self.title = title
        self.instructions = instructions


def test_an_explicit_objective_is_used_verbatim():
    payload = _Payload(objective="Explain the river.", title="Ignored", instructions="Also ignored")
    assert _effective_objective(payload) == "Explain the river."


def test_a_blank_objective_is_composed_from_the_title_and_instructions():
    payload = _Payload(objective="", title="Nitrate briefing.", instructions="Cover 2026.")
    assert _effective_objective(payload) == "Nitrate briefing. Cover 2026."


def test_a_blank_objective_without_instructions_is_the_title():
    payload = _Payload(objective="", title="Nitrate briefing", instructions="  ")
    assert _effective_objective(payload) == "Nitrate briefing"


def test_clipping_keeps_short_text_untouched():
    assert _clip("  short  ", 10) == "short"


def test_clipping_marks_a_cut_with_an_ellipsis():
    clipped = _clip("x" * 12, 10)
    assert len(clipped) == 11
    assert clipped.endswith("\u2026")


def test_cursors_are_url_safe_and_round_trip():
    timestamp = datetime(2026, 2, 11, 12, 30, tzinfo=UTC)
    cursor = _cursor(timestamp)
    assert cursor == "2026-02-11T12:30:00Z"
    assert "+" not in cursor
    assert datetime.fromisoformat(cursor) == timestamp


def test_the_start_lock_key_is_stable_and_signed():
    user_id = uuid.UUID("12345678-1234-5678-1234-567812345678")
    key = _start_lock_key(user_id)
    assert key == _start_lock_key(user_id)
    assert -(2**63) <= key < 2**63
    assert key != _start_lock_key(uuid.UUID("87654321-1234-5678-1234-567812345678"))
