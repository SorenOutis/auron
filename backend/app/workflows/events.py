"""Event log and in-process bus (plan 11.2).

Two responsibilities that are easy to conflate, kept apart here on purpose:

- **The database is the record.** `EventRecorder.emit()` writes an `agent_events` row and
  commits before anything is published, so a reconnect can always rebuild the full
  history from `id > Last-Event-ID`. The stream is a convenience layered on top.
- **The bus is best-effort delivery.** It only carries events to streams that are
  already open. It never buffers for a client that is not connected, because the replay
  query is the thing that makes reconnects correct — a bus buffer that silently grows
  would be a second, worse, source of truth.

When a subscriber cannot keep up, its queue fills. Rather than dropping events quietly,
the subscriber is marked `lagged` and the stream sends `event: resync` and closes; the
client reconnects with its last id and replays from the database. Dropping events
silently would make the stream lie, which is worse than making it reconnect.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redaction import redact
from app.db.models import AgentEvent
from app.workflows.states import TERMINAL_EVENT_TYPES, EventType

logger = logging.getLogger(__name__)

#: Per-subscriber buffer. A run emits on the order of ten events, so this is generous;
#: it exists to bound memory if a client stops reading without disconnecting.
DEFAULT_QUEUE_SIZE = 200


@dataclass(eq=False)
class Subscriber:
    # `eq=False` is load-bearing: subscribers are identified by identity, and the default
    # dataclass equality makes the instance unhashable, which breaks the set they live in.

    queue: asyncio.Queue[dict[str, Any]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=DEFAULT_QUEUE_SIZE)
    )
    #: Set when a publish had to drop an event for this subscriber.
    lagged: bool = False


class EventBus:
    """In-process fan-out. One instance per process; see `get_bus()`."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[Subscriber]] = {}

    def subscribe(self, run_id: str) -> Subscriber:
        subscriber = Subscriber()
        # Coerced, not trusted: `publish` keys by `str(run_id)`, so a caller that passed a
        # UUID would subscribe to a key nothing ever publishes to and then wait forever for
        # events that were delivered to nobody.
        self._subscribers.setdefault(str(run_id), set()).add(subscriber)
        return subscriber

    def unsubscribe(self, run_id: str, subscriber: Subscriber) -> None:
        key = str(run_id)
        subscribers = self._subscribers.get(key)
        if subscribers is None:
            return
        subscribers.discard(subscriber)
        if not subscribers:
            # Do not leak an empty set per finished run; the dict is long-lived.
            self._subscribers.pop(key, None)

    def publish(self, run_id: str, payload: dict[str, Any]) -> None:
        for subscriber in list(self._subscribers.get(str(run_id), ())):
            try:
                subscriber.queue.put_nowait(payload)
            except asyncio.QueueFull:
                # Keep the flag, drop the event: the stream will tell the client to
                # replay rather than pretend it saw everything.
                subscriber.lagged = True
                logger.warning(
                    "event stream for run %s lagged; subscriber marked for resync", run_id
                )

    def subscriber_count(self, run_id: str) -> int:
        return len(self._subscribers.get(str(run_id), ()))

    def reset(self) -> None:
        self._subscribers.clear()


_bus = EventBus()


def get_bus() -> EventBus:
    return _bus


def reset_bus() -> None:
    _bus.reset()


def serialize(event: AgentEvent) -> dict[str, Any]:
    """The wire shape for one event. Shared by the live bus and the replay path so a
    client cannot tell which one delivered an event."""
    created = event.created_at
    if created.tzinfo is None:  # pragma: no cover - column is timezone-aware
        created = created.replace(tzinfo=UTC)
    return {
        "id": event.id,
        "type": event.event_type,
        "message": event.message,
        "step_id": str(event.workflow_step_id) if event.workflow_step_id else None,
        "created_at": created.isoformat(),
        "data": event.metadata_json or {},
    }


def format_sse(payload: dict[str, Any]) -> str:
    """One SSE frame. `id:` is what the browser echoes back as `Last-Event-ID`."""
    body = json.dumps(payload, separators=(",", ":"), default=str)
    return f"id: {payload['id']}\nevent: {payload['type']}\ndata: {body}\n\n"


def is_terminal_event(payload: dict[str, Any]) -> bool:
    return payload.get("type") in TERMINAL_EVENT_TYPES


class EventRecorder:
    """Writes events for one run and publishes them after the commit.

    Publishing after the commit is the ordering rule that makes the reconnect path
    correct: a client that saw an `id` can always find that row in the database.
    """

    def __init__(
        self,
        session: AsyncSession,
        run_id: Any,
        *,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.run_id = run_id
        self.bus = bus or _bus

    async def emit(
        self,
        event_type: EventType | str,
        *,
        message: str | None = None,
        metadata: dict[str, Any] | None = None,
        step_id: Any = None,
    ) -> AgentEvent:
        event = await self.stage(
            event_type, message=message, metadata=metadata, step_id=step_id
        )
        await self.session.commit()
        self.publish(event)
        return event

    async def stage(
        self,
        event_type: EventType | str,
        *,
        message: str | None = None,
        metadata: dict[str, Any] | None = None,
        step_id: Any = None,
        event: AgentEvent | None = None,
    ) -> AgentEvent:
        """Add the event to the session without committing it or publishing it.

        This exists so a state change and the event explaining it can land in a single
        transaction. Writing the status first and the event second leaves a window where a
        client polls, sees `awaiting_approval`, and finds no reason in the log — which is
        exactly what a person looking at the screen would then report as a broken gate. The
        window is real: it failed an end-to-end test in CI and passed locally, which is what
        a race looks like.

        The caller commits, then calls `publish`, so the rule that nothing is published
        before it is durable still holds.
        """
        if event is None:
            event = AgentEvent(
                run_id=self.run_id,
                workflow_step_id=step_id,
                event_type=str(event_type),
                message=message,
                # Redacted like every other persisted payload: an event is a log line with
                # a database row, and gets the same treatment.
                metadata_json=redact(metadata or {}),
            )
            self.session.add(event)
        # Flush assigns the identity primary key; commit publishes nothing yet.
        await self.session.flush()
        return event

    def publish(self, event: AgentEvent) -> None:
        """Push a committed event to live subscribers."""
        self.bus.publish(str(self.run_id), serialize(event))
