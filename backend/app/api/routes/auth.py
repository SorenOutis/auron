"""Authentication routes: login, logout, student registration, verification, and reset."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.core.errors import ForbiddenError, UnauthenticatedError
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import (
    SESSION_COOKIE,
    clear_session_cookie,
    create_access_token,
    decode_session_token,
    set_session_cookie,
    verify_password,
)
from app.schemas.auth import (
    EmailOnlyRequest,
    LoginRequest,
    MessageResponse,
    PasswordResetRequest,
    RegisterRequest,
    UserOut,
    VerifyEmailRequest,
)
from app.services import auth as auth_service
from app.services.users import get_user_by_email, get_user_by_id

router = APIRouter(prefix="/api/auth", tags=["auth"])

#: In-memory and per-process limiters.
login_limiter = SlidingWindowLimiter(limit=10, window_s=60.0)
register_limiter = SlidingWindowLimiter(limit=5, window_s=60.0)
recovery_limiter = SlidingWindowLimiter(limit=5, window_s=60.0)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> UserOut:
    client_key = request.client.host if request.client else "unknown"
    register_limiter.check(client_key)

    user, _ = await auth_service.register_student(
        session,
        name=payload.name,
        email=payload.email,
        password=payload.password,
        settings=settings,
    )
    set_session_cookie(
        response,
        create_access_token(user.id, settings, token_version=user.token_version or 0),
        settings,
    )
    return UserOut.from_user(user)


@router.post("/verify-email", response_model=UserOut)
async def verify_email(
    payload: VerifyEmailRequest,
    session: DbSession,
) -> UserOut:
    user = await auth_service.verify_email_token(session, payload.token)
    return UserOut.from_user(user)


@router.post("/resend-verification", response_model=MessageResponse)
async def resend_verification(
    payload: EmailOnlyRequest,
    request: Request,
    session: DbSession,
    settings: AppSettings,
) -> MessageResponse:
    client_key = request.client.host if request.client else "unknown"
    recovery_limiter.check(client_key)
    await auth_service.resend_verification(
        session, email=payload.email, settings=settings
    )
    return MessageResponse(
        message="If an unverified account exists for that email, a verification link has been sent."
    )


@router.post("/password/forgot", response_model=MessageResponse)
async def forgot_password(
    payload: EmailOnlyRequest,
    request: Request,
    session: DbSession,
    settings: AppSettings,
) -> MessageResponse:
    client_key = request.client.host if request.client else "unknown"
    recovery_limiter.check(client_key)
    await auth_service.request_password_reset(
        session, email=payload.email, settings=settings
    )
    return MessageResponse(
        message="If an account exists for that email, a password reset link has been sent."
    )


@router.post("/password/reset", response_model=MessageResponse)
async def reset_password(
    payload: PasswordResetRequest,
    session: DbSession,
) -> MessageResponse:
    await auth_service.reset_password(
        session, raw_token=payload.token, new_password=payload.new_password
    )
    return MessageResponse(message="Password updated. Please sign in with your new password.")


@router.post("/login", response_model=UserOut)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> UserOut:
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

    if getattr(user, "status", "active") == "suspended":
        raise ForbiddenError("Your account has been suspended.")

    set_session_cookie(
        response,
        create_access_token(user.id, settings, token_version=user.token_version or 0),
        settings,
    )
    return UserOut.from_user(user)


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
async def me(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)
