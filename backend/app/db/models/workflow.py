"""Workflow, run, step, and source tables (plan 10).

Two shapes here are deliberate and easy to get wrong later:

- **The workflow is not the run.** A workflow holds the task the user asked for; a run
  holds one attempt at it, with its own budgets, plan, provider attribution, and cost.
  Revisions and reruns add runs, they never rewrite history.
- **Attribution columns are snapshots, not joins.** `workflow_steps` stores
  `provider_type` and `model_name` as text next to the foreign key, so deleting a
  provider configuration does not erase which model actually produced a step.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.workflows.states import (
    APPROVAL_ACTORS,
    APPROVAL_DECISIONS,
    EVENT_TYPES,
    REVIEW_VERDICTS,
    RUN_STATUSES,
    STEP_STATUSES,
    TERMINAL_STATUSES,
    TRIGGERS,
    WORKFLOW_STATUSES,
)


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    """Build `column IN ('a', 'b')` from the enum so the CHECK cannot drift."""
    joined = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({joined})"


#: `TERMINAL_STATUSES` is a frozenset, so derive the SQL order from the ordered enum.
#: An unstable predicate string would make Alembic report the same index as drift.
_TERMINAL_VALUES = {status.value for status in TERMINAL_STATUSES}
_TERMINAL_STATUS_LIST = ", ".join(
    f"'{value}'" for value in RUN_STATUSES if value in _TERMINAL_VALUES
)


class Workflow(Base):
    __tablename__ = "workflows"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    #: No standalone index on user_id: `ix_workflows_user_id_created_at` below
    #: already serves every user-scoped listing, and a second index would only add
    #: write cost.
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("research_projects.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text)

    #: Mirror of the latest run's status, plus 'draft' before the first run exists.
    #: The run row remains the authority; this column exists so lists do not need a
    #: lateral join to render a status.
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft", server_default=text("'draft'")
    )

    primary_provider_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_configs.id", ondelete="SET NULL")
    )
    fallback_provider_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_configs.id", ondelete="SET NULL")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    runs: Mapped[list[WorkflowRun]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan", order_by="WorkflowRun.run_number"
    )

    __table_args__ = (
        CheckConstraint(_in_clause("status", WORKFLOW_STATUSES), name="status_valid"),
        Index("ix_workflows_user_id_created_at", "user_id", "created_at"),
        Index("ix_workflows_project_id", "project_id"),
    )


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger: Mapped[str] = mapped_column(
        String(20), nullable=False, default="initial", server_default=text("'initial'")
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="queued", server_default=text("'queued'")
    )

    #: Effective limits captured at start. A later settings change must not alter what
    #: a finished run was allowed to do (plan 5.7).
    budgets_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    plan_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    #: The follow-up the reader typed for this run. Null on an initial run, whose prompt
    #: is the workflow objective; set on later runs so the conversation can show each
    #: question separately instead of rewriting the workflow's original objective.
    request_text: Mapped[str | None] = mapped_column(Text)

    final_output: Mapped[str | None] = mapped_column(Text)

    #: Findings still open when the run finished (plan 5.6). Written by the fact check and
    #: left in place on the run rather than only on a step, because this is what decides
    #: `completed_with_findings` and what the UI shows as a warning banner.
    findings_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )

    #: Warnings the engine raised outside any step: a skipped branch, a refused extra
    #: revision. They are not step output, so they need somewhere on the run to live or
    #: they exist only in the terminal event — which is not the record.
    warnings_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )

    tokens_in: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    tokens_out: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    cost_usd: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default=text("0")
    )

    fallback_used: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)

    #: Set by POST /run so a double-click returns the existing run instead of
    #: spending the budget twice (plan 11.1).
    idempotency_key: Mapped[str | None] = mapped_column(String(100))

    #: The graph state frozen at a human gate, so a decision can resume the run in a
    #: different process hours later. This is a checkpoint, not a history: it is deleted
    #: when the decision lands, because a stale checkpoint next to a decided run is an
    #: invitation to resume something twice.
    checkpoint_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    #: Written by the cancel endpoint and read by the engine at node boundaries
    #: (plan 11.3). Cancellation is a request, not a guarantee.
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    workflow: Mapped[Workflow] = relationship(back_populates="runs")
    steps: Mapped[list[WorkflowStep]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="WorkflowStep.sequence"
    )
    sources: Mapped[list[WorkflowSource]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="WorkflowSource.source_id"
    )
    events: Mapped[list[AgentEvent]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="AgentEvent.id"
    )
    reviews: Mapped[list[WorkflowReview]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="WorkflowReview.round"
    )
    approvals: Mapped[list[WorkflowApproval]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="WorkflowApproval.created_at"
    )

    __table_args__ = (
        CheckConstraint(_in_clause("status", RUN_STATUSES), name="status_valid"),
        CheckConstraint(_in_clause("trigger", TRIGGERS), name="trigger_valid"),
        # Full names, not bare labels: the uq naming convention has no name token, so
        # a short name here would become the literal constraint name in PostgreSQL.
        UniqueConstraint(
            "workflow_id", "run_number", name="uq_workflow_runs_workflow_id_run_number"
        ),
        UniqueConstraint(
            "workflow_id", "idempotency_key", name="uq_workflow_runs_workflow_id_idempotency_key"
        ),
        # The orphan sweep looks for non-terminal runs, which is a scan of this column.
        Index("ix_workflow_runs_status", "status"),
        # At most one live run per workflow. The service also checks this, but a
        # check-then-insert is not a constraint; two tabs or two API workers can both
        # pass it. `awaiting_approval` counts as live: a parked run still owns its
        # checkpoint and must not be shadowed by a second run.
        Index(
            "uq_workflow_runs_one_active",
            "workflow_id",
            unique=True,
            postgresql_where=text(f"status NOT IN ({_TERMINAL_STATUS_LIST})"),
        ),
    )


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False
    )
    #: The order this step ran in, assigned by the engine.
    #:
    #: Not a nicety: `started_at` alone cannot order steps. On Windows the clock ticks at
    #: about 15ms, so two fast steps share a timestamp, and the tie-break on `step_key` put
    #: `fact_check.r0` before the `writer.r0` it checked. The record claimed the check came
    #: first. A counter cannot tie.
    sequence: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    #: Stable per run: "orchestrator", "research", "writer.r0". Retries update this
    #: row and increment `attempt`; they never insert a second one.
    step_key: Mapped[str] = mapped_column(String(50), nullable=False)
    agent_name: Mapped[str] = mapped_column(String(50), nullable=False)
    agent_version: Mapped[str] = mapped_column(String(50), nullable=False, default="v1")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    attempt: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    input_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    output_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    provider_config_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_configs.id", ondelete="SET NULL")
    )
    provider_type: Mapped[str | None] = mapped_column(String(20))
    model_name: Mapped[str | None] = mapped_column(String(200))

    tokens_in: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    tokens_out: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    cost_usd: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default=text("0")
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    fallback_triggered: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    fallback_reason: Mapped[str | None] = mapped_column(Text)

    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped[WorkflowRun] = relationship(back_populates="steps")

    __table_args__ = (
        CheckConstraint(_in_clause("status", STEP_STATUSES), name="status_valid"),
        # This unique constraint's index is also the (run_id, step_key) lookup index
        # the plan asks for; a separate Index would duplicate it.
        UniqueConstraint("run_id", "step_key", name="uq_workflow_steps_run_id_step_key"),
    )


class WorkflowSource(Base):
    __tablename__ = "workflow_sources"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False
    )
    workflow_step_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workflow_steps.id", ondelete="SET NULL")
    )
    #: The "S1" label citations use. Assigned by Auron, never by the model or the
    #: search provider, which is what makes citation checking mechanical (plan 5.2).
    source_id: Mapped[str] = mapped_column(String(10), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(2000), nullable=False, default="")
    #: SHA-256 of the exact retrieved text, so a run can be audited against what was
    #: actually read rather than what the page says today (plan 13.1).
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[WorkflowRun] = relationship(back_populates="sources")

    __table_args__ = (
        UniqueConstraint("run_id", "source_id", name="uq_workflow_sources_run_id_source_id"),
    )


class AgentEvent(Base):
    """One line of the run's audit trail, and the unit the SSE stream carries (plan 10).

    `id` is a BIGSERIAL rather than a UUID on purpose: it is the SSE `Last-Event-ID`, so
    it has to be ordered and comparable. Reconnect is then a single indexed query for
    rows greater than the last id the client saw, which is why the `(run_id, id)` index
    is not optional (plan 10.1).

    Events are append-only and never updated: a correction is a new event, because a
    rewritten history is not an audit trail.
    """

    __tablename__ = "agent_events"

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=False),
        primary_key=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False
    )
    workflow_step_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workflow_steps.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    #: Redacted by the persistence helper before it reaches this column; a provider key
    #: in an event payload would be just as exposed as one in a log line.
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[WorkflowRun] = relationship(back_populates="events")

    __table_args__ = (
        CheckConstraint(_in_clause("event_type", EVENT_TYPES), name="event_type_valid"),
        # The replay query: WHERE run_id = ? AND id > ? ORDER BY id.
        Index("ix_agent_events_run_id_id", "run_id", "id"),
    )


class WorkflowReview(Base):
    """One reviewer decision, per round (plan 10 `workflow_reviews`).

    Append-only like the event log: a revision round does not edit the verdict that
    caused it. The table is what makes "the reviewer asked for two revisions" auditable
    after the fact rather than a claim in a summary.
    """

    __tablename__ = "workflow_reviews"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_agent: Mapped[str] = mapped_column(
        String(50), nullable=False, default="reviewer", server_default=text("'reviewer'")
    )
    #: approve | revise | reject — the three verdicts from plan 5.6, and no others.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Structured revision notes, not prose: the writer receives this list directly.
    feedback: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[WorkflowRun] = relationship(back_populates="reviews")

    __table_args__ = (
        CheckConstraint(_in_clause("status", REVIEW_VERDICTS), name="status_valid"),
        # One verdict per round: a second review of the same draft is a bug, and this
        # makes it a constraint violation instead of a confusing history.
        UniqueConstraint("run_id", "round", name="uq_workflow_reviews_run_id_round"),
    )


class WorkflowApproval(Base):
    """A person's decision at the human gate (plan 5.8).

    Separate from `workflow_reviews` rather than a row in it with an `actor` column: the
    reviewer's verdict and the human's decision can disagree — that is the entire point of
    the gate — and two rows claiming "round 0" with different meanings would make the
    revision history unreadable. One row per run, because a run pauses once.
    """

    __tablename__ = "workflow_approvals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    actor: Mapped[str] = mapped_column(
        String(20), nullable=False, default="human", server_default=text("'human'")
    )
    #: approve | revise | reject — the same three words the reviewer uses.
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Why. Required for `revise` (the writer receives it) and `reject` (it becomes the
    #: run's error message), optional for `approve`.
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    #: The round the human was looking at when they decided.
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    #: SHA-256 of the draft markdown presented for approval (Phase 3 Echo integration).
    draft_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: Structured preview metadata (diff stats, excerpt) captured at approval time.
    draft_preview: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: SHA-256 the client said it was looking at when it decided. A mismatch means the
    #: page was stale, and the decision is refused rather than recorded against a draft
    #: the person never saw.
    revision_draft_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[WorkflowRun] = relationship(back_populates="approvals")

    __table_args__ = (
        CheckConstraint(_in_clause("actor", APPROVAL_ACTORS), name="actor_valid"),
        CheckConstraint(_in_clause("decision", APPROVAL_DECISIONS), name="decision_valid"),
    )
