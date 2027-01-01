"""Authentication routes (plan 11). No registration endpoint exists by design."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.core.errors import UnauthenticatedError
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import (
    SESSION_COOKIE,
    clear_session_cookie,
    create_access_token,
    decode_session_token,
    set_session_cookie,
    verify_password,
)
from app.db.models import User
from app.schemas.auth import LoginRequest, UserOut
from app.services.users import get_user_by_email, get_user_by_id

router = APIRouter(prefix="/api/auth", tags=["auth"])

#: In-memory and per-process, like the provider-test and workflow-start limiters.
login_limiter = SlidingWindowLimiter(limit=10, window_s=60.0)


@router.post("/login", response_model=UserOut)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> User:
    client_key = request.client.host if request.client else "unknown"
    login_limiter.check(client_key)

    user = await get_user_by_email(session, payload.email)

    # Always run Argon2 verification so unknown emails and wrong passwords take the same
    # time, and return one message for both: no account enumeration.
    password_ok = verify_password(
        user.password_hash if user is not None else None, payload.password
    )
    if user is None or not password_ok:
        raise UnauthenticatedError("Invalid email or password")

    set_session_cookie(
        response,
        create_access_token(user.id, settings, token_version=user.token_version or 0),
        settings,
    )
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    session: DbSession,
    settings: AppSettings,
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        decoded = decode_session_token(token, settings)
        if decoded is not None:
            user_id, token_version = decoded
            user = await get_user_by_id(session, user_id)
            if user is not None and token_version == (user.token_version or 0):
                user.token_version = (user.token_version or 0) + 1
                await session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, settings)
    return response


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
