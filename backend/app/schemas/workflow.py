"""Workflow, run, step, and source schemas (plan 11)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.workflows.states import RUN_STATUSES, RunStatus


class WorkflowCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    #: Optional since the title is enough to start: a blank objective means the title
    #: (and any instructions) are the assignment. When one is given it still has to be
    #: a real sentence, because a five-character objective produces a five-character plan.
    objective: str | None = Field(
        default=None,
        max_length=8000,
        description=(
            "What the team of agents should produce. Be specific. Left blank, the title "
            "and any instructions become the objective."
        ),
    )
    instructions: str | None = Field(default=None, max_length=8000)
    project_id: uuid.UUID | None = None
    primary_provider_id: uuid.UUID | None = None
    fallback_provider_id: uuid.UUID | None = None
    #: Per-workflow budget overrides. Values are captured into the run at start, so
    #: changing settings later cannot retroactively alter a finished run (plan 5.7).
    budgets: dict[str, int] | None = None

    @field_validator("title")
    @classmethod
    def _title_is_not_whitespace(cls, value: str) -> str:
        value = value.strip()
        if value == "":
            raise ValueError("must not be blank")
        return value

    @field_validator("objective")
    @classmethod
    def _objective_or_none(cls, value: str | None) -> str | None:
        """Empty means absent. A short one is refused rather than silently expanded."""
        if value is None:
            return None
        value = value.strip()
        if value == "":
            return None
        if len(value) < 10:
            raise ValueError(
                "must be at least 10 characters, or leave the objective blank to use the title"
            )
        return value


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    objective: str
    instructions: str | None
    status: str
    project_id: uuid.UUID | None = None
    primary_provider_id: uuid.UUID | None
    fallback_provider_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class WorkflowDetailOut(WorkflowOut):
    runs: list[RunSummaryOut]


class WorkflowListOut(BaseModel):
    items: list[WorkflowOut]
    next_cursor: str | None = None


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    step_key: str
    agent_name: str
    agent_version: str
    status: str
    attempt: int
    #: Which model produced this step. Snapshotted, so it survives provider deletion.
    provider_config_id: uuid.UUID | None
    provider_type: str | None
    model_name: str | None
    tokens_in: int
    tokens_out: int
    latency_ms: int
    fallback_triggered: bool
    fallback_reason: str | None
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    output_json: dict[str, Any] | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_id: str
    title: str
    url: str
    content_hash: str
    source_metadata_json: dict[str, Any]
    retrieved_at: datetime


class RunSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_id: uuid.UUID
    run_number: int
    trigger: str
    status: str
    budgets_json: dict[str, Any]
    fallback_used: bool
    tokens_in: int
    tokens_out: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    #: The follow-up typed for this run. Null on an initial run, where the workflow
    #: objective is the prompt; the UI renders the two the same way.
    request_text: str | None = None
    #: Set when a cancellation was *requested* (plan 11.3). The run may still finish
    #: normally, so this is reported separately from `status` rather than folded into it.
    cancel_requested_at: datetime | None = None


class FindingOut(BaseModel):
    """A check's finding, in the shape the engine stored it.

    `kind` distinguishes a mechanical citation failure from a model's judgement about
    support (plan 5.5), so a client can render the two differently — one is a fact about
    the draft, the other is an opinion about it.
    """

    kind: str
    severity: str
    detail: str
    claim: str = ""
    source_ids: list[str] = Field(default_factory=list)


class ReviewOut(BaseModel):
    """One reviewer verdict, per round (plan 5.6)."""

    round: int
    verdict: str
    reviewer_agent: str
    feedback: list[str] = Field(default_factory=list)
    created_at: datetime


class DraftPreviewOut(BaseModel):
    """The parked draft's size, excerpt, and round."""

    characters: int
    words: int
    excerpt: str
    round: int


class ApprovalOut(BaseModel):
    """A person's decision at the human gate (plan 5.8)."""

    actor: str
    decision: str
    note: str
    round: int
    created_at: datetime
    #: SHA-256 of the draft markdown at the time approval was requested.
    draft_hash: str | None = None
    #: Size and excerpt of the draft, captured when the approval was requested.
    draft_preview: DraftPreviewOut | None = None


class ApprovalIn(BaseModel):
    """The decision itself. The note is required for `revise` and `reject`."""

    decision: Literal["approve", "revise", "reject"]
    note: str = Field(default="", max_length=4000)
    #: Optional: SHA-256 of the draft the client is approving, for revision rebase safety.
    revision_draft_hash: str | None = Field(default=None, max_length=128)


