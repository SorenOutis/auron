"""Add statistics_analyses and defense_sessions tables.

Revision ID: 0016_statistics_and_defense
Revises: 0015_documents_and_versions
Create Date: 2027-01-02 02:56:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0016_statistics_and_defense"
down_revision = "0015_documents_and_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "statistics_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=40), nullable=False),
        sa.Column("columns_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("options_json", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("result_json", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("warnings_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["research_documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["research_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_statistics_analyses_project_id", "statistics_analyses", ["project_id"])
    op.create_index("ix_statistics_analyses_user_id", "statistics_analyses", ["user_id"])
    op.create_index("ix_statistics_analyses_document_id", "statistics_analyses", ["document_id"])

    op.create_table(
        "defense_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("questions_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("answers_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('active', 'finished')", name="defense_session_status_valid"),
        sa.ForeignKeyConstraint(["document_id"], ["research_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["research_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_defense_sessions_project_id", "defense_sessions", ["project_id"])
    op.create_index("ix_defense_sessions_user_id", "defense_sessions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_defense_sessions_user_id", table_name="defense_sessions")
    op.drop_index("ix_defense_sessions_project_id", table_name="defense_sessions")
    op.drop_table("defense_sessions")
    op.drop_index("ix_statistics_analyses_document_id", table_name="statistics_analyses")
    op.drop_index("ix_statistics_analyses_user_id", table_name="statistics_analyses")
    op.drop_index("ix_statistics_analyses_project_id", table_name="statistics_analyses")
    op.drop_table("statistics_analyses")
