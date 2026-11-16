"""workflow_reviews, run findings, and the new event types

Revision ID: 0004_reviews
Revises: 0003_agent_events
Create Date: 2026-01-04 00:00:00

Three changes, and the third is the one that is easy to miss:

- `workflow_reviews` records one reviewer verdict per round, append-only.
- `workflow_runs.findings_json` holds the findings still open when the run finished,
  because that column is what decides `completed_with_findings` and what the UI shows.
- `agent_events.event_type`'s CHECK constraint is **rebuilt**. Adding values to the
  `EventType` enum is not enough: the constraint created in 0003 lists the types that
  existed then, and a run would fail at insert time with a constraint violation the
  moment it emitted `review.completed`. The model derives its constraint from the same
  tuple, so the two only agree because this migration widens the database's copy.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op
from app.workflows.states import EVENT_TYPES, REVIEW_VERDICTS


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


revision: str = "0004_reviews"
down_revision: str | None = "0003_agent_events"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "workflow_runs",
        sa.Column(
            "findings_json",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )

    op.create_table(
        "workflow_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column(
            "reviewer_agent",
            sa.String(length=50),
            server_default=sa.text("'reviewer'"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("feedback", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("round", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(_in("status", REVIEW_VERDICTS), name="status_valid"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["workflow_runs.id"],
            name="fk_workflow_reviews_run_id_workflow_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_reviews"),
        sa.UniqueConstraint("run_id", "round", name="uq_workflow_reviews_run_id_round"),
    )

    # Widen the event-type CHECK to the current enum. The old constraint's name comes
    # from the naming convention, so it is spelled out rather than guessed.
    # `op.f` marks the name as final: without it Alembic applies the naming convention
    # again and produces "ck_agent_events_ck_agent_events_event_type_valid".
    op.drop_constraint(op.f("ck_agent_events_event_type_valid"), "agent_events", type_="check")
    op.create_check_constraint(
        "event_type_valid", "agent_events", _in("event_type", EVENT_TYPES)
    )


def downgrade() -> None:
    # Back to the types that existed before Phase 5. Any row already holding one of the
    # newer types would block this, so they are removed first: a downgrade that leaves
    # unrepresentable rows behind cannot recreate the constraint at all.
    op.execute(
        "DELETE FROM agent_events WHERE event_type IN ("
        + ", ".join(
            repr(value)
            for value in (
                "run.completed_with_findings",
                "findings.recorded",
                "review.completed",
                "revision.requested",
            )
        )
        + ")"
    )
    # `op.f` marks the name as final: without it Alembic applies the naming convention
    # again and produces "ck_agent_events_ck_agent_events_event_type_valid".
    op.drop_constraint(op.f("ck_agent_events_event_type_valid"), "agent_events", type_="check")
    op.create_check_constraint(
        "event_type_valid",
        "agent_events",
        _in(
            "event_type",
            tuple(
                value
                for value in EVENT_TYPES
                if value
                not in (
                    "run.completed_with_findings",
                    "findings.recorded",
                    "review.completed",
                    "revision.requested",
                )
            ),
        ),
    )

    op.drop_table("workflow_reviews")
    op.drop_column("workflow_runs", "findings_json")
