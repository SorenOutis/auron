"""Live-PostgreSQL integration tests for Phase 1 student identity & admin controls."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.settings import Settings
from app.db.models import AuditEvent, AuthToken, ProviderConfig, User
from app.services import auth as auth_service
from app.services.email import EmailMessage
from app.services.workflows import _enabled_providers

pytestmark = pytest.mark.integration


class _CaptureEmailSender:
    def __init__(self) -> None:
        self.messages: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> None:
        self.messages.append(message)


async def test_student_registration_verification_and_reset_flow(
    db_session: AsyncSession, settings_obj: Settings
) -> None:
    sender = _CaptureEmailSender()
    email = f"new-student-{uuid.uuid4().hex[:8]}@example.edu"

    user, verify_token = await auth_service.register_student(
        db_session,
        name="New Student",
        email=f"  {email.upper()}  ",
        password="strong-password-123",
        settings=settings_obj,
        email_sender=sender,
    )
    assert user.email == email
    assert user.role == "student"
    assert user.status == "pending_verification"
    assert user.email_verified_at is None
    assert verify_token is not None
    assert len(sender.messages) == 1

    # Raw token must never be stored in the DB — only its SHA-256 hash.
    token_row = (
        await db_session.execute(select(AuthToken).where(AuthToken.user_id == user.id))
    ).scalar_one()
    assert token_row.token_hash != verify_token
    assert token_row.token_hash == auth_service.hash_token(verify_token)

    verified = await auth_service.verify_email_token(db_session, verify_token)
    assert verified.status == "active"
    assert verified.email_verified_at is not None

    # Password reset bumps token_version to revoke previously issued sessions.
    previous_version = verified.token_version
    reset_token = await auth_service.request_password_reset(
        db_session,
        email=email,
        settings=settings_obj,
        email_sender=sender,
    )
    assert reset_token is not None
    reset_user = await auth_service.reset_password(
        db_session,
        raw_token=reset_token,
        new_password="new-strong-password-456",
    )
    assert reset_user.token_version == previous_version + 1


async def test_student_cannot_access_providers_or_admin_routes(
    client: AsyncClient, student_user: User
) -> None:
    transport = client._transport
    app = transport.app  # type: ignore[attr-defined]
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: student_user
    try:
        res_providers = await client.get("/api/providers")
        assert res_providers.status_code == 403

        res_admin_overview = await client.get("/api/admin/overview")
        assert res_admin_overview.status_code == 403

        res_admin_users = await client.get("/api/admin/users")
        assert res_admin_users.status_code == 403
    finally:
        if previous is not None:
            app.dependency_overrides[get_current_user] = previous


async def test_admin_can_list_users_and_suspend_with_audit_event(
    client: AsyncClient, db_session: AsyncSession, student_user: User
) -> None:
    ov = await client.get("/api/admin/overview")
    assert ov.status_code == 200
    assert ov.json()["total_users"] >= 2

    res = await client.patch(
        f"/api/admin/users/{student_user.id}/status",
        json={"status": "suspended", "reason": "policy test"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "suspended"

    audit = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "admin.user_status_changed",
                AuditEvent.resource_id == str(student_user.id),
            )
        )
    ).scalar_one_or_none()
    assert audit is not None
    assert audit.metadata_json["new_status"] == "suspended"


async def test_student_uses_platform_admin_provider_fallback(
    db_session: AsyncSession, user: User, student_user: User
) -> None:
    admin_provider = ProviderConfig(
        user_id=user.id,
        provider_type="openai",
        display_name="Platform Default",
        base_url="https://api.example.invalid/v1",
        model_name="platform-model",
        is_enabled=True,
        is_default=True,
    )
    db_session.add(admin_provider)
    await db_session.flush()

    resolved = await _enabled_providers(db_session, student_user.id)
    assert any(p.id == admin_provider.id for p in resolved)
