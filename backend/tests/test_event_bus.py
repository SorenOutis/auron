"""The event bus and SSE framing (plan 11.2).

These are the parts of live monitoring that are easy to get subtly wrong and hard to see
wrong in a browser: a dropped event, a frame the browser cannot parse, or a terminal
event that never closes the stream. None of them need a database, so they are pinned
down here rather than only through the API.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.workflows.events import (
    EventBus,
    Subscriber,
    format_sse,
    is_terminal_event,
    serialize,
)


def _event(
    event_id: int,
    event_type: str = "step.started",
    *,
    message: str | None = None,
    metadata: dict | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=event_id,
        event_type=event_type,
        message=message,
        workflow_step_id=None,
        created_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        metadata_json=metadata or {},
    )


# --- bus ------------------------------------------------------------------


async def test_publish_reaches_a_subscriber():
    bus = EventBus()
    subscriber = bus.subscribe("run-1")

    bus.publish("run-1", {"id": 1})

    assert subscriber.queue.get_nowait() == {"id": 1}


async def test_publish_does_not_cross_runs():
    bus = EventBus()
    first = bus.subscribe("run-1")
    second = bus.subscribe("run-2")

    bus.publish("run-1", {"id": 1})

    assert first.queue.qsize() == 1
    assert second.queue.empty()


async def test_unsubscribe_stops_delivery_and_cleans_up():
    bus = EventBus()
    subscriber = bus.subscribe("run-1")
    bus.unsubscribe("run-1", subscriber)

    bus.publish("run-1", {"id": 1})

    assert subscriber.queue.empty()
    # The dict must not accumulate an empty set per finished run.
    assert bus.subscriber_count("run-1") == 0


async def test_unsubscribe_keeps_other_subscribers():
    bus = EventBus()
    first = bus.subscribe("run-1")
    second = bus.subscribe("run-1")

    bus.unsubscribe("run-1", first)
    bus.publish("run-1", {"id": 7})

    assert bus.subscriber_count("run-1") == 1
    assert second.queue.get_nowait() == {"id": 7}


async def test_unsubscribe_cleans_up_uuid_key():
    bus = EventBus()
    run_id = uuid.uuid4()
    subscriber = bus.subscribe(run_id)
    bus.unsubscribe(run_id, subscriber)

    assert bus._subscribers == {}


async def test_a_full_queue_marks_the_subscriber_lagged_instead_of_blocking():
    """Silent loss is the failure mode to avoid: the stream must learn it fell behind."""
    bus = EventBus()
    subscriber = Subscriber(queue=asyncio.Queue(maxsize=2))

    bus._subscribers["run-1"] = {subscriber}

    for event_id in (1, 2, 3):
        bus.publish("run-1", {"id": event_id})

    assert subscriber.lagged is True
    # Two delivered, one dropped: the client will be told to resync rather than left
    # with a gap it cannot detect.
    assert subscriber.queue.qsize() == 2


# --- wire format ----------------------------------------------------------


def test_serialize_shape_matches_the_contract():
    payload = serialize(
        _event(1042, "step.completed", message="researcher finished", metadata={"tokens_out": 812})
    )

    assert payload == {
        "id": 1042,
        "type": "step.completed",
        "message": "researcher finished",
        "step_id": None,
        "created_at": "2026-01-02T03:04:05+00:00",
        "data": {"tokens_out": 812},
    }


def test_serialize_renders_step_id_as_a_string():
    event = _event(1)
    event.workflow_step_id = uuid.uuid4()

    assert serialize(event)["step_id"] == str(event.workflow_step_id)


def test_format_sse_emits_id_event_and_data():
    frame = format_sse({"id": 7, "type": "run.completed", "data": {"status": "completed"}})

    assert frame.startswith("id: 7\nevent: run.completed\ndata: ")
    # Frames must end with a blank line or the browser does not dispatch the event.
    assert frame.endswith("\n\n")
    assert '"status":"completed"' in frame


def test_format_sse_keeps_one_frame_per_line():
    """A newline inside `data:` would split the frame and corrupt the stream."""
    frame = format_sse({"id": 1, "type": "step.failed", "message": "line one\nline two"})

    # Exactly three content lines, then the blank line that terminates the frame.
    assert len(frame.rstrip("\n").splitlines()) == 3
    assert frame.endswith("\n\n")
    assert "\\n" in frame


@pytest.mark.parametrize(
    ("event_type", "expected"),
    [
        ("run.completed", True),
        ("run.failed", True),
        ("run.cancelled", True),
        ("step.completed", False),
        ("tool.called", False),
    ],
)
def test_terminal_event_detection(event_type: str, expected: bool):
    assert is_terminal_event({"type": event_type}) is expected

# --- staging vs emitting --------------------------------------------------


class _RecordingSession:
    """Enough of an AsyncSession to see whether a commit happened."""

    def __init__(self) -> None:
        self.added: list[object] = []
        self.commits = 0

    def add(self, obj: object) -> None:
        # A real row gets `created_at` from the server default; serialization reads it.
        if getattr(obj, "created_at", None) is None:
            obj.created_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
        if getattr(obj, "metadata_json", None) is None:
            obj.metadata_json = {}
        self.added.append(obj)

    async def flush(self) -> None:
        for index, obj in enumerate(self.added, start=1):
            obj.id = index

    async def commit(self) -> None:
        self.commits += 1


async def test_stage_does_not_commit_or_publish():
    """A state change and the event explaining it must be able to share one transaction.

    `approval.requested` used to be emitted after the parked status was committed, so a
    client could poll between the two and find a gate with no reason in the log — the exact
    confusion a human gate exists to prevent. It passed locally and failed in CI.
    """
    from app.workflows.events import EventRecorder

    session = _RecordingSession()
    bus = EventBus()
    run_id = uuid.uuid4()
    subscriber = bus.subscribe(run_id)
    recorder = EventRecorder(session=session, run_id=run_id, bus=bus)

    event = await recorder.stage("approval.requested", message="waiting")

    assert len(session.added) == 1
    assert event.id == 1, "flush should have assigned an identity"
    assert session.commits == 0, "staging must not commit on its own"
    assert subscriber.queue.empty(), "nothing is published before it is durable"


async def test_emit_commits_before_it_publishes():
    from app.workflows.events import EventRecorder

    session = _RecordingSession()
    bus = EventBus()
    run_id = uuid.uuid4()
    subscriber = bus.subscribe(run_id)
    recorder = EventRecorder(session=session, run_id=run_id, bus=bus)

    await recorder.emit("run.completed", message="done")

    assert session.commits == 1
    assert not subscriber.queue.empty(), "a committed event reaches live subscribers"
