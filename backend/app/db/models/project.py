"""Research project container for student academic work (Phase 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

PROJECT_TYPES = ("research", "literature_review", "thesis", "capstone", "essay", "other")
PROJECT_STAGES = (
    "exploring",
    "planning",
    "literature",
    "drafting",
    "analysis",
    "defense",
    "completed",
)
PROJECT_STATUSES = ("active", "archived")


class ResearchProject(Base):
    """Student-owned research project scoping conversations, sources, and drafts."""

    __tablename__ = "research_projects"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    topic: Mapped[str | None] = mapped_column(String(500), nullable=True)
    field: Mapped[str | None] = mapped_column(String(120), nullable=True)
    academic_level: Mapped[str | None] = mapped_column(String(60), nullable=True)
    project_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="research", server_default=text("'research'")
    )
    stage: Mapped[str] = mapped_column(
        String(40), nullable=False, default="exploring", server_default=text("'exploring'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default=text("'active'")
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    research_questions_json: Mapped[list[Any]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    keywords_json: Mapped[list[Any]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    citation_style: Mapped[str] = mapped_column(
        String(30), nullable=False, default="apa7", server_default=text("'apa7'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "project_type IN ('research', 'literature_review', 'thesis', "
            "'capstone', 'essay', 'other')",
            name="research_project_type_valid",
        ),
        CheckConstraint(
            "stage IN ('exploring', 'planning', 'literature', 'drafting', "
            "'analysis', 'defense', 'completed')",
            name="research_project_stage_valid",
        ),
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="research_project_status_valid",
        ),
        Index("ix_research_projects_user_updated", "user_id", "updated_at"),
    )
