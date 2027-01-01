"""Fixtures for tests that need a real PostgreSQL (plan 14.3).

Everything runs inside one outer transaction that is rolled back afterwards, so tests
can create providers freely without leaving rows behind in a developer's database or
requiring a second database in CI.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from workflow_stack import Stack, stack_lifecycle

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.core.settings import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.main import create_app


async def _database_reachable() -> bool:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        await engine.dispose()


@pytest.fixture
async def live_engine():
    if not await _database_reachable():
        pytest.skip("no PostgreSQL reachable at DATABASE_URL")
    engine = create_async_engine(get_settings().database_url)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def db_session(live_engine) -> AsyncIterator[AsyncSession]:
    """Session joined to an outer transaction that is always rolled back."""
    async with live_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest.fixture
async def user(db_session: AsyncSession) -> User:
    account = User(
        id=uuid.uuid4(),
        name="Test Owner",
        email=f"owner-{uuid.uuid4().hex[:8]}@auron.local",
        password_hash=hash_password("not-used-by-these-tests"),
        role="admin",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add(account)
    await db_session.flush()
    return account


@pytest.fixture
async def student_user(db_session: AsyncSession) -> User:
    account = User(
        id=uuid.uuid4(),
        name="Test Student",
        email=f"student-{uuid.uuid4().hex[:8]}@auron.local",
        password_hash=hash_password("not-used-by-these-tests"),
        role="student",
        status="pending_verification",
        email_verified_at=None,
    )
    db_session.add(account)
    await db_session.flush()
    return account


@pytest.fixture
async def other_user(db_session: AsyncSession) -> User:
    account = User(
        id=uuid.uuid4(),
        name="Someone Else",
        email=f"other-{uuid.uuid4().hex[:8]}@auron.local",
        password_hash=hash_password("not-used-by-these-tests"),
        role="admin",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add(account)
    await db_session.flush()
    return account


@pytest.fixture
def settings_obj() -> Settings:
    from cryptography.fernet import Fernet

    return Settings(
        _env_file=None,
        auron_jwt_secret="integration-jwt-secret-long-enough-for-hs256",
        auron_secret_key=Fernet.generate_key().decode(),
    )


@pytest.fixture
async def client(
    db_session: AsyncSession, user: User, settings_obj: Settings
) -> AsyncIterator[AsyncClient]:
    from app.api.routes import auth as auth_route
    from app.api.routes import providers as providers_route

    auth_route.login_limiter.reset()
    providers_route.test_limiter.reset()

    app = create_app(settings_obj, seed=False)
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_settings] = lambda: settings_obj
    app.dependency_overrides[get_current_user] = lambda: user

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


@pytest.fixture
async def stack() -> AsyncIterator[Stack]:
    """A committed account, two providers, and fake factories (see `workflow_stack`).

    Defined here rather than in one test module because the workflow, event, export, and
    history suites all drive runs through the same stack.
    """
    async with stack_lifecycle() as value:
        yield value
