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

#: The reviewer's three verdicts, and no others (plan 5.6). A human gate uses the same
#: three words on purpose: "approve", "revise", and "reject" mean the same thing whether
#: a model or a person said them, and one vocabulary is one thing to learn.
REVIEW_VERDICTS: tuple[str, ...] = ("approve", "revise", "reject")

#: Who decided. Kept as a column rather than inferred from which table the row is in,
#: because the UI has to say "the reviewer approved" or "you approved" and guessing that
#: from a join is how those two get confused.
APPROVAL_ACTORS: tuple[str, ...] = ("human",)
APPROVAL_DECISIONS: tuple[str, ...] = ("approve", "revise", "reject")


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
    # A fact check can be the last node: with review switched off by the plan, a
    # finding still has to be able to end the run (plan 5.6).
    RunStatus.FACT_CHECKING: frozenset(
        {
            RunStatus.REVIEWING,
            RunStatus.WRITING,
            RunStatus.COMPLETED,
            RunStatus.COMPLETED_WITH_FINDINGS,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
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
    RUN_COMPLETED_WITH_FINDINGS = "run.completed_with_findings"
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

    # Verification (plan 5.5, 5.6). `findings.recorded` carries the count and the
    # severities so the monitor can show a check that came back dirty without the
    # client having to fetch the run.
    FINDINGS_RECORDED = "findings.recorded"
    REVIEW_COMPLETED = "review.completed"
    REVISION_REQUESTED = "revision.requested"

    # Human gate (plan 5.8). `approval.requested` is deliberately not terminal: the run
    # is parked, and the stream stays open so a decision taken in another tab shows up
    # here without a reload.
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_DECIDED = "approval.decided"


EVENT_TYPES: tuple[str, ...] = tuple(event.value for event in EventType)

#: Events that end a stream. The server closes the connection after one of these, so a
#: browser holds one connection per live run instead of one per finished run.
TERMINAL_EVENT_TYPES: frozenset[str] = frozenset(
    {
        EventType.RUN_COMPLETED.value,
        EventType.RUN_COMPLETED_WITH_FINDINGS.value,
        EventType.RUN_FAILED.value,
        EventType.RUN_CANCELLED.value,
    }
)
