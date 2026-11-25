"""workflow_runs.request_text

Revision ID: 0007_run_request_text
Revises: 0006_eval_reports
Create Date: 2026-02-09 00:00:00

A conversation is a workflow with several runs. The workflow keeps the first request as
its objective, so later runs need their own prompt: without this column, every turn would
either reuse the first question or overwrite it, and neither is a conversation.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0007_run_request_text"
down_revision = "0006_eval_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_runs", sa.Column("request_text", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("workflow_runs", "request_text")
