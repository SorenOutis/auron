"""eval_reports

Revision ID: 0006_eval_reports
Revises: 0005_approvals
Create Date: 2026-01-12 00:00:00

Phase 6 stores a measurement so it can be compared to the next one. The two JSON columns
hold the report as it was scored, not a normalised copy: the scoring code will change, and
a report that re-derives itself under new rules is not a record of anything.

No enum or CHECK constraint changes here, which is a relief after 0003 through 0005 each
having to rebuild `agent_events.event_type_valid`.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0006_eval_reports"
down_revision = "0005_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "eval_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("suite", sa.String(length=120), nullable=False),
        sa.Column("model_name", sa.String(length=200), nullable=True),
        sa.Column("provider_type", sa.String(length=20), nullable=True),
        sa.Column("aggregate_json", sa.JSON(), nullable=False),
        sa.Column("results_json", sa.JSON(), nullable=False),
        sa.Column("notes_json", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_eval_reports_user_id", "eval_reports", ["user_id"])
    op.create_index(
        "ix_eval_reports_user_created", "eval_reports", ["user_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_eval_reports_user_created", table_name="eval_reports")
    op.drop_index("ix_eval_reports_user_id", table_name="eval_reports")
    op.drop_table("eval_reports")
