"""Read-only evaluation reports (plan Phase 6).

Nothing here starts an evaluation: a suite of five real runs costs money and takes minutes,
so it is run from the CLI (`python -m app.eval.cli`) and this API exposes what it stored.
Making the suite a `POST` endpoint would put a button on a screen that bills the user for
several hundred model calls.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.eval import EvalReportListOut, EvalReportOut, to_report, to_summary
from app.services import evals as service

router = APIRouter(prefix="/api", tags=["evals"])


@router.get("/evals", response_model=EvalReportListOut)
async def list_evals(
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
) -> EvalReportListOut:
    rows = await service.list_reports(session, user.id, limit=limit)
    return EvalReportListOut(items=[to_summary(row) for row in rows], total=len(rows))


@router.get("/evals/{report_id}", response_model=EvalReportOut)
async def get_eval(
    report_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> EvalReportOut:
    return to_report(await service.get_report(session, user.id, report_id))
