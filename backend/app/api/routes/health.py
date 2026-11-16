"""Health endpoint (plan 11)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api.deps import DbSession
from app.schemas.health import CheckOut, HealthOut

router = APIRouter(prefix="/api", tags=["health"])


async def _check_database(session: AsyncSession) -> CheckOut:
    try:
        await session.execute(text("SELECT 1"))
        return CheckOut(ok=True, detail="connection established")
    except Exception as exc:  # noqa: BLE001 - health must report, never raise
        return CheckOut(ok=False, detail=f"{type(exc).__name__}: {exc}"[:300])


@router.get("/health", response_model=HealthOut)
async def health(session: DbSession) -> HealthOut:
    database = await _check_database(session)
    return HealthOut(
        status="ok" if database.ok else "degraded",
        version=__version__,
        checks={"database": database},
    )
