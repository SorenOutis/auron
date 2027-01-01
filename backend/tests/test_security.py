"""Password hashing and session tokens (plan 6.6)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Response

from app.core.security import (
    SESSION_COOKIE,
    clear_session_cookie,
    create_access_token,
    decode_access_token,
    decode_session_token,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.core.settings import Settings


def settings(**overrides) -> Settings:
    defaults = {"_env_file": None, "auron_jwt_secret": "test-jwt-secret-long-enough-for-hs256"}
    defaults.update(overrides)
    return Settings(**defaults)


def test_password_hash_round_trip():
    hashed = hash_password("correct horse battery staple")

    assert hashed.startswith("$argon2")
    assert verify_password(hashed, "correct horse battery staple") is True
    assert verify_password(hashed, "wrong password") is False


def test_verification_of_malformed_hash_is_a_failed_login_not_a_crash():
    assert verify_password("not-a-hash", "anything") is False
    assert verify_password("", "anything") is False


def test_token_round_trip_yields_the_user_id():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, settings())

    assert decode_access_token(token, settings()) == user_id


def test_session_token_carries_token_version():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, settings(), token_version=3)

    assert decode_session_token(token, settings()) == (user_id, 3)


def test_expired_token_is_rejected():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, settings(), now=datetime.now(UTC) - timedelta(days=2))

    assert decode_access_token(token, settings()) is None


def test_token_signed_with_another_secret_is_rejected():
    secret_a = "secret-a-long-enough-for-hs256-signing"
    secret_b = "secret-b-long-enough-for-hs256-signing"
    token = create_access_token(uuid.uuid4(), settings(auron_jwt_secret=secret_a))

    assert decode_access_token(token, settings(auron_jwt_secret=secret_b)) is None


def test_tampered_token_is_rejected():
    token = create_access_token(uuid.uuid4(), settings())
    head, _, tail = token.rpartition(".")

    assert decode_access_token(f"{head}.{tail[:-2]}xx", settings()) is None
    assert decode_access_token("garbage", settings()) is None


def test_session_cookie_is_httponly_and_not_secure_in_development():
    response = Response()
    set_session_cookie(response, "token-value", settings())

    header = response.headers["set-cookie"]
    assert f"{SESSION_COOKIE}=token-value" in header
    assert "HttpOnly" in header
    assert "SameSite=lax" in header
    assert "Secure" not in header


def test_session_cookie_is_secure_in_production():
    response = Response()
    set_session_cookie(response, "token-value", settings(auron_env="production"))

    assert "Secure" in response.headers["set-cookie"]


def test_logout_expires_the_cookie():
    response = Response()
    clear_session_cookie(response, settings())

    header = response.headers["set-cookie"]
    assert "Max-Age=0" in header or "max-age=0" in header
