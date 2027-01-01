"""Student registration, email verification, password reset, and audit helpers."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuronError, ErrorCode, ForbiddenError, ValidationError
from app.core.security import hash_password
from app.core.settings import Settings
from app.db.models import AuditEvent, AuthToken, User
from app.services.email import EmailMessage, EmailSender, default_email_sender
from app.services.users import get_user_by_email


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _new_raw_token() -> str:
    return secrets.token_urlsafe(32)


async def record_audit_event(
    session: AsyncSession,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=metadata or {},
    )
    session.add(event)
    return event


async def _issue_token(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    purpose: str,
    ttl_hours: int,
) -> str:
    raw = _new_raw_token()
    token = AuthToken(
        user_id=user_id,
        purpose=purpose,
        token_hash=hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
    )
    session.add(token)
    return raw


async def _consume_token(
    session: AsyncSession,
    *,
    raw_token: str,
    purpose: str,
) -> tuple[AuthToken, User]:
    token_hash = hash_token(raw_token.strip())
    result = await session.execute(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.purpose == purpose,
        )
    )
    record = result.scalar_one_or_none()
    if record is None or record.used_at is not None:
        raise ValidationError("Token is invalid or has already been used.")

    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        raise ValidationError("Token has expired. Please request a new one.")

    user = await session.get(User, record.user_id)
    if user is None:
        raise ValidationError("Token refers to an unknown account.")

    record.used_at = datetime.now(UTC)
    return record, user


async def register_student(
    session: AsyncSession,
    *,
    name: str,
    email: str,
    password: str,
    settings: Settings,
    email_sender: EmailSender | None = None,
) -> tuple[User, str | None]:
    if not settings.registration_enabled:
        raise ForbiddenError("Public registration is currently disabled.")

    normalized_email = email.lower().strip()
    existing = await get_user_by_email(session, normalized_email)
    if existing is not None:
        raise AuronError(
            ErrorCode.CONFLICT,
            "An account with this email already exists.",
            status_code=409,
        )

    now = datetime.now(UTC)
    needs_verification = settings.require_email_verification
    user = User(
        name=name.strip(),
        email=normalized_email,
        password_hash=hash_password(password),
        role="student",
        status="pending_verification" if needs_verification else "active",
        email_verified_at=None if needs_verification else now,
        token_version=0,
    )
    session.add(user)
    await session.flush()

    raw_token: str | None = None
    if needs_verification:
        raw_token = await _issue_token(
            session,
            user_id=user.id,
            purpose="email_verification",
            ttl_hours=settings.verification_token_ttl_hours,
        )

    await record_audit_event(
        session,
        actor_id=user.id,
        action="user.registered",
        resource_type="user",
        resource_id=str(user.id),
        metadata={"role": "student", "requires_verification": needs_verification},
    )
    await session.commit()
    await session.refresh(user)

    if raw_token is not None:
        sender = email_sender or default_email_sender
        verify_url = f"{settings.public_base_url.rstrip('/')}/#/?verify={raw_token}"
        await sender.send(
            EmailMessage(
                to=user.email,
                subject="Verify your Auron account",
                text_body=f"Welcome to Auron. Verify your email address here: {verify_url}",
                purpose="email_verification",
            )
        )

    return user, raw_token


async def verify_email_token(session: AsyncSession, raw_token: str) -> User:
    _, user = await _consume_token(session, raw_token=raw_token, purpose="email_verification")
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
    if user.status == "pending_verification":
        user.status = "active"
    await record_audit_event(
        session,
        actor_id=user.id,
        action="user.email_verified",
        resource_type="user",
        resource_id=str(user.id),
    )
    await session.commit()
    await session.refresh(user)
    return user


async def resend_verification(
    session: AsyncSession,
    *,
    email: str,
    settings: Settings,
    email_sender: EmailSender | None = None,
) -> str | None:
    user = await get_user_by_email(session, email.lower().strip())
    if user is None or user.email_verified_at is not None or user.status == "suspended":
        return None

    raw_token = await _issue_token(
        session,
        user_id=user.id,
        purpose="email_verification",
        ttl_hours=settings.verification_token_ttl_hours,
    )
    await session.commit()

    sender = email_sender or default_email_sender
    verify_url = f"{settings.public_base_url.rstrip('/')}/#/?verify={raw_token}"
    await sender.send(
        EmailMessage(
            to=user.email,
            subject="Verify your Auron account",
            text_body=f"Verify your email address here: {verify_url}",
            purpose="email_verification",
        )
    )
    return raw_token


async def request_password_reset(
    session: AsyncSession,
    *,
    email: str,
    settings: Settings,
    email_sender: EmailSender | None = None,
) -> str | None:
    user = await get_user_by_email(session, email.lower().strip())
    if user is None or user.status == "suspended":
        return None

    raw_token = await _issue_token(
        session,
        user_id=user.id,
        purpose="password_reset",
        ttl_hours=settings.password_reset_token_ttl_hours,
    )
    await session.commit()

    sender = email_sender or default_email_sender
    reset_url = f"{settings.public_base_url.rstrip('/')}/#/?reset={raw_token}"
    await sender.send(
        EmailMessage(
            to=user.email,
            subject="Reset your Auron password",
            text_body=f"Reset your Auron password here: {reset_url}",
            purpose="password_reset",
        )
    )
    return raw_token


async def reset_password(
    session: AsyncSession,
    *,
    raw_token: str,
    new_password: str,
) -> User:
    _, user = await _consume_token(session, raw_token=raw_token, purpose="password_reset")
    user.password_hash = hash_password(new_password)
    # Invalidate every previously issued session cookie immediately.
    user.token_version = (user.token_version or 0) + 1
    await record_audit_event(
        session,
        actor_id=user.id,
        action="user.password_reset",
        resource_type="user",
        resource_id=str(user.id),
    )
    await session.commit()
    await session.refresh(user)
    return user
