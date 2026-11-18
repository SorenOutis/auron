"""workflow_approvals, run checkpoints, and the approval event types

Revision ID: 0005_approvals
Revises: 0004_reviews
Create Date: 2026-01-05 00:00:00

The human gate (plan 5.8) adds three things:

- `workflow_approvals`: one row per run, holding what a person decided and why.
- `workflow_runs.warnings_json`: engine warnings that belong to no step, such as a
  skipped branch or a refused extra revision. Without a column they existed only in the
  terminal event, which is a notification, not the record.
- `workflow_steps.sequence`: the order steps ran in, because timestamps tie on a
  coarse clock and the tie-break reordered the record.
- `workflow_runs.checkpoint_json`: the graph state frozen at the gate. The engine has no
  checkpointer behind it — resuming compiles the remaining nodes and replays the state —
  so this column is the only thing standing between a decision and a lost run.
- Two event types, which means the `agent_events` CHECK constraint is rebuilt again.

The last one is the trap that 0004 already hit once: widening the `EventType` enum does
nothing to a constraint that lists the old values, and the failure surfaces at insert
time as a constraint violation rather than at import time as an error.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op
from app.workflows.states import APPROVAL_ACTORS, APPROVAL_DECISIONS, EVENT_TYPES


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


revision: str = "0005_approvals"
down_revision: str | None = "0004_reviews"
branch_labels: str | None = None
depends_on: str | None = None

#: The types this revision introduces. Named once so `upgrade` and `downgrade` cannot
#: drift apart: a downgrade that forgets one leaves a row the old constraint rejects.
_NEW_EVENT_TYPES: tuple[str, ...] = ("approval.requested", "approval.decided")


def upgrade() -> None:
    op.add_column(
        "workflow_runs",
        sa.Column("checkpoint_json", sa.JSON(), nullable=True),
    )
    op.add_column(
        "workflow_runs",
        sa.Column("warnings_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
    )
    # Steps get an explicit order. `started_at` cannot carry it alone: on a coarse clock
    # two fast steps share a timestamp, and the tie-break put the fact check before the
    # draft it checked.
    op.add_column(
        "workflow_steps",
        sa.Column("sequence", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )

    op.create_table(
        "workflow_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column(
            "actor", sa.String(length=20), server_default=sa.text("'human'"), nullable=False
        ),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("round", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(_in("actor", APPROVAL_ACTORS), name="actor_valid"),
        sa.CheckConstraint(_in("decision", APPROVAL_DECISIONS), name="decision_valid"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["workflow_runs.id"],
            name="fk_workflow_approvals_run_id_workflow_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_approvals"),
        # A run pauses once. A second approval row would mean the gate opened twice,
        # which the state machine forbids, and a unique constraint says so out loud.
        sa.UniqueConstraint("run_id", name="uq_workflow_approvals_run_id"),
    )

    # `op.f` marks the name as final: without it Alembic applies the naming convention
    # again and produces "ck_agent_events_ck_agent_events_event_type_valid".
    op.drop_constraint(op.f("ck_agent_events_event_type_valid"), "agent_events", type_="check")
    op.create_check_constraint("event_type_valid", "agent_events", _in("event_type", EVENT_TYPES))


def downgrade() -> None:
    # Rows carrying the new types would block the narrower constraint, so they go first.
    op.execute(
        "DELETE FROM agent_events WHERE event_type IN ("
        + ", ".join(repr(value) for value in _NEW_EVENT_TYPES)
        + ")"
    )
    op.drop_constraint(op.f("ck_agent_events_event_type_valid"), "agent_events", type_="check")
    op.create_check_constraint(
        "event_type_valid",
        "agent_events",
        _in("event_type", tuple(v for v in EVENT_TYPES if v not in _NEW_EVENT_TYPES)),
    )

    op.drop_table("workflow_approvals")
    op.drop_column("workflow_steps", "sequence")
    op.drop_column("workflow_runs", "warnings_json")
    op.drop_column("workflow_runs", "checkpoint_json")
