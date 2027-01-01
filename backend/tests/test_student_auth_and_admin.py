"""Tests for Phase 1 student identity, verification, reset, roles, and admin guards."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.api.deps import require_admin, require_verified_user
from app.core.errors import ForbiddenError
from app.core.settings import Settings
from app.db.models import User
from app.schemas.auth import AdminUserStatusUpdate, RegisterRequest, UserOut
from app.services.auth import hash_token


def _make_user(
    *,
    role: str = "student",
    status: str = "active",
    verified: bool = True,
) -> User:
    return User(
        id=uuid.uuid4(),
        name="Alice Student",
        email="alice@example.edu",
        password_hash="hashed",
        role=role,
        status=status,
        email_verified_at=datetime.now(UTC) if verified else None,
        token_version=0,
    )


def test_register_request_forbids_role_or_status_smuggling() -> None:
    req = RegisterRequest(
        name="Alice",
        email="alice@example.edu",
        password="secure-password-123",
    )
    assert req.email == "alice@example.edu"

    with pytest.raises(PydanticValidationError):
        RegisterRequest(
            name="Mallory",
            email="mallory@example.edu",
            password="secure-password-123",
            role="admin",  # type: ignore[call-arg]
        )

    with pytest.raises(PydanticValidationError):
        RegisterRequest(
            name="Mallory",
            email="mallory@example.edu",
            password="secure-password-123",
            status="active",  # type: ignore[call-arg]
        )

    with pytest.raises(PydanticValidationError):
        RegisterRequest(
            name="Short",
            email="short@example.edu",
            password="short",
        )


def test_user_out_exposes_role_status_and_verification_flag() -> None:
    unverified = _make_user(role="student", status="pending_verification", verified=False)
    out = UserOut.from_user(unverified)
    assert out.role == "student"
    assert out.status == "pending_verification"
    assert out.email_verified is False

    admin = _make_user(role="admin", status="active", verified=True)
    admin_out = UserOut.from_user(admin)
    assert admin_out.role == "admin"
    assert admin_out.email_verified is True


def test_admin_status_update_rejects_invalid_status() -> None:
    ok = AdminUserStatusUpdate(status="suspended", reason="Abuse")
    assert ok.status == "suspended"
    with pytest.raises(PydanticValidationError):
        AdminUserStatusUpdate(status="deleted")  # type: ignore[arg-type]


def test_hash_token_is_deterministic_sha256_hex() -> None:
    digest = hash_token("secret-token-123")
    assert len(digest) == 64
    assert digest == hash_token("secret-token-123")
    assert digest != hash_token("different-token")


async def test_require_admin_blocks_students_and_allows_admins() -> None:
    student = _make_user(role="student", verified=True)
    admin = _make_user(role="admin", verified=True)

    with pytest.raises(ForbiddenError):
        await require_admin(student)

    assert await require_admin(admin) is admin


async def test_require_verified_user_blocks_unverified_student() -> None:
    settings = Settings(_env_file=None, require_email_verification=True)
    unverified_student = _make_user(role="student", status="pending_verification", verified=False)
    verified_student = _make_user(role="student", status="active", verified=True)
    unverified_admin = _make_user(role="admin", status="active", verified=False)

    with pytest.raises(ForbiddenError):
        await require_verified_user(unverified_student, settings)

    assert await require_verified_user(verified_student, settings) is verified_student
    assert await require_verified_user(unverified_admin, settings) is unverified_admin

    # When verification is disabled by deployment config, unverified students pass.
    relaxed = Settings(_env_file=None, require_email_verification=False)
    assert await require_verified_user(unverified_student, relaxed) is unverified_student
