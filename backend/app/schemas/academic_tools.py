"""Request/response schemas for Statistics Lab, Defense Practice, and Integrity checks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

StatsMethod = Literal["descriptive", "frequency", "crosstab", "correlation", "ttest_ind"]


class ColumnProfileOut(BaseModel):
    name: str
    inferred_type: Literal["numeric", "categorical"]
    missing_count: int
    non_missing_count: int
    unique_count: int


class DatasetPreviewOut(BaseModel):
    document_id: uuid.UUID
    title: str
    row_count: int
    column_count: int
    columns: list[ColumnProfileOut]
    preview_rows: list[dict[str, Any]]
    warnings: list[str] = Field(default_factory=list)


class StatisticsAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: StatsMethod
    columns: list[str] = Field(min_length=1, max_length=20)
    options: dict[str, Any] = Field(default_factory=dict)


class StatisticsAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID
    method: str
    columns_json: list[str]
    options_json: dict[str, Any]
    result_json: dict[str, Any]
    warnings_json: list[str]
    created_at: datetime


class DefenseSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID | None = None
    question_count: int = Field(default=5, ge=3, le=10)


class DefenseAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_index: int = Field(ge=0, le=20)
    answer: str = Field(min_length=1, max_length=8000)


class DefenseSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID | None = None
    status: str
    questions_json: list[dict[str, Any]]
    answers_json: list[dict[str, Any]]
    summary_json: dict[str, Any] | None = None
    disclaimer: str = (
        "Practice feedback only — not a prediction of a real defense panel decision or grade."
    )
    created_at: datetime
    updated_at: datetime


class IntegrityFindingOut(BaseModel):
    severity: Literal["high", "medium", "low"]
    category: str
    message: str
    remediation: str
    reference: str | None = None


class IntegrityReportOut(BaseModel):
    project_id: uuid.UUID
    document_id: uuid.UUID | None = None
    total_project_sources: int
    findings: list[IntegrityFindingOut]
    disclaimer: str = (
        "Transparent attribution and evidence check only — not a plagiarism or AI-text detector."
    )
