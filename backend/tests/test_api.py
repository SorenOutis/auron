"""HTTP layer: health and auth (plan 11).

The database session is replaced with a test double so these run without Postgres. The
behaviour under test is the API contract — cookie flags, error codes, status codes —
not SQLAlchemy.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.security import create_access_token, hash_password
from app.core.settings import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.main import create_app

PASSWORD = "hunter2-correct-horse"


class FakeResult:
    def __init__(self, value: object) -> None:
        self._value = value

    def scalar_one_or_none(self) -> object:
        return self._value

    def scalar(self) -> object:
        return self._value


class FakeSession:
    def __init__(self, user: User | None = None, fail_with: Exception | None = None) -> None:
        self.user = user
        self.fail_with = fail_with

    async def execute(self, statement: object) -> FakeResult:
        if self.fail_with is not None:
            raise self.fail_with
        return FakeResult(self.user)

    async def get(self, model: object, pk: object) -> User | None:
        if self.fail_with is not None:
            raise self.fail_with
        return self.user

    async def commit(self) -> None:
        return None

    async def refresh(self, instance: object) -> None:
        return None

    async def rollback(self) -> None:
        return None


def make_user() -> User:
    user = User(
        id=uuid.uuid4(),
        name="Administrator",
        email="admin@auron.local",
        password_hash=hash_password(PASSWORD),
        token_version=0,
    )
    return user


@pytest.fixture
def settings_obj() -> Settings:
    return Settings(
        _env_file=None,
        auron_jwt_secret="test-jwt-secret-long-enough-for-hs256",
        auron_secret_key=Fernet.generate_key().decode(),
        auron_admin_password_hash="unused-in-these-tests",
    )


@contextmanager
def client_for(session: FakeSession, settings_obj: Settings) -> Iterator[TestClient]:
    from app.api.routes import auth as auth_route

    auth_route.login_limiter.reset()
    app = create_app(settings_obj, seed=False)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_settings] = lambda: settings_obj
    with TestClient(app) as client:
        yield client


def test_health_reports_ok_when_the_database_answers():
    with client_for(FakeSession(make_user()), Settings(_env_file=None)) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["ok"] is True
    assert response.headers["X-Request-ID"]


def test_health_reports_degraded_without_raising():
    session = FakeSession(fail_with=RuntimeError("connection refused"))
    with client_for(session, Settings(_env_file=None)) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"]["ok"] is False
    assert "connection refused" in body["checks"]["database"]["detail"]


def test_health_reports_a_version():
    with client_for(FakeSession(), Settings(_env_file=None)) as client:
        assert client.get("/api/health").json()["version"] == "0.2.0"


def test_me_without_a_session_is_401_with_a_stable_error_code(settings_obj: Settings):
    with client_for(FakeSession(make_user()), settings_obj) as client:
        response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json()["error_code"] == "unauthenticated"


def test_me_with_a_token_for_an_unknown_user_is_401(settings_obj: Settings):
    token = create_access_token(uuid.uuid4(), settings_obj)
    with client_for(FakeSession(user=None), settings_obj) as client:
        client.cookies.set("auron_session", token)
        response = client.get("/api/auth/me")

    assert response.status_code == 401


def test_login_sets_an_httponly_cookie_and_authenticates_subsequent_requests(
    settings_obj: Settings,
):
    user = make_user()
    with client_for(FakeSession(user), settings_obj) as client:
        response = client.post(
            "/api/auth/login", json={"email": user.email, "password": PASSWORD}
        )

        assert response.status_code == 200
        assert response.json()["email"] == user.email
        cookie_header = response.headers["set-cookie"]
        assert "auron_session=" in cookie_header
        assert "HttpOnly" in cookie_header

        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["id"] == str(user.id)


def test_login_rejects_a_wrong_password_without_revealing_which_part_failed(
    settings_obj: Settings,
):
    user = make_user()
    with client_for(FakeSession(user), settings_obj) as client:
        response = client.post(
            "/api/auth/login", json={"email": user.email, "password": "wrong"}
        )

    assert response.status_code == 401
    assert response.json()["message"] == "Invalid email or password"


def test_login_for_an_unknown_email_returns_the_same_message(settings_obj: Settings):
    with client_for(FakeSession(user=None), settings_obj) as client:
        response = client.post(
            "/api/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
        )

    assert response.status_code == 401
    assert response.json()["message"] == "Invalid email or password"


def test_logout_clears_the_cookie(settings_obj: Settings):
    user = make_user()
    with client_for(FakeSession(user), settings_obj) as client:
        client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})

        response = client.post("/api/auth/logout")

        assert response.status_code == 204
        assert "auron_session=" in response.headers["set-cookie"]
        assert client.get("/api/auth/me").status_code == 401


def test_logout_revokes_previous_session_token(settings_obj: Settings):
    user = make_user()
    with client_for(FakeSession(user), settings_obj) as client:
        client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
        old_token = client.cookies.get("auron_session")
        assert old_token

        assert client.post("/api/auth/logout").status_code == 204
        assert user.token_version == 1

        # Replaying the pre-logout token must be rejected even though the JWT is unexpired.
        client.cookies.set("auron_session", old_token)
        replayed = client.get("/api/auth/me")
        assert replayed.status_code == 401
        assert replayed.json()["error_code"] == "unauthenticated"

        # A fresh login issues a token for the incremented version and succeeds.
        assert (
            client.post(
                "/api/auth/login", json={"email": user.email, "password": PASSWORD}
            ).status_code
            == 200
        )
        assert client.get("/api/auth/me").status_code == 200


def test_login_validation_errors_use_the_documented_shape(settings_obj: Settings):
    with client_for(FakeSession(make_user()), settings_obj) as client:
        response = client.post("/api/auth/login", json={"email": "a", "password": ""})

    assert response.status_code == 422
    assert response.json()["error_code"] == "validation_error"


def test_openapi_schema_is_published(settings_obj: Settings):
    with client_for(FakeSession(), settings_obj) as client:
        response = client.get("/api/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/health" in paths
    assert "/api/auth/login" in paths


def test_login_is_rate_limited(settings_obj: Settings):
    from app.api.routes import auth as auth_route

    user = make_user()
    with client_for(FakeSession(user), settings_obj) as client:
        for _ in range(auth_route.login_limiter.limit):
            resp = client.post(
                "/api/auth/login", json={"email": user.email, "password": "wrong"}
            )
            assert resp.status_code == 401

        blocked = client.post(
            "/api/auth/login", json={"email": user.email, "password": "wrong"}
        )

    assert blocked.status_code == 429
    assert blocked.json()["error_code"] == "rate_limited"


def test_stream_run_events_closes_session_before_streaming(
    settings_obj: Settings, monkeypatch: pytest.MonkeyPatch
):
    from types import SimpleNamespace

    from app.api.deps import get_current_user
    from app.api.routes import runs as runs_route

    class ClosingSession(FakeSession):
        def __init__(self) -> None:
            super().__init__()
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    session = ClosingSession()
    user = make_user()
    run_id = uuid.uuid4()
    seen: dict[str, bool] = {}

    async def fake_get_run(_session, _user_id, _run_id):
        return SimpleNamespace(id=_run_id)

    async def fake_event_stream(*args, **kwargs):
        seen["closed_before_stream"] = session.closed
        yield ": ok\n\n"

    monkeypatch.setattr(runs_route.service, "get_run", fake_get_run)
    monkeypatch.setattr(runs_route, "_event_stream", fake_event_stream)

    with client_for(session, settings_obj) as client:
        client.app.dependency_overrides[get_current_user] = lambda: user
        response = client.get(f"/api/runs/{run_id}/events")

    assert response.status_code == 200
    assert session.closed is True
    assert seen["closed_before_stream"] is True
