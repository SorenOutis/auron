"""Evaluation report payloads (plan Phase 6).

The shapes here are deliberately loose where the scorer is free to change — `aggregate` and
`results` pass through as stored JSON — and strict about identity and time, because those
are what a listing and a comparison depend on.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvalReportSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    suite: str
    model_name: str | None
    provider_type: str | None
    created_at: datetime
    #: The suite-level numbers, so a list can be rendered without fetching every report.
    aggregate: dict[str, Any] = Field(default_factory=dict)


class EvalReportOut(EvalReportSummaryOut):
    results: list[dict[str, Any]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class EvalReportListOut(BaseModel):
    items: list[EvalReportSummaryOut]
    total: int


def to_summary(row) -> EvalReportSummaryOut:
    return EvalReportSummaryOut(
        id=row.id,
        label=row.label,
        suite=row.suite,
        model_name=row.model_name,
        provider_type=row.provider_type,
        created_at=row.created_at,
        aggregate=row.aggregate_json or {},
    )


def to_report(row) -> EvalReportOut:
    return EvalReportOut(
        **to_summary(row).model_dump(),
        results=list(row.results_json or []),
        notes=list(row.notes_json or []),
    )


__all__ = [
    "EvalReportListOut",
    "EvalReportOut",
    "EvalReportSummaryOut",
    "to_report",
    "to_summary",
]
