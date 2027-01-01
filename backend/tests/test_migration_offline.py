"""The migration chain must produce valid PostgreSQL DDL with no database present.

This runs Alembic in offline mode (`upgrade head --sql`), which compiles the whole
chain against the PostgreSQL dialect. It is the cheapest possible guard against a model
change that was never migrated.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def run_alembic_offline() -> str:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, f"alembic failed:\n{result.stderr}"
    return result.stdout


def test_offline_migration_renders_expected_ddl():
    sql = run_alembic_offline()

    assert "CREATE TABLE users" in sql
    assert "CREATE TABLE provider_configs" in sql
    assert "ck_provider_configs_provider_type_valid" in sql
    assert "uq_provider_configs_default_per_user" in sql
    assert "WHERE is_default" in sql
    assert "ON DELETE CASCADE" in sql
    # 0009 resolves pre-existing duplicate live runs before adding the unique index.
    assert "CREATE TEMP TABLE _auron_duplicate_active_workflows" in sql
    assert "Superseded by a newer run during the one-active-run migration." in sql
    # 0010 adds token_version for server-side logout revocation.
    assert "token_version" in sql


def test_constraint_names_are_not_double_prefixed():
    """Alembic applies the metadata naming convention to op.create_table.

    Passing an already-qualified name to a template that includes
    %(constraint_name)s produces ck_<table>_ck_<table>_<name>. The model and the
    migration must agree, so the qualified form must appear exactly once.
    """
    sql = run_alembic_offline()

    assert "ck_provider_configs_ck_provider_configs" not in sql
    assert sql.count("CONSTRAINT ck_provider_configs_provider_type_valid") == 1


def test_migration_is_reversible():
    # Offline downgrade requires an explicit range, since there is no version table
    # to read the current head from.
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0001_initial:base", "--sql"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, f"alembic failed:\n{result.stderr}"
    assert "DROP TABLE provider_configs" in result.stdout
    assert "DROP TABLE users" in result.stdout
