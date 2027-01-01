"""Request/response schemas for auth, student profile, and admin endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    """Public student registration payload. ``extra='forbid'`` blocks role/status smuggling."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=10, max_length=200)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class EmailOnlyRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class PasswordResetRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=10, max_length=200)


class MessageResponse(BaseModel):
    message: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    role: str = "student"
    status: str = "active"
    email_verified: bool = False

    @classmethod
    def from_user(cls, user: Any) -> UserOut:
        return cls(
            id=user.id,
            name=user.name,
            email=user.email,
            role=getattr(user, "role", None) or "student",
            status=getattr(user, "status", None) or "active",
            email_verified=getattr(user, "email_verified_at", None) is not None,
        )


class StudentProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    academic_level: str | None = None
    discipline: str | None = None
    preferred_language: str | None = None
    research_experience: str | None = None
    updated_at: datetime | None = None


class StudentProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    academic_level: str | None = Field(default=None, max_length=60)
    discipline: str | None = Field(default=None, max_length=120)
    preferred_language: str | None = Field(default=None, max_length=40)
    research_experience: str | None = Field(default=None, max_length=40)


class AdminOverviewOut(BaseModel):
    total_users: int
    active_users: int
    pending_verification_users: int
    suspended_users: int
    total_workflows: int
    total_runs: int
    total_providers: int
    total_tokens_used: int


class AdminUserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str
    status: str
    email_verified: bool
    created_at: datetime

    @classmethod
    def from_user(cls, user: Any) -> AdminUserOut:
        return cls(
            id=user.id,
            name=user.name,
            email=user.email,
            role=user.role,
            status=user.status,
            email_verified=user.email_verified_at is not None,
            created_at=user.created_at,
        )


class AdminUserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "suspended"]
    reason: str | None = Field(default=None, max_length=300)


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_id: uuid.UUID | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
