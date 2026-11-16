"""Seeded single-user account (plan 6.6).

There is no registration endpoint. The account is created from configuration on
startup, and its password hash is kept in sync with the environment so rotating the
password is a config change plus a restart rather than a database edit.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import Settings
from app.db.models import User

logger = logging.getLogger(__name__)


async def ensure_seed_user(session: AsyncSession, settings: Settings) -> User | None:
    if not settings.auron_admin_password_hash:
        logger.warning(
            "AURON_ADMIN_PASSWORD_HASH is not set; no account was seeded and login will fail. "
            "Generate one with: python -c \"from argon2 import PasswordHasher; "
            "print(PasswordHasher().hash('your-password'))\""
        )
        return None

    result = await session.execute(select(User).order_by(User.created_at).limit(1))
    existing = result.scalar_one_or_none()

    if existing is not None:
        if existing.password_hash != settings.auron_admin_password_hash:
            existing.password_hash = settings.auron_admin_password_hash
            await session.commit()
            logger.info("Seeded account password hash updated from configuration")
        return existing

    user = User(
        name=settings.auron_admin_name,
        email=settings.auron_admin_email.lower().strip(),
        password_hash=settings.auron_admin_password_hash,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    logger.info("Seeded account created for %s", user.email)
    return user
