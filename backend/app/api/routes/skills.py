"""Routes for built-in and custom user skills."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.skill import SkillCreate, SkillListOut, SkillOut, SkillUpdate
from app.services import skills as service

router = APIRouter(prefix="/api", tags=["skills"])


@router.get("/skills", response_model=SkillListOut)
async def list_skills(user: CurrentUser, session: DbSession) -> SkillListOut:
    items = await service.list_skills(session, user.id)
    return SkillListOut(items=items)


@router.post("/skills", response_model=SkillOut, status_code=status.HTTP_201_CREATED)
async def create_skill(
    payload: SkillCreate,
    user: CurrentUser,
    session: DbSession,
) -> SkillOut:
    return await service.create_skill(session, user.id, payload)


@router.patch("/skills/{skill_id}", response_model=SkillOut)
async def update_skill(
    skill_id: uuid.UUID,
    payload: SkillUpdate,
    user: CurrentUser,
    session: DbSession,
) -> SkillOut:
    return await service.update_skill(session, user.id, skill_id, payload)


@router.delete("/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_skill(
    skill_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> Response:
    await service.delete_skill(session, user.id, skill_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
