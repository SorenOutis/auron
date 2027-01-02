"""Add academic_works, library_sources, project_sources, and literature_matrix_entries.

Revision ID: 0014_academic_sources_and_matrix
Revises: 0013_research_projects
Create Date: 2027-01-02 02:45:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0014_academic_sources_and_matrix"
down_revision = "0013_research_projects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_works",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("normalized_doi", sa.String(length=255), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("normalized_title", sa.String(length=500), nullable=False),
        sa.Column("authors_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("publication_year", sa.Integer(), nullable=True),
        sa.Column("venue", sa.String(length=400), nullable=True),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("publisher", sa.String(length=200), nullable=True),
        sa.Column("work_type", sa.String(length=80), nullable=True),
        sa.Column(
            "is_open_access",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("landing_page_url", sa.String(length=1000), nullable=True),
        sa.Column("full_text_url", sa.String(length=1000), nullable=True),
        sa.Column("provenance_json", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized_doi", name="uq_academic_works_normalized_doi"),
    )
    op.create_index("ix_academic_works_normalized_title", "academic_works", ["normalized_title"])

    op.create_table(
        "library_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column(
            "reading_status",
            sa.String(length=20),
            server_default=sa.text("'unread'"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("tags_json", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column(
            "saved_at",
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
        sa.CheckConstraint(
            "reading_status IN ('unread', 'reading', 'reviewed', 'excluded')",
            name="library_source_reading_status_valid",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_id"], ["academic_works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "work_id", name="uq_library_sources_user_work"),
    )
    op.create_index("ix_library_sources_user_id", "library_sources", ["user_id"])
    op.create_index("ix_library_sources_work_id", "library_sources", ["work_id"])

    op.create_table(
        "project_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("added_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "saved_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["added_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["research_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_id"], ["academic_works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "work_id", name="uq_project_sources_project_work"),
    )
    op.create_index("ix_project_sources_project_id", "project_sources", ["project_id"])
    op.create_index("ix_project_sources_work_id", "project_sources", ["work_id"])

    op.create_table(
        "literature_matrix_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("theme", sa.String(length=160), nullable=True),
        sa.Column("design", sa.Text(), nullable=True),
        sa.Column("sample", sa.Text(), nullable=True),
        sa.Column("variables", sa.Text(), nullable=True),
        sa.Column("method", sa.Text(), nullable=True),
        sa.Column("findings", sa.Text(), nullable=True),
        sa.Column("limitations", sa.Text(), nullable=True),
        sa.Column("relevance", sa.Text(), nullable=True),
        sa.Column("evidence_excerpt", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(["project_id"], ["research_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_id"], ["academic_works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "work_id", name="uq_matrix_entries_project_work"),
    )
    op.create_index("ix_matrix_entries_project_id", "literature_matrix_entries", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_matrix_entries_project_id", table_name="literature_matrix_entries")
    op.drop_table("literature_matrix_entries")
    op.drop_index("ix_project_sources_work_id", table_name="project_sources")
    op.drop_index("ix_project_sources_project_id", table_name="project_sources")
    op.drop_table("project_sources")
    op.drop_index("ix_library_sources_work_id", table_name="library_sources")
    op.drop_index("ix_library_sources_user_id", table_name="library_sources")
    op.drop_table("library_sources")
    op.drop_index("ix_academic_works_normalized_title", table_name="academic_works")
    op.drop_table("academic_works")
