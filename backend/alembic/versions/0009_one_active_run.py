"""One active run per workflow

Revision ID: 0009_one_active_run
Revises: 0008_approval_artifacts
Create Date: 2026-02-11 00:00:00

A workflow may have at most one run that has not reached a terminal state. The service
checked this before inserting, but a check-then-insert is not a constraint: two requests,
or two API workers, could both observe "no active run" and create two. The partial unique
index makes the database the authority. `awaiting_approval` is deliberately included in
the predicate: a parked run still owns its checkpoint and must not be shadowed.

A database that already contains duplicate live runs would reject the index. This
migration resolves them first: the newest run per workflow is kept, older duplicates are
failed as `interrupted`, and the workflow status mirror is pointed at the survivor. The
cleanup is intentionally one-way; downgrading drops the index but does not resurrect
superseded runs.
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

_DUPLICATES_TABLE = "_auron_duplicate_active_workflows"

#: Rank live runs newest-first. `run_number` and `id` break ties deterministically, so
#: the same row survives a retried migration.
_RANKED_LIVE_RUNS = f"""
SELECT id, workflow_id,
       row_number() OVER (
           PARTITION BY workflow_id
           ORDER BY created_at DESC, run_number DESC, id DESC
       ) AS rn
FROM workflow_runs
WHERE {_PREDICATE}
"""

_CREATE_DUPLICATES_TABLE = f"""
CREATE TEMP TABLE {_DUPLICATES_TABLE} ON COMMIT DROP AS
SELECT DISTINCT workflow_id
FROM ({_RANKED_LIVE_RUNS}) ranked
WHERE ranked.rn > 1
"""

#: Fail all but the newest live run. Without this the unique index cannot be created.
_MARK_SUPERSEDED = f"""
UPDATE workflow_runs AS r
SET status = 'failed',
    error_code = 'interrupted',
    error_message = 'Superseded by a newer run during the one-active-run migration.',
    completed_at = now(),
    checkpoint_json = NULL
FROM ({_RANKED_LIVE_RUNS}) ranked
WHERE r.id = ranked.id AND ranked.rn > 1
"""

#: Point the workflow mirror at the run that survived, instead of leaving it describing
#: the run this migration just failed.
_UPDATE_WORKFLOW_STATUS = f"""
UPDATE workflows AS w
SET status = latest.status
FROM (
    SELECT DISTINCT ON (workflow_id) workflow_id, status
    FROM workflow_runs
    WHERE workflow_id IN (SELECT workflow_id FROM {_DUPLICATES_TABLE})
      AND {_PREDICATE}
    ORDER BY workflow_id, created_at DESC, run_number DESC, id DESC
) AS latest
WHERE w.id = latest.workflow_id
"""


def upgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {_DUPLICATES_TABLE}")
    op.execute(_CREATE_DUPLICATES_TABLE)
    op.execute(_MARK_SUPERSEDED)
    op.execute(_UPDATE_WORKFLOW_STATUS)
    op.execute(f"DROP TABLE IF EXISTS {_DUPLICATES_TABLE}")

    op.create_index(
        "uq_workflow_runs_one_active",
        "workflow_runs",
        ["workflow_id"],
        unique=True,
        postgresql_where=sa.text(_PREDICATE),
    )


def downgrade() -> None:
    op.drop_index("uq_workflow_runs_one_active", table_name="workflow_runs")
