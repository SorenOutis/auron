"""Storing and reading evaluation reports (plan Phase 6)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import EvalReport
from app.eval.scoring import EvalReport as Report


async def store_report(session: AsyncSession, user_id: uuid.UUID, report: Report) -> EvalReport:
    row = EvalReport(
        user_id=user_id,
        label=report.label,
        suite=report.suite,
        model_name=report.model_name,
        provider_type=report.provider_type,
        aggregate_json=report.aggregate(),
        results_json=[result.as_dict() for result in report.results],
        notes_json=list(report.notes),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def list_reports(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 20
) -> list[EvalReport]:
    result = await session.execute(
        select(EvalReport)
        .where(EvalReport.user_id == user_id)
        .order_by(EvalReport.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def get_report(
    session: AsyncSession, user_id: uuid.UUID, report_id: uuid.UUID
) -> EvalReport:
    row = await session.get(EvalReport, report_id)
    # 404 rather than 403 for another account's report, for the same reason providers do
    # it: the existence of a row is not the caller's business.
    if row is None or row.user_id != user_id:
        raise NotFoundError("Evaluation report not found")
    return row


__all__ = ["get_report", "list_reports", "store_report"]
