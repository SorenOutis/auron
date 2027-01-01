"""Seeded administrator account.

Public registration creates ``student`` accounts only. The initial administrator
account is created from configuration on startup, and its password hash is kept in
sync with the environment so rotating the password is a config change plus a restart.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import Settings
from app.db.models import User

logger = logging.getLogger(__name__)


async def ensure_seed_user(session: AsyncSession, settings: Settings) -> User | None:
    if not settings.auron_admin_password_hash:
        logger.warning(
            "AURON_ADMIN_PASSWORD_HASH is not set; no admin account was seeded. "
            "Generate one with: python -c \"from argon2 import PasswordHasher; "
            "print(PasswordHasher().hash('your-password'))\""
        )
        return None

    admin_email = settings.auron_admin_email.lower().strip()
    result = await session.execute(select(User).where(User.email == admin_email).limit(1))
    existing = result.scalar_one_or_none()
    if existing is None:
        fallback = await session.execute(select(User).order_by(User.created_at).limit(1))
        existing = fallback.scalar_one_or_none()

    if existing is not None:
        changed = False
        if existing.password_hash != settings.auron_admin_password_hash:
            existing.password_hash = settings.auron_admin_password_hash
            changed = True
        if existing.role != "admin":
            existing.role = "admin"
            changed = True
        if existing.status != "active":
            existing.status = "active"
            changed = True
        if existing.email_verified_at is None:
            existing.email_verified_at = datetime.now(UTC)
            changed = True
        if changed:
            await session.commit()
            logger.info("Seeded admin account synced from configuration")
        return existing

    user = User(
        name=settings.auron_admin_name,
        email=admin_email,
        password_hash=settings.auron_admin_password_hash,
        role="admin",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    logger.info("Seeded admin account created for %s", user.email)
    return user
