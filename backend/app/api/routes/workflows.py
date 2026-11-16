"""Workflow and run routes (plan 11).

Two conventions worth noting:

- `POST /workflows/{id}/run` requires an `Idempotency-Key` header and returns 202. The
  run executes outside the request, so the response describes a queued run rather than a
  result — a synchronous handler here would time out on any real task.
- Reads are separate from the run resource: the client refetches `GET /runs/{id}` for
  authoritative state, which is what makes the later SSE stream purely a convenience.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Header, Query, Response, status
from sqlalchemy import select

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.core.errors import AuronError, ErrorCode
from app.core.ratelimit import SlidingWindowLimiter
from app.db.models import User, WorkflowRun, WorkflowSource, WorkflowStep
from app.schemas.workflow import (
    CancelOut,
    RunDetailOut,
    RunStartOut,
    RunStartRequest,
    RunSummaryOut,
    SourceOut,
    StepOut,
    WorkflowCreate,
    WorkflowDetailOut,
    WorkflowListOut,
    WorkflowOut,
)
from app.services import workflows as service
from app.workflows.states import TERMINAL_STATUSES

router = APIRouter(prefix="/api", tags=["workflows"])

#: Starting a run spends real tokens, so it is limited per user (plan 11, 13.2).
#: In-memory and per-process, like the provider-test limiter; documented there.
start_limiter = SlidingWindowLimiter(limit=20, window_s=60.0)


def _limit_run_starts(user: User) -> None:
    start_limiter.check(str(user.id))


def _run_summary(run: WorkflowRun) -> RunSummaryOut:
    return RunSummaryOut.model_validate(run)


@router.post("/workflows", response_model=WorkflowOut, status_code=status.HTTP_201_CREATED)
async def create_workflow(
    payload: WorkflowCreate,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> WorkflowOut:
    workflow = await service.create_workflow(session, user, payload, settings)
    return WorkflowOut.model_validate(workflow)


@router.get("/workflows", response_model=WorkflowListOut)
async def list_workflows(
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> WorkflowListOut:
    items, next_cursor = await service.list_workflows(
        session, user.id, limit=limit, cursor=cursor
    )
    return WorkflowListOut(
        items=[WorkflowOut.model_validate(item) for item in items], next_cursor=next_cursor
    )


@router.get("/workflows/{workflow_id}", response_model=WorkflowDetailOut)
async def get_workflow(
    workflow_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> WorkflowDetailOut:
    workflow = await service.get_workflow(session, user.id, workflow_id)
    runs = list(
        (
            await session.execute(
                select(WorkflowRun)
                .where(WorkflowRun.workflow_id == workflow.id)
                .order_by(WorkflowRun.run_number.desc())
            )
        )
        .scalars()
        .all()
    )
    return WorkflowDetailOut(
        **WorkflowOut.model_validate(workflow).model_dump(),
        runs=[_run_summary(run) for run in runs],
    )


@router.post(
    "/workflows/{workflow_id}/run",
    response_model=RunStartOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_run(
    workflow_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    payload: RunStartRequest | None = None,
) -> RunStartOut:
    if not idempotency_key or not idempotency_key.strip():
        raise AuronError(
            ErrorCode.VALIDATION_ERROR,
            "An Idempotency-Key header is required to start a run.",
            status_code=422,
        )
    if len(idempotency_key) > 100:
        raise AuronError(
            ErrorCode.VALIDATION_ERROR,
            "Idempotency-Key must be 100 characters or fewer.",
            status_code=422,
        )

    _limit_run_starts(user)
    workflow = await service.get_workflow(session, user.id, workflow_id)
    run, created = await service.start_run(
        session,
        workflow,
        idempotency_key=idempotency_key.strip(),
        trigger=(payload.trigger if payload else "initial"),
        budget_overrides=(payload.budgets if payload else None),
        settings=settings,
    )
    if created:
        service.launch_run(run.id, settings)
    else:
        # A replayed key is not a new run; 200 tells the client it got what it asked
        # for without implying new work started.
        response.status_code = status.HTTP_200_OK
    return RunStartOut(run=_run_summary(run), created=created)


@router.post("/runs/{run_id}/cancel", response_model=CancelOut)
async def cancel_run(
    run_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> CancelOut:
    """Request cancellation; the engine observes it at the next node boundary.

    Cooperative by design (plan 11.3): a node mid-call cannot be interrupted safely, so
    this returns the state at request time rather than blocking until termination.
    """
    run = await service.get_run(session, user.id, run_id)
    terminal = {state.value for state in TERMINAL_STATUSES}
    if run.status not in terminal and run.cancel_requested_at is None:
        run.cancel_requested_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(run)
    return CancelOut(
        run=_run_summary(run),
        cancellation_requested=run.cancel_requested_at is not None,
    )


@router.get("/runs/{run_id}", response_model=RunDetailOut)
async def get_run(run_id: uuid.UUID, user: CurrentUser, session: DbSession) -> RunDetailOut:
    run = await service.get_run(session, user.id, run_id)
    steps = list(
        (
            await session.execute(
                select(WorkflowStep)
                .where(WorkflowStep.run_id == run.id)
                .order_by(WorkflowStep.started_at, WorkflowStep.step_key)
            )
        )
        .scalars()
        .all()
    )
    sources = list(
        (
            await session.execute(
                select(WorkflowSource)
                .where(WorkflowSource.run_id == run.id)
                .order_by(WorkflowSource.source_id)
            )
        )
        .scalars()
        .all()
    )
    return RunDetailOut(
        **_run_summary(run).model_dump(),
        plan_json=run.plan_json,
        final_output=run.final_output,
        steps=[StepOut.model_validate(step) for step in steps],
        sources=[SourceOut.model_validate(source) for source in sources],
    )
