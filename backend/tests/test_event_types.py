"""The frontend's event list is a copy of `EventType`, so it has to be checked, not trusted.

`src/lib/events.ts` attaches one `EventSource` listener per listed type, because the server
sends named events and `onmessage` only fires for unnamed ones. A type the backend emits but
the frontend forgets therefore fails *silently*: the run looks quiet, the timeline is empty,
and `run.completed_with_findings` arriving was indistinguishable from the stream hanging up.

Reading the TypeScript as text is crude, but the alternative is a second source of truth that
nobody notices is wrong. This fails on the drift instead.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.workflows.states import EventType

EVENTS_TS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "events.ts"


def _section(source: str, marker: str, closer: str) -> str:
    start = source.index(marker)
    end = source.index(closer, start)
    return source[start:end]


def test_the_stream_listens_for_every_event_the_backend_emits():
    source = EVENTS_TS.read_text(encoding="utf-8")

    listed = set(
        re.findall(r"'([a-z_]+\.[a-z_]+)'", _section(source, "RUN_EVENT_TYPES", "] as const"))
    )
    emitted = {event.value for event in EventType}

    assert listed, "the regex stopped matching; this test would pass vacuously"
    assert listed == emitted, (
        f"event types missing from the frontend: {sorted(emitted - listed)}; "
        f"listed but never emitted: {sorted(listed - emitted)}"
    )


def test_the_frontend_treats_every_terminal_event_as_terminal():
    source = EVENTS_TS.read_text(encoding="utf-8")

    listed = set(re.findall(r"'([a-z_]+\.[a-z_]+)'", _section(source, "TERMINAL_EVENTS", "])")))
    terminal = {
        EventType.RUN_COMPLETED.value,
        EventType.RUN_COMPLETED_WITH_FINDINGS.value,
        EventType.RUN_FAILED.value,
        EventType.RUN_CANCELLED.value,
    }

    assert listed, "the regex stopped matching; this test would pass vacuously"
    assert listed == terminal, (
        f"the page stops treating these as the end of a run: {sorted(terminal - listed)}"
    )
