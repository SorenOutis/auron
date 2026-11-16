"""Authentication routes (plan 11). No registration endpoint exists by design."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.core.errors import UnauthenticatedError
from app.core.security import (
    clear_session_cookie,
    create_access_token,
    set_session_cookie,
    verify_password,
)
from app.db.models import User
from app.schemas.auth import LoginRequest, UserOut
from app.services.users import get_user_by_email

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
async def login(
    payload: LoginRequest,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> User:
    user = await get_user_by_email(session, payload.email)

    # One message for both unknown-user and wrong-password: no account enumeration.
    if user is None or not verify_password(user.password_hash, payload.password):
        raise UnauthenticatedError("Invalid email or password")

    set_session_cookie(response, create_access_token(user.id, settings), settings)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(settings: AppSettings) -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, settings)
    return response


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