class ApprovalResultOut(BaseModel):
    run: RunSummaryOut
    #: True once the approval row is committed. The graph may still be catching up: an
    #: approval finishes synchronously, a revision runs as a background task.
    recorded: bool


class RunDetailOut(RunSummaryOut):
    plan_json: dict[str, Any] | None
    final_output: str | None
    steps: list[StepOut]
    sources: list[SourceOut]
    #: Findings still open when the run finished. Non-empty with status `completed`
    #: would be a contradiction, which is why `completed_with_findings` exists.
    findings: list[FindingOut] = Field(default_factory=list)
    #: Every verdict this run received, in round order.
    reviews: list[ReviewOut] = Field(default_factory=list)
    #: The human decision, if this run reached the gate. Empty while it is still waiting.
    approvals: list[ApprovalOut] = Field(default_factory=list)
    #: What a reviewer looking at the parked draft would be deciding on, so the page can
    #: show it without a second request.
    awaiting_approval: bool = False
    #: SHA-256 of the current draft markdown, set when the run is paused for approval.
    draft_hash: str | None = None
    #: Size and excerpt of the parked draft, so the approval card can show what the hash
    #: names without fetching the deliverable twice.
    draft_preview: DraftPreviewOut | None = None

    #: Run-level warnings plus every step's, deduplicated. Engine warnings (a skipped
    #: branch, a refused extra revision) belong to no step, so the client cannot assemble
    #: this list without the server's help.
    warnings: list[str] = Field(default_factory=list)


class EventOut(BaseModel):
    """One event in the same shape the stream delivers it.

    Deliberately *not* `from_attributes` over the ORM row: the wire shape must match
    `app.workflows.events.serialize()` exactly, or a client reading replay JSON and a
    client reading frames need two adapters — and the one that was never tested is the
    one that breaks. `type`/`data` here, not `event_type`/`metadata_json`.
    """

    #: BIGSERIAL: ordered, and doubles as the SSE `Last-Event-ID`.
    id: int
    type: str
    message: str | None
    step_id: uuid.UUID | None
    created_at: datetime
    data: dict[str, Any]


class RunHistoryItem(RunSummaryOut):
    """A run as it appears in the history list (plan 9.6)."""

    workflow_title: str
    #: From the run's first step, so the list can show which model ran it, and whether
    #: fallback happened, without a request per row.
    provider_type: str | None = None
    model_name: str | None = None


class RunHistoryOut(BaseModel):
    items: list[RunHistoryItem]
    next_cursor: str | None = None


class RunStartOut(BaseModel):
    run: RunSummaryOut
    #: False when the request replayed an idempotency key and returned the run that
    #: already existed, instead of starting a second one.
    created: bool


RunMode = Literal["auto", "chat", "research", "deep"]


class RunStartRequest(BaseModel):
    #: A revision trigger belongs to Phase 5, where a run is created from reviewer notes.
    trigger: str = Field(default="initial", pattern="^(initial|rerun|retry)$")
    budgets: dict[str, int] | None = None
    #: The next turn in an existing conversation. Omitted on the first run, where the
    #: workflow objective is the request. The engine composes the prior turn into the
    #: objective it hands to the agents, but this raw text is what the chat displays.
    message: str | None = Field(default=None, max_length=8000)
    #: Explicit execution mode: auto lets the orchestrator decide whether web search is
    #: needed; chat skips search entirely; research runs fast search+write+fact_check;
    #: deep forces the full verified pipeline.
    mode: RunMode = "auto"
    #: Optional skill slug (built-in or user-created) whose SKILL.md playbook guides this run.
    skill_slug: str | None = Field(default=None, max_length=64)

    @field_validator("message")
    @classmethod
    def _message_or_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class CancelOut(BaseModel):
    run: RunSummaryOut
    #: Cancellation is a request the engine observes at the next node boundary, so this
    #: is the state at request time, not a promise about the final state (plan 11.3).
    cancellation_requested: bool


__all__ = [
    "CancelOut",
    "EventOut",
    "RUN_STATUSES",
    "RunDetailOut",
    "RunHistoryItem",
    "RunHistoryOut",
    "RunMode",
    "RunStartOut",
    "RunStartRequest",
    "RunStatus",
    "RunSummaryOut",
    "SourceOut",
    "StepOut",
    "WorkflowCreate",
    "WorkflowDetailOut",
    "WorkflowListOut",
    "WorkflowOut",
]
