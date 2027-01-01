"""Research project routes (Phase 2)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.project import ProjectCreate, ProjectOut, ProjectOverviewOut, ProjectUpdate
from app.services import projects as service

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
async def list_projects(
    user: CurrentUser,
    session: DbSession,
    include_archived: bool = Query(default=False),
) -> list[ProjectOut]:
    rows = await service.list_projects(session, user.id, include_archived=include_archived)
    return [ProjectOut.from_project(row) for row in rows]


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    user: CurrentUser,
    session: DbSession,
) -> ProjectOut:
    project = await service.create_project(session, user.id, payload)
    return ProjectOut.from_project(project)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> ProjectOut:
    project = await service.get_project(session, user.id, project_id)
    return ProjectOut.from_project(project)


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    user: CurrentUser,
    session: DbSession,
) -> ProjectOut:
    project = await service.get_project(session, user.id, project_id)
    updated = await service.update_project(session, project, payload)
    return ProjectOut.from_project(updated)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> Response:
    project = await service.get_project(session, user.id, project_id)
    await service.delete_project(session, project)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/archive", response_model=ProjectOut)
async def archive_project(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> ProjectOut:
    project = await service.get_project(session, user.id, project_id)
    toggled = await service.archive_project(session, project)
    return ProjectOut.from_project(toggled)


@router.get("/{project_id}/overview", response_model=ProjectOverviewOut)
async def project_overview(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> ProjectOverviewOut:
    return await service.get_project_overview(session, user.id, project_id)
