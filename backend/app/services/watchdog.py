"""Fail runs that stopped moving while the process stayed up.

`recover_orphaned_runs` covers a restart: at boot, every non-terminal run is dead by
definition. It does not cover the quieter failure — a task that vanished or deadlocked in
a process that never went away. Those runs sit at "working" forever, and a chat interface
that says "Thinking" indefinitely is worse than one that admits it stopped.

The sweep is deliberately conservative. It reads the newest timestamp on the run (start,
last step, last event) and only fails a run after a long quiet period, so a slow provider
call is never mistaken for a dead one. A parked run is exempt: waiting for a person is not
a stall.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ErrorCode
from app.core.settings import Settings
from app.db.models import AgentEvent, Workflow, WorkflowRun, WorkflowStep
from app.db.session import get_sessionmaker
from app.workflows.events import EventRecorder
from app.workflows.states import TERMINAL_STATUSES, EventType, RunStatus

logger = logging.getLogger(__name__)

_TERMINAL_VALUES = tuple(status.value for status in TERMINAL_STATUSES)

#: How often the sweep looks. Checking often enough to catch a dead run while the reader
#: is still looking at it is the point; the staleness window decides what "dead" means.
SWEEP_INTERVAL_SECONDS = 60.0


def _aware(value: datetime | None) -> datetime | None:
    """Normalise a database timestamp. SQLite-backed tests hand back naive datetimes;
    a naive value compared with an aware cutoff raises instead of answering."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def last_activity(session: AsyncSession, run: WorkflowRun) -> datetime:
    """The newest thing the run did, from the three places progress is recorded."""
    last_event = await session.scalar(
        select(func.max(AgentEvent.created_at)).where(AgentEvent.run_id == run.id)
    )
    last_step = await session.scalar(
        select(
            func.max(func.coalesce(WorkflowStep.completed_at, WorkflowStep.started_at))
        ).where(WorkflowStep.run_id == run.id)
    )
    marks = [
        mark
        for mark in (
            _aware(run.started_at),
            _aware(run.created_at),
            _aware(last_event),
            _aware(last_step),
        )
        if mark is not None
    ]
    return max(marks)


async def _last_activities(
    session: AsyncSession, runs: list[WorkflowRun]
) -> dict[uuid.UUID, datetime]:
    """Batch-fetch the newest activity mark across all candidate runs in two queries."""
    run_ids = [run.id for run in runs]
    event_rows = await session.execute(
        select(AgentEvent.run_id, func.max(AgentEvent.created_at))
        .where(AgentEvent.run_id.in_(run_ids))
        .group_by(AgentEvent.run_id)
    )
    last_events: dict[uuid.UUID, datetime | None] = {
        run_id: _aware(ts) for run_id, ts in event_rows.all()
    }

    step_rows = await session.execute(
        select(
            WorkflowStep.run_id,
            func.max(func.coalesce(WorkflowStep.completed_at, WorkflowStep.started_at)),
        )
        .where(WorkflowStep.run_id.in_(run_ids))
        .group_by(WorkflowStep.run_id)
    )
    last_steps: dict[uuid.UUID, datetime | None] = {
        run_id: _aware(ts) for run_id, ts in step_rows.all()
    }

    result: dict[uuid.UUID, datetime] = {}
    for run in runs:
        marks = [
            mark
            for mark in (
                _aware(run.started_at),
                _aware(run.created_at),
                last_events.get(run.id),
                last_steps.get(run.id),
            )
            if mark is not None
        ]
        result[run.id] = max(marks)
    return result


async def fail_stale_runs(
    session: AsyncSession,
    *,
    stale_after_seconds: int,
    now: datetime | None = None,
) -> list[uuid.UUID]:
    """Fail every run that has recorded nothing for `stale_after_seconds`.

    Returns the ids that were touched. The optional `now` exists so a test can stand at a
    chosen moment instead of waiting out a fifteen-minute window.
    """
    moment = now or datetime.now(UTC)
    cutoff = moment - timedelta(seconds=stale_after_seconds)

    result = await session.execute(
        select(WorkflowRun).where(WorkflowRun.status.notin_(_TERMINAL_VALUES))
    )
    # A run parked at the gate with its checkpoint intact is waiting on a person and is
    # allowed to wait indefinitely. One whose checkpoint is gone is not parked: its resume
    # died, and no further decision can arrive.
    candidates = [
        run
        for run in result.scalars().all()
        if not (
            run.status == RunStatus.AWAITING_APPROVAL.value and run.checkpoint_json
        )
    ]
    if not candidates:
        return []

    activity_by_run = await _last_activities(session, candidates)
    stale: list[tuple[WorkflowRun, datetime]] = [
        (run, activity_by_run[run.id])
        for run in candidates
        if activity_by_run[run.id] <= cutoff
    ]
    if not stale:
        return []

    wf_ids = {run.workflow_id for run, _ in stale}
    wf_result = await session.execute(select(Workflow).where(Workflow.id.in_(wf_ids)))
    workflows_by_id = {wf.id: wf for wf in wf_result.scalars().all()}

    touched: list[uuid.UUID] = []
    staged: list[tuple[EventRecorder, AgentEvent]] = []
    for run, quiet_since in stale:
        # Reported as the time actually missed, not the threshold: "90 minutes" is the
        # useful sentence, and a fixed number would make every stalled run look alike.
        minutes = max(1, round((moment - quiet_since).total_seconds() / 60))
        run.status = RunStatus.FAILED.value
        run.error_code = ErrorCode.INTERRUPTED.value
        run.error_message = f"The run stopped reporting progress for {minutes} minutes."
        run.completed_at = moment
        run.checkpoint_json = None
        workflow = workflows_by_id.get(run.workflow_id)
        if workflow is not None:
            workflow.status = RunStatus.FAILED.value
        # Recorded in the same transaction as the status change so no reader can observe
        # a failed run with no explanation in the event log.
        recorder = EventRecorder(session, run.id)
        event = await recorder.stage(
            EventType.RUN_FAILED,
            message=f"no progress for {minutes} minutes; the run was stopped",
            metadata={
                "status": RunStatus.FAILED.value,
                "error_code": ErrorCode.INTERRUPTED.value,
            },
        )
        staged.append((recorder, event))
        touched.append(run.id)

    await session.commit()

    for recorder, event in staged:
        recorder.publish(event)

    logger.warning("watchdog failed %d stalled run(s): %s", len(touched), touched)
    return touched


async def sweep_once(settings: Settings) -> list[uuid.UUID]:
    """One pass over the runs, in its own session — the watchdog outlives any request."""
    async with get_sessionmaker()() as session:
        return await fail_stale_runs(
            session, stale_after_seconds=settings.run_stall_seconds
        )


async def run_watchdog(settings: Settings) -> None:
    """Sweep until cancelled. A failing sweep is logged, never fatal: the next pass may
    work, and the process exists to serve other runs in the meantime."""
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
        try:
            await sweep_once(settings)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - a watchdog must never take the app down
            logger.warning("run watchdog sweep failed", exc_info=True)
