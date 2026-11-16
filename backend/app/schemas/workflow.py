"""Workflow, run, step, and source schemas (plan 11)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.workflows.states import RUN_STATUSES, RunStatus


class WorkflowCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(
        min_length=10,
        max_length=8000,
        description="What the team of agents should produce. Be specific.",
    )
    instructions: str | None = Field(default=None, max_length=8000)
    primary_provider_id: uuid.UUID | None = None
    fallback_provider_id: uuid.UUID | None = None
    #: Per-workflow budget overrides. Values are captured into the run at start, so
    #: changing settings later cannot retroactively alter a finished run (plan 5.7).
    budgets: dict[str, int] | None = None


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    objective: str
    instructions: str | None
    status: str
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


class RunDetailOut(RunSummaryOut):
    plan_json: dict[str, Any] | None
    final_output: str | None
    steps: list[StepOut]
    sources: list[SourceOut]


class RunStartOut(BaseModel):
    run: RunSummaryOut
    #: False when the request replayed an idempotency key and returned the run that
    #: already existed, instead of starting a second one.
    created: bool


class RunStartRequest(BaseModel):
    #: A revision trigger belongs to Phase 5, where a run is created from reviewer notes.
    trigger: str = Field(default="initial", pattern="^(initial|rerun|retry)$")
    budgets: dict[str, int] | None = None


class CancelOut(BaseModel):
    run: RunSummaryOut
    #: Cancellation is a request the engine observes at the next node boundary, so this
    #: is the state at request time, not a promise about the final state (plan 11.3).
    cancellation_requested: bool


__all__ = [
    "CancelOut",
    "RUN_STATUSES",
    "RunDetailOut",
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
