"""Schemas for built-in and custom user skills."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SkillMode = Literal["auto", "chat", "research", "deep"]
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class SkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = None
    slug: str
    name: str
    description: str
    default_mode: SkillMode = "auto"
    instructions: str
    is_enabled: bool = True
    is_builtin: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SkillCreate(BaseModel):
    slug: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=1, max_length=240)
    default_mode: SkillMode = "auto"
    instructions: str = Field(..., min_length=10, max_length=8000)
    is_enabled: bool = True

    @field_validator("slug")
    @classmethod
    def _valid_slug(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SLUG_RE.match(cleaned):
            raise ValueError("must contain lowercase letters, numbers, and single hyphens")
        return cleaned

    @field_validator("name", "description", "instructions")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned


class SkillUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, min_length=1, max_length=240)
    default_mode: SkillMode | None = None
    instructions: str | None = Field(default=None, min_length=10, max_length=8000)
    is_enabled: bool | None = None

    @field_validator("name", "description", "instructions")
    @classmethod
    def _not_blank_if_set(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned


class SkillListOut(BaseModel):
    items: list[SkillOut]
