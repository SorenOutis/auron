"""User lookups. Kept out of the route so tests can override the session, not the HTTP layer."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == email.lower().strip()))
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: object) -> User | None:
    return await session.get(User, user_id)
