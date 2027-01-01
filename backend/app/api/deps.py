"""Shared FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, UnauthenticatedError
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
    """Resolve the session cookie to an active user, or fail with a stable error code."""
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

    if getattr(user, "status", "active") == "suspended":
        raise ForbiddenError("Your account has been suspended.")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    if getattr(user, "role", "student") != "admin":
        raise ForbiddenError("Administrator access required.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


async def require_verified_user(user: CurrentUser, settings: AppSettings) -> User:
    if (
        settings.require_email_verification
        and getattr(user, "role", "student") != "admin"
        and getattr(user, "email_verified_at", None) is None
    ):
        raise ForbiddenError("Please verify your email address before running AI workflows.")
    return user


VerifiedUser = Annotated[User, Depends(require_verified_user)]
