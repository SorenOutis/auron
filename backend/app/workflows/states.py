"""Workflow run states and the transitions between them (plan 12.1).

This module holds no database imports on purpose: the table constraints in
`app.db.models.workflow` derive their allowed values from these tuples, and the
engine imports the same tuples to validate writes. One definition, two consumers,
so a new state cannot be added to the enum while the CHECK constraint silently
keeps rejecting it.
"""

from __future__ import annotations

from enum import StrEnum


class RunStatus(StrEnum):
    QUEUED = "queued"
    PLANNING = "planning"
    RESEARCHING = "researching"
    ANALYZING = "analyzing"
    WRITING = "writing"
    FACT_CHECKING = "fact_checking"
    REVIEWING = "reviewing"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    COMPLETED_WITH_FINDINGS = "completed_with_findings"
    FAILED = "failed"
    CANCELLED = "cancelled"


#: Statuses a run can end in. Nothing transitions out of these.
TERMINAL_STATUSES: frozenset[RunStatus] = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.COMPLETED_WITH_FINDINGS,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }
)

#: A workflow exists before its first run, so its mirror column needs one value the
#: run enum does not have. Every other workflow status is copied from the active run.
WORKFLOW_STATUSES: tuple[str, ...] = ("draft",) + tuple(status.value for status in RunStatus)

RUN_STATUSES: tuple[str, ...] = tuple(status.value for status in RunStatus)

TRIGGERS: tuple[str, ...] = ("initial", "revision", "rerun", "retry")

STEP_STATUSES: tuple[str, ...] = ("pending", "running", "completed", "failed", "skipped")


#: Declared transitions. A run may only move along these edges.
TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.QUEUED: frozenset({RunStatus.PLANNING, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.PLANNING: frozenset(
        {RunStatus.RESEARCHING, RunStatus.WRITING, RunStatus.FAILED, RunStatus.CANCELLED}
    ),
    RunStatus.RESEARCHING: frozenset(
        {
            RunStatus.ANALYZING,
            RunStatus.WRITING,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.ANALYZING: frozenset({RunStatus.WRITING, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.WRITING: frozenset(
        {
            RunStatus.FACT_CHECKING,
            RunStatus.REVIEWING,
            RunStatus.COMPLETED,
            RunStatus.COMPLETED_WITH_FINDINGS,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.FACT_CHECKING: frozenset(
        {RunStatus.REVIEWING, RunStatus.WRITING, RunStatus.FAILED, RunStatus.CANCELLED}
    ),
    RunStatus.REVIEWING: frozenset(
        {
            RunStatus.WRITING,
            RunStatus.AWAITING_APPROVAL,
            RunStatus.COMPLETED,
            RunStatus.COMPLETED_WITH_FINDINGS,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.AWAITING_APPROVAL: frozenset(
        {
            RunStatus.WRITING,
            RunStatus.COMPLETED,
            RunStatus.COMPLETED_WITH_FINDINGS,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
}


class TransitionError(ValueError):
    """An illegal state transition. Raised before the write, never after."""


def can_transition(current: RunStatus, target: RunStatus) -> bool:
    if current in TERMINAL_STATUSES:
        return False
    return target in TRANSITIONS.get(current, frozenset())


def assert_transition(current: RunStatus, target: RunStatus) -> None:
    """Validate one edge.

    Terminal states are frozen: a finished run is never edited in place, because the
    whole point of the run record is that it describes what actually happened. A rerun
    creates a new row with the next `run_number`.
    """
    if can_transition(current, target):
        return
    raise TransitionError(
        f"cannot move run from {current.value!r} to {target.value!r}"
        + (" (run is already terminal)" if current in TERMINAL_STATUSES else "")
    )


def is_terminal(status: RunStatus | str) -> bool:
    return str(status) in {state.value for state in TERMINAL_STATUSES}


class EventType(StrEnum):
    """Run events written to `agent_events` and streamed over SSE (plan 10, 11.2).

    The database CHECK constraint derives its values from `EVENT_TYPES`, so adding an
    event type here without a migration is impossible rather than silently rejected at
    insert time.
    """

    RUN_STARTED = "run.started"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    RUN_CANCELLED = "run.cancelled"
    RUN_CANCEL_REQUESTED = "run.cancel_requested"

    PLAN_CREATED = "plan.created"

    STEP_STARTED = "step.started"
    STEP_COMPLETED = "step.completed"
    STEP_FAILED = "step.failed"
    STEP_RETRYING = "step.retrying"

    TOOL_CALLED = "tool.called"
    PROVIDER_SWITCHED = "provider.switched"
    BUDGET_EXCEEDED = "budget.exceeded"


EVENT_TYPES: tuple[str, ...] = tuple(event.value for event in EventType)

#: Events that end a stream. The server closes the connection after one of these, so a
#: browser holds one connection per live run instead of one per finished run.
TERMINAL_EVENT_TYPES: frozenset[str] = frozenset(
    {
        EventType.RUN_COMPLETED.value,
        EventType.RUN_FAILED.value,
        EventType.RUN_CANCELLED.value,
    }
)
