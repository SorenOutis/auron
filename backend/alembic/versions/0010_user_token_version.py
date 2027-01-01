"""Add token_version to users for server-side session revocation on logout.

Revision ID: 0010_user_token_version
Revises: 0009_one_active_run
Create Date: 2027-01-01 00:00:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0010_user_token_version"
down_revision = "0009_one_active_run"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")
