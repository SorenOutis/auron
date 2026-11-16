"""agent_events

Revision ID: 0003_agent_events
Revises: 0002_workflows
Create Date: 2026-01-03 00:00:00

The event log behind the SSE stream (plan 10, 11.2). Two details in here are load
bearing:

- `id` is BIGINT with an identity sequence, not a UUID. It is the SSE `Last-Event-ID`,
  so it must be ordered; reconnect is `WHERE run_id = ? AND id > ?` and relies on it.
- The `(run_id, id)` index is created explicitly. Without it that reconnect query is a
  sequential scan over every event ever written, at the exact moment the system is
  busiest (plan 10.1).
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op
from app.workflows.states import EVENT_TYPES


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


revision: str = "0003_agent_events"
down_revision: str | None = "0002_workflows"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "agent_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_step_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "metadata_json",
            sa.JSON(),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _in("event_type", EVENT_TYPES), name="event_type_valid"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["workflow_runs.id"],
            name="fk_agent_events_run_id_workflow_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_step_id"],
            ["workflow_steps.id"],
            name="fk_agent_events_workflow_step_id_workflow_steps",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_events"),
    )
    op.create_index("ix_agent_events_run_id_id", "agent_events", ["run_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_agent_events_run_id_id", table_name="agent_events")
    op.drop_table("agent_events")
