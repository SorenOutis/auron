"""Request/response schemas for research documents, versions, and chunk search."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    content: str = Field(default="", max_length=500_000)
    note: str | None = Field(default=None, max_length=240)


class DocumentUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1, max_length=15_000_000)
    title: str | None = Field(default=None, max_length=240)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    kind: str
    mime_type: str | None = None
    original_filename: str | None = None
    byte_size: int
    status: str
    extraction_warning: str | None = None
    content_sha256: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentDetailOut(DocumentOut):
    current_content: str | None = None


class DocumentVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(max_length=500_000)
    note: str | None = Field(default=None, max_length=240)


class DocumentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    version_number: int
    content: str
    content_sha256: str
    note: str | None = None
    created_at: datetime


class DocumentChunkMatchOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    chunk_index: int
    page_number: int | None = None
    section_label: str | None = None
    content: str
    score: float
