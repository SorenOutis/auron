"""Research project CRUD and overview service (Phase 2).

Every lookup enforces ownership by raising ``NotFoundError`` when a project does not
exist or belongs to another account, preventing cross-account enumeration.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import ResearchProject, Workflow
from app.schemas.project import ProjectCreate, ProjectOut, ProjectOverviewOut, ProjectUpdate
from app.schemas.workflow import WorkflowOut


async def list_projects(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    include_archived: bool = False,
) -> list[ResearchProject]:
    stmt = select(ResearchProject).where(ResearchProject.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(ResearchProject.status == "active")
    stmt = stmt.order_by(ResearchProject.updated_at.desc(), ResearchProject.created_at.desc())
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_project(
    session: AsyncSession,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
) -> ResearchProject:
    project = await session.get(ResearchProject, project_id)
    if project is None or project.user_id != user_id:
        raise NotFoundError("Research project not found")
    return project


async def create_project(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: ProjectCreate,
) -> ResearchProject:
    project = ResearchProject(
        user_id=user_id,
        title=payload.title.strip(),
        topic=payload.topic.strip() if payload.topic else None,
        field=payload.field.strip() if payload.field else None,
        academic_level=payload.academic_level.strip() if payload.academic_level else None,
        project_type=payload.project_type,
        stage=payload.stage,
        status="active",
        description=payload.description.strip() if payload.description else None,
        research_questions_json=[q.strip() for q in payload.research_questions if q.strip()],
        keywords_json=[k.strip() for k in payload.keywords if k.strip()],
        citation_style=payload.citation_style.strip() or "apa7",
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return project


async def update_project(
    session: AsyncSession,
    project: ResearchProject,
    payload: ProjectUpdate,
) -> ResearchProject:
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if key == "research_questions":
            project.research_questions_json = [q.strip() for q in (value or []) if q.strip()]
        elif key == "keywords":
            project.keywords_json = [k.strip() for k in (value or []) if k.strip()]
        elif isinstance(value, str):
            stripped = value.strip()
            setattr(project, key, stripped if stripped else None)
        else:
            setattr(project, key, value)
    await session.commit()
    await session.refresh(project)
    return project


async def archive_project(
    session: AsyncSession,
    project: ResearchProject,
) -> ResearchProject:
    project.status = "archived" if project.status == "active" else "active"
    await session.commit()
    await session.refresh(project)
    return project


async def delete_project(
    session: AsyncSession,
    project: ResearchProject,
) -> None:
    await session.delete(project)
    await session.commit()


async def get_project_overview(
    session: AsyncSession,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
) -> ProjectOverviewOut:
    project = await get_project(session, user_id, project_id)
    count = int(
        (
            await session.execute(
                select(func.count(Workflow.id)).where(
                    Workflow.user_id == user_id,
                    Workflow.project_id == project.id,
                )
            )
        ).scalar_one()
    )
    recent_rows = list(
        (
            await session.execute(
                select(Workflow)
                .where(Workflow.user_id == user_id, Workflow.project_id == project.id)
                .order_by(Workflow.updated_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    return ProjectOverviewOut(
        project=ProjectOut.from_project(project),
        workflow_count=count,
        recent_workflows=[WorkflowOut.model_validate(row) for row in recent_rows],
    )
