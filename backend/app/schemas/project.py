"""Request/response schemas for research projects (Phase 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.workflow import WorkflowOut

ProjectType = Literal["research", "literature_review", "thesis", "capstone", "essay", "other"]
ProjectStage = Literal[
    "exploring", "planning", "literature", "drafting", "analysis", "defense", "completed"
]
ProjectStatus = Literal["active", "archived"]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    topic: str | None = Field(default=None, max_length=500)
    field: str | None = Field(default=None, max_length=120)
    academic_level: str | None = Field(default=None, max_length=60)
    project_type: ProjectType = "research"
    stage: ProjectStage = "exploring"
    description: str | None = Field(default=None, max_length=4000)
    research_questions: list[str] = Field(default_factory=list, max_length=20)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    citation_style: str = Field(default="apa7", max_length=30)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    topic: str | None = Field(default=None, max_length=500)
    field: str | None = Field(default=None, max_length=120)
    academic_level: str | None = Field(default=None, max_length=60)
    project_type: ProjectType | None = None
    stage: ProjectStage | None = None
    description: str | None = Field(default=None, max_length=4000)
    research_questions: list[str] | None = Field(default=None, max_length=20)
    keywords: list[str] | None = Field(default=None, max_length=30)
    citation_style: str | None = Field(default=None, max_length=30)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    topic: str | None = None
    field: str | None = None
    academic_level: str | None = None
    project_type: str
    stage: str
    status: str
    description: str | None = None
    research_questions: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    citation_style: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_project(cls, project) -> ProjectOut:
        return cls(
            id=project.id,
            user_id=project.user_id,
            title=project.title,
            topic=project.topic,
            field=project.field,
            academic_level=project.academic_level,
            project_type=project.project_type,
            stage=project.stage,
            status=project.status,
            description=project.description,
            research_questions=list(project.research_questions_json or []),
            keywords=list(project.keywords_json or []),
            citation_style=project.citation_style,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )


class ProjectOverviewOut(BaseModel):
    project: ProjectOut
    workflow_count: int
    recent_workflows: list[WorkflowOut]
