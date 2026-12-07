"""Approval draft artifacts

Revision ID: 0008_approval_artifacts
Revises: 0007_run_request_text
Create Date: 2026-02-10 00:00:00

The gate asks a person to sign off on a specific draft. The row recorded the decision but
not which bytes were on screen, so a page left open while the draft changed could still be
approved. These columns pin the draft: a hash of the exact markdown, a small preview for
the page, and the hash the client said it was looking at when it decided.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0008_approval_artifacts"
down_revision = "0007_run_request_text"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workflow_approvals",
        sa.Column("draft_hash", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "workflow_approvals",
        sa.Column("draft_preview", sa.JSON(), nullable=True),
    )
    op.add_column(
        "workflow_approvals",
        sa.Column("revision_draft_hash", sa.String(length=128), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workflow_approvals", "revision_draft_hash")
    op.drop_column("workflow_approvals", "draft_preview")
    op.drop_column("workflow_approvals", "draft_hash")
