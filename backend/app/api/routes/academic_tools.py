"""Routes for Statistics Lab, Defense Practice Room, and Research Integrity (Phases 7-8)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.schemas.academic_tools import (
    DatasetPreviewOut,
    DefenseAnswerRequest,
    DefenseSessionCreate,
    DefenseSessionOut,
    IntegrityReportOut,
    StatisticsAnalysisOut,
    StatisticsAnalyzeRequest,
)
from app.services import defense_integrity as di_service
from app.services import statistics as stats_service

router = APIRouter(prefix="/api", tags=["academic-tools"])


@router.get("/datasets/{document_id}/preview", response_model=DatasetPreviewOut)
async def preview_dataset(
    document_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> DatasetPreviewOut:
    return await stats_service.get_dataset_preview(session, user.id, document_id, settings)


@router.post(
    "/datasets/{document_id}/analyze",
    response_model=StatisticsAnalysisOut,
    status_code=status.HTTP_201_CREATED,
)
async def analyze_dataset(
    document_id: uuid.UUID,
    payload: StatisticsAnalyzeRequest,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> StatisticsAnalysisOut:
    row = await stats_service.create_statistics_analysis(
        session, user.id, document_id, payload, settings
    )
    return StatisticsAnalysisOut.model_validate(row)


@router.get("/projects/{project_id}/statistics", response_model=list[StatisticsAnalysisOut])
async def list_project_statistics(
    project_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[StatisticsAnalysisOut]:
    rows = await stats_service.list_project_analyses(session, user.id, project_id)
    return [StatisticsAnalysisOut.model_validate(r) for r in rows]


@router.get("/statistics/analyses/{analysis_id}", response_model=StatisticsAnalysisOut)
async def get_statistics_analysis(
    analysis_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> StatisticsAnalysisOut:
    row = await stats_service.get_statistics_analysis(session, user.id, analysis_id)
    return StatisticsAnalysisOut.model_validate(row)


@router.post(
    "/projects/{project_id}/defense-sessions",
    response_model=DefenseSessionOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_defense_session(
    project_id: uuid.UUID,
    payload: DefenseSessionCreate,
    user: CurrentUser,
    session: DbSession,
) -> DefenseSessionOut:
    ds = await di_service.create_defense_session(session, user.id, project_id, payload)
    return DefenseSessionOut.model_validate(ds)


@router.get("/defense-sessions/{session_id}", response_model=DefenseSessionOut)
async def get_defense_session(
    session_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> DefenseSessionOut:
    ds = await di_service.get_defense_session(session, user.id, session_id)
    return DefenseSessionOut.model_validate(ds)


@router.post("/defense-sessions/{session_id}/answer", response_model=DefenseSessionOut)
async def submit_defense_answer(
    session_id: uuid.UUID,
    payload: DefenseAnswerRequest,
    user: CurrentUser,
    session: DbSession,
) -> DefenseSessionOut:
    ds = await di_service.submit_defense_answer(session, user.id, session_id, payload)
    return DefenseSessionOut.model_validate(ds)


@router.post("/defense-sessions/{session_id}/finish", response_model=DefenseSessionOut)
async def finish_defense_session(
    session_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> DefenseSessionOut:
    ds = await di_service.finish_defense_session(session, user.id, session_id)
    return DefenseSessionOut.model_validate(ds)


@router.get("/projects/{project_id}/integrity-check", response_model=IntegrityReportOut)
async def integrity_check(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    document_id: Annotated[uuid.UUID | None, Query()] = None,
) -> IntegrityReportOut:
    return await di_service.run_integrity_check(session, user.id, project_id, document_id)
