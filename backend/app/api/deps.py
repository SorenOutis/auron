"""Shared FastAPI dependencies.

Dependencies are exposed as ``Annotated`` aliases rather than ``Depends(...)`` defaults:
the alias form is FastAPI's current recommendation, keeps signatures free of function
calls in defaults, and makes the dependency graph readable at the call site.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import UnauthenticatedError
from app.core.security import SESSION_COOKIE, decode_session_token
from app.core.settings import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.services.users import get_user_by_id

DbSession = Annotated[AsyncSession, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]


async def get_current_user(
    request: Request,
    session: DbSession,
    settings: AppSettings,
) -> User:
    """Resolve the session cookie to a user, or fail with a stable error code.

    Every user-scoped route depends on this, and every query still filters by
    `user_id`: the plan keeps ownership checks even though v1 has one account, so
    enabling multi-user later is not a security retrofit (plan 6.6).
    """
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise UnauthenticatedError("Authentication required")

    decoded = decode_session_token(token, settings)
    if decoded is None:
        raise UnauthenticatedError("Session is invalid or has expired")
    user_id, token_version = decoded

    user = await get_user_by_id(session, user_id)
    if user is None:
        raise UnauthenticatedError("Session refers to an unknown account")

    if token_version != (user.token_version or 0):
        raise UnauthenticatedError("Session has been revoked")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
