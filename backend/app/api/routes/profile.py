"""Student academic profile routes."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.db.models import StudentProfile
from app.schemas.auth import StudentProfileOut, StudentProfileUpdate

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=StudentProfileOut)
async def get_profile(user: CurrentUser, session: DbSession) -> StudentProfileOut:
    profile = await session.get(StudentProfile, user.id)
    if profile is None:
        return StudentProfileOut(user_id=user.id)
    return StudentProfileOut.model_validate(profile)


@router.patch("", response_model=StudentProfileOut)
async def update_profile(
    payload: StudentProfileUpdate,
    user: CurrentUser,
    session: DbSession,
) -> StudentProfileOut:
    profile = await session.get(StudentProfile, user.id)
    if profile is None:
        profile = StudentProfile(user_id=user.id)
        session.add(profile)

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(profile, field, value.strip() if isinstance(value, str) else value)

    await session.commit()
    await session.refresh(profile)
    return StudentProfileOut.model_validate(profile)
