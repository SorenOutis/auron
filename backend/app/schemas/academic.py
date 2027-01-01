"""Request/response schemas for academic discovery, library, matrix, and citations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ReadingStatus = Literal["unread", "reading", "reviewed", "excluded"]


class AcademicWorkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=1000)
    authors: list[str] = Field(default_factory=list, max_length=100)
    publication_year: int | None = Field(default=None, ge=1000, le=2100)
    venue: str | None = Field(default=None, max_length=400)
    doi: str | None = Field(default=None, max_length=255)
    abstract: str | None = Field(default=None, max_length=15000)
    publisher: str | None = Field(default=None, max_length=200)
    work_type: str | None = Field(default=None, max_length=80)
    is_open_access: bool = False
    landing_page_url: str | None = Field(default=None, max_length=1000)
    full_text_url: str | None = Field(default=None, max_length=1000)
    provenance: dict[str, str] = Field(default_factory=dict)


class AcademicWorkCandidateOut(BaseModel):
    title: str
    authors: list[str] = Field(default_factory=list)
    publication_year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    publisher: str | None = None
    work_type: str | None = None
    is_open_access: bool = False
    landing_page_url: str | None = None
    full_text_url: str | None = None
    provenance: dict[str, str] = Field(default_factory=dict)
    access_label: str


class AcademicSearchResponse(BaseModel):
    query: str
    items: list[AcademicWorkCandidateOut]
    providers_used: list[str]
    warnings: list[str] = Field(default_factory=list)


class AcademicWorkOut(BaseModel):
    id: uuid.UUID
    doi: str | None = None
    title: str
    authors: list[str] = Field(default_factory=list)
    publication_year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    publisher: str | None = None
    work_type: str | None = None
    is_open_access: bool = False
    landing_page_url: str | None = None
    full_text_url: str | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)
    access_label: str

    @classmethod
    def from_work(cls, work: Any) -> AcademicWorkOut:
        if work.is_open_access and work.full_text_url:
            access_label = "open_access"
        elif work.abstract:
            access_label = "abstract_only"
        else:
            access_label = "metadata_only"
        return cls(
            id=work.id,
            doi=work.normalized_doi,
            title=work.title,
            authors=list(work.authors_json or []),
            publication_year=work.publication_year,
            venue=work.venue,
            abstract=work.abstract,
            publisher=work.publisher,
            work_type=work.work_type,
            is_open_access=work.is_open_access,
            landing_page_url=work.landing_page_url,
            full_text_url=work.full_text_url,
            provenance=dict(work.provenance_json or {}),
            access_label=access_label,
        )


class LibrarySourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work: AcademicWorkInput
    reading_status: ReadingStatus = "unread"
    notes: str | None = Field(default=None, max_length=10000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class LibrarySourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reading_status: ReadingStatus | None = None
    notes: str | None = Field(default=None, max_length=10000)
    tags: list[str] | None = Field(default=None, max_length=20)


class LibrarySourceOut(BaseModel):
    id: uuid.UUID
    work: AcademicWorkOut
    reading_status: str
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)
    saved_at: datetime
    updated_at: datetime


class ProjectSourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_id: uuid.UUID | None = None
    work: AcademicWorkInput | None = None


class ProjectSourceOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    work: AcademicWorkOut
    saved_at: datetime


class MatrixEntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_id: uuid.UUID
    theme: str | None = Field(default=None, max_length=160)
    design: str | None = Field(default=None, max_length=4000)
    sample: str | None = Field(default=None, max_length=4000)
    variables: str | None = Field(default=None, max_length=4000)
    method: str | None = Field(default=None, max_length=4000)
    findings: str | None = Field(default=None, max_length=4000)
    limitations: str | None = Field(default=None, max_length=4000)
    relevance: str | None = Field(default=None, max_length=4000)
    evidence_excerpt: str | None = Field(default=None, max_length=4000)


class MatrixEntryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str | None = Field(default=None, max_length=160)
    design: str | None = Field(default=None, max_length=4000)
    sample: str | None = Field(default=None, max_length=4000)
    variables: str | None = Field(default=None, max_length=4000)
    method: str | None = Field(default=None, max_length=4000)
    findings: str | None = Field(default=None, max_length=4000)
    limitations: str | None = Field(default=None, max_length=4000)
    relevance: str | None = Field(default=None, max_length=4000)
    evidence_excerpt: str | None = Field(default=None, max_length=4000)


class MatrixEntryOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    work: AcademicWorkOut
    theme: str | None = None
    design: str | None = None
    sample: str | None = None
    variables: str | None = None
    method: str | None = None
    findings: str | None = None
    limitations: str | None = None
    relevance: str | None = None
    evidence_excerpt: str | None = None
    updated_at: datetime


class CitationEntryOut(BaseModel):
    work_id: uuid.UUID
    title: str
    apa7: str
    warnings: list[str] = Field(default_factory=list)
