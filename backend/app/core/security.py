"""Password hashing and session tokens (plan 6.6).

Argon2 for passwords, HS256 JWT in an HttpOnly cookie. No registration endpoint exists,
so there is exactly one account, seeded from configuration.
"""

from __future__ import annotations

import secrets
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Response

from app.core.settings import Settings

SESSION_COOKIE = "auron_session"

_hasher = PasswordHasher()

# Computed once so unknown-email lookups spend the same Argon2 work as real ones.
_DUMMY_HASH: str = _hasher.hash("auron-timing-dummy-password")

# Development fallback only. Production is blocked from starting without an explicit
# AURON_JWT_SECRET by Settings.validate_for_startup().
_DEV_SECRET = secrets.token_urlsafe(48)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-time verification that treats a missing or malformed hash as a failed login."""
    if not password_hash:
        with suppress(VerificationError, InvalidHashError):
            _hasher.verify(_DUMMY_HASH, password)
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _signing_key(settings: Settings) -> str:
    return settings.auron_jwt_secret or _DEV_SECRET


def create_access_token(
    user_id: uuid.UUID,
    settings: Settings,
    *,
    token_version: int = 0,
    now: datetime | None = None,
) -> str:
    issued_at = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "iat": issued_at,
        "exp": issued_at + timedelta(hours=settings.auron_session_ttl_hours),
    }
    return jwt.encode(payload, _signing_key(settings), algorithm="HS256")


def decode_session_token(token: str, settings: Settings) -> tuple[uuid.UUID, int] | None:
    """Return `(user_id, token_version)`, or None for any invalid/expired token."""
    try:
        payload = jwt.decode(token, _signing_key(settings), algorithms=["HS256"])
        return uuid.UUID(payload["sub"]), int(payload.get("ver", 0))
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        return None


def decode_access_token(token: str, settings: Settings) -> uuid.UUID | None:
    """Return the user id, or None for any invalid, expired, or malformed token."""
    decoded = decode_session_token(token, settings)
    return decoded[0] if decoded is not None else None


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=settings.auron_session_ttl_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )
