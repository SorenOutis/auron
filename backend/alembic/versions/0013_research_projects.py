"""Add research_projects table and nullable workflows.project_id FK.

Revision ID: 0013_research_projects
Revises: 0012_student_identity_and_roles
Create Date: 2027-01-02 02:35:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0013_research_projects"
down_revision = "0012_student_identity_and_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("topic", sa.String(length=500), nullable=True),
        sa.Column("field", sa.String(length=120), nullable=True),
        sa.Column("academic_level", sa.String(length=60), nullable=True),
        sa.Column(
            "project_type",
            sa.String(length=40),
            server_default=sa.text("'research'"),
            nullable=False,
        ),
        sa.Column(
            "stage",
            sa.String(length=40),
            server_default=sa.text("'exploring'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "research_questions_json",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "keywords_json",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "citation_style",
            sa.String(length=30),
            server_default=sa.text("'apa7'"),
            nullable=False,
        ),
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
        sa.CheckConstraint(
            "project_type IN ('research', 'literature_review', 'thesis', "
            "'capstone', 'essay', 'other')",
            name="research_project_type_valid",
        ),
        sa.CheckConstraint(
            "stage IN ('exploring', 'planning', 'literature', 'drafting', "
            "'analysis', 'defense', 'completed')",
            name="research_project_stage_valid",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')",
            name="research_project_status_valid",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_research_projects_user_updated",
        "research_projects",
        ["user_id", "updated_at"],
    )

    op.add_column("workflows", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.create_index("ix_workflows_project_id", "workflows", ["project_id"])
    op.create_foreign_key(
        "fk_workflows_project_id_research_projects",
        "workflows",
        "research_projects",
        ["project_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_workflows_project_id_research_projects", "workflows", type_="foreignkey"
    )
    op.drop_index("ix_workflows_project_id", table_name="workflows")
    op.drop_column("workflows", "project_id")
    op.drop_index("ix_research_projects_user_updated", table_name="research_projects")
    op.drop_table("research_projects")
