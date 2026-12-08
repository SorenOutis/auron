"""One active run per workflow

Revision ID: 0009_one_active_run
Revises: 0008_approval_artifacts
Create Date: 2026-02-11 00:00:00

A workflow may have at most one run that has not reached a terminal state. The service
checked this before inserting, but a check-then-insert is not a constraint: two requests,
or two API workers, could both observe "no active run" and create two. The partial unique
index makes the database the authority. `awaiting_approval` is deliberately included in
the predicate: a parked run still owns its checkpoint and must not be shadowed.

If an existing database somehow contains two live runs for one workflow, creating the
index will fail. Resolve those rows (finish or cancel all but one) before upgrading.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0009_one_active_run"
down_revision = "0008_approval_artifacts"
branch_labels = None
depends_on = None

#: Terminal statuses are the complement of the predicate. Kept literal in the migration
#: on purpose: a historical migration must not change meaning when the enum grows.
_TERMINAL = ("completed", "completed_with_findings", "failed", "cancelled")
_PREDICATE = "status NOT IN (" + ", ".join(f"'{status}'" for status in _TERMINAL) + ")"


def upgrade() -> None:
    op.create_index(
        "uq_workflow_runs_one_active",
        "workflow_runs",
        ["workflow_id"],
        unique=True,
        postgresql_where=sa.text(_PREDICATE),
    )


def downgrade() -> None:
    op.drop_index("uq_workflow_runs_one_active", table_name="workflow_runs")
