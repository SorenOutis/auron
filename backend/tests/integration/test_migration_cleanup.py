"""Migration 0009 must clean duplicate live runs, not just fail on them."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

from app.db.models import Workflow, WorkflowRun

pytestmark = pytest.mark.integration

MIGRATION = Path(__file__).resolve().parents[2] / "alembic/versions/0009_one_active_run.py"


def _load_migration():
    spec = importlib.util.spec_from_file_location("auron_migration_0009", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_migration_fails_older_duplicates_and_keeps_the_newest(db_session, user):
    migration = _load_migration()
    now = datetime.now(UTC)

    workflow = Workflow(
        user_id=user.id,
        title="Duplicate live runs",
        objective="Prove the migration leaves exactly one live run.",
        status="writing",
    )
    db_session.add(workflow)
    await db_session.flush()

    older = WorkflowRun(
        id=uuid.uuid4(),
        workflow_id=workflow.id,
        run_number=1,
        status="writing",
        created_at=now - timedelta(minutes=1),
        checkpoint_json={"state": {"round": 0}},
    )
    newer = WorkflowRun(
        id=uuid.uuid4(),
        workflow_id=workflow.id,
        run_number=2,
        status="queued",
        created_at=now,
    )
    db_session.add_all([older, newer])
    await db_session.flush()

    # Simulate a database that predates the constraint. DDL is transactional in
    # PostgreSQL, so the rollback fixture restores the index after this test.
    await db_session.execute(text("DROP INDEX uq_workflow_runs_one_active"))

    await db_session.execute(text(f"DROP TABLE IF EXISTS {migration._DUPLICATES_TABLE}"))
    await db_session.execute(text(migration._CREATE_DUPLICATES_TABLE))
    await db_session.execute(text(migration._MARK_SUPERSEDED))
    await db_session.execute(text(migration._UPDATE_WORKFLOW_STATUS))
    await db_session.execute(text(f"DROP TABLE IF EXISTS {migration._DUPLICATES_TABLE}"))

    await db_session.refresh(older)
    await db_session.refresh(newer)
    await db_session.refresh(workflow)

    assert older.status == "failed"
    assert older.error_code == "interrupted"
    assert older.error_message is not None and "Superseded" in older.error_message
    assert older.completed_at is not None
    assert older.checkpoint_json is None
    assert newer.status == "queued"
    assert workflow.status == "queued"

    terminal = ("completed", "completed_with_findings", "failed", "cancelled")
    live = await db_session.scalar(
        select(func.count())
        .select_from(WorkflowRun)
        .where(
            WorkflowRun.workflow_id == workflow.id,
            WorkflowRun.status.not_in(terminal),
        )
    )
    assert live == 1

    # The cleanup is what lets the index be created again.
    await db_session.execute(
        text(
            "CREATE UNIQUE INDEX uq_workflow_runs_one_active "
            "ON workflow_runs (workflow_id) "
            f"WHERE {migration._PREDICATE}"
        )
    )
