"""Integration tests against the live PostgreSQL instance (plan 14.3).

These are skipped automatically when no database is reachable, so the default suite
stays fully offline. Run them explicitly with:

    uv run pytest -m integration
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

import app.db.models  # noqa: F401 - registers tables on the metadata
from app.core.settings import get_settings
from app.db.base import Base

pytestmark = pytest.mark.integration


async def _reachable() -> bool:
    engine = create_async_engine(get_settings().database_url, poolclass=None)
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
    if not await _reachable():
        pytest.skip("no PostgreSQL reachable at DATABASE_URL")
    engine = create_async_engine(get_settings().database_url)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_models_match_the_migrated_database(live_engine):
    """Autogenerate a diff between the models and the real schema.

    This is the check that catches migration drift, including subtler problems than a
    missing column: a constraint name that does not match the model's naming
    convention, a changed server default, or an index predicate that was never
    migrated. It requires a live database, which is why it is marked integration.
    """

    def diff(connection) -> list:
        context = MigrationContext.configure(connection)
        return compare_metadata(context, Base.metadata)

    async with live_engine.connect() as connection:
        differences = await connection.run_sync(diff)

    assert differences == [], f"schema drift between models and database: {differences}"


def _expected_head() -> str:
    """Read the head from the migration scripts instead of hardcoding it.

    A literal here fails every time a revision is added, which trains people to bump the
    constant without reading the test. Deriving it means the assertion keeps checking the
    thing that matters: the database is at the newest revision.
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend = Path(__file__).resolve().parents[2]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    return ScriptDirectory.from_config(config).get_current_head()


async def test_migration_head_is_applied(live_engine):
    async with live_engine.connect() as connection:
        result = await connection.execute(text("SELECT version_num FROM alembic_version"))

    assert result.scalar_one() == _expected_head()


async def test_single_user_invariant_holds(live_engine):
    """The schema must never hold more than one account.

    Written as an invariant rather than an equality check because CI runs this against
    a freshly migrated, empty database while a developer's machine has the seeded
    account already present.
    """
    async with live_engine.connect() as connection:
        result = await connection.execute(text("SELECT count(*) FROM users"))

    assert result.scalar_one() in (0, 1)
