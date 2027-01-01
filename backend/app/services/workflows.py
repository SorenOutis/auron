"""Workflow lifecycle service (plan 10, 11.4).

Ownership is enforced here, like the provider service: every lookup takes a `user_id`
and raises `NotFoundError` rather than `ForbiddenError`, so ids belonging to someone else
are indistinguishable from ids that do not exist.

Provider selection lives here too, because "which model runs this workflow" is a policy
question — and the fallback half of it is the one place where eligibility is checked.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuronError, ErrorCode, NotFoundError
from app.core.settings import Settings
from app.db.models import (
    AgentEvent,
    ProviderConfig,
    User,
    Workflow,
    WorkflowApproval,
    WorkflowReview,
    WorkflowRun,
    WorkflowSource,
    WorkflowStep,
)
from app.db.session import get_sessionmaker
from app.providers.base import Message
from app.providers.resolver import ProviderResolver
from app.search import SearchError
from app.search.base import SearchProvider
from app.services import skills as skill_service
from app.services.titles import is_placeholder_title, smart_title
from app.workflows import runtime
from app.workflows.engine import Budgets, WorkflowEngine
from app.workflows.events import EventRecorder
from app.workflows.states import TERMINAL_STATUSES, EventType, RunStatus

logger = logging.getLogger(__name__)

_TERMINAL_VALUES = tuple(status.value for status in TERMINAL_STATUSES)

#: A run in one of these states still owns a live task. Deleting its workflow would pull
#: the rows out from under that task, so deletion waits for cancellation. A parked
#: `awaiting_approval` run is deliberately absent: no engine is running, and the reader
#: may discard a conversation they no longer want without first deciding it.
_RUNNING_VALUES = tuple(
    status.value
    for status in RunStatus
    if status not in TERMINAL_STATUSES and status is not RunStatus.AWAITING_APPROVAL
)

#: Keeps a reference to in-flight run tasks so they are not garbage collected mid-run.
_active_tasks: set[asyncio.Task[None]] = set()


def _start_lock_key(user_id: uuid.UUID) -> int:
    """A stable signed-64-bit key for a per-user start lock."""
    return int.from_bytes(user_id.bytes[:8], "big", signed=True)


async def _serialize_user_starts(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Serialize run starts per account, across API workers.

    The active-run SELECT and the daily-cap SELECT are check-then-act. A partial
    unique index protects the first invariant, but nothing protects the second, and
    the process-local rate limiter cannot serialize two workers. A transaction-scoped
    advisory lock is the smallest database-level fix: it is held until the commit
    that creates the run, then released.
    """
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"), {"key": _start_lock_key(user_id)}
    )


def _cursor(timestamp: datetime) -> str:
    """An opaque pagination cursor that survives being put in a query string.

    `isoformat()` renders UTC as `+00:00`, and a literal `+` in a query parameter decodes
    to a space unless the client remembered to encode it. A cursor that only works when
    every caller encodes it correctly is a cursor that breaks in logs, in `curl`, and in
    the one client that forgot. `Z` is the same instant with no reserved characters.
    """
    return timestamp.isoformat().replace("+00:00", "Z")


# --- lookups --------------------------------------------------------------


async def list_workflows(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int = 20,
    cursor: str | None = None,
    project_id: uuid.UUID | None = None,
) -> tuple[list[Workflow], str | None]:
    query = select(Workflow).where(Workflow.user_id == user_id)
    if project_id is not None:
        query = query.where(Workflow.project_id == project_id)
    if cursor:
        try:
            before = datetime.fromisoformat(cursor)
        except ValueError as exc:
            raise AuronError(
                ErrorCode.VALIDATION_ERROR, "cursor is not a valid ISO-8601 timestamp"
            ) from exc
        query = query.where(Workflow.created_at < before)
    query = query.order_by(Workflow.created_at.desc()).limit(limit + 1)

    rows = list((await session.execute(query)).scalars().all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _cursor(rows[-1].created_at)
    return rows, next_cursor


async def get_workflow(
    session: AsyncSession, user_id: uuid.UUID, workflow_id: uuid.UUID
) -> Workflow:
    workflow = await session.get(Workflow, workflow_id)
    if workflow is None or workflow.user_id != user_id:
        raise NotFoundError("Workflow not found")
    return workflow


async def delete_workflow(session: AsyncSession, workflow: Workflow) -> None:
    """Remove a conversation and every row beneath it.

    The foreign keys already cascade from `workflows` through runs, steps, sources,
    events, reviews, and approvals, so this is one statement rather than a hand-written
    deletion tree that could miss the next table added under a run.
    """
    running = await session.scalar(
        select(WorkflowRun.id)
        .where(
            WorkflowRun.workflow_id == workflow.id,
            WorkflowRun.status.in_(_RUNNING_VALUES),
        )
        .limit(1)
    )
    if running is not None:
        raise AuronError(
            ErrorCode.CONFLICT,
            "This conversation has a run in progress. Cancel it before deleting.",
            status_code=409,
        )
    await session.execute(delete(Workflow).where(Workflow.id == workflow.id))
    await session.commit()


async def get_run(session: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> WorkflowRun:
    run = await session.get(WorkflowRun, run_id)
    if run is None:
        raise NotFoundError("Run not found")
    workflow = await session.get(Workflow, run.workflow_id)
    if workflow is None or workflow.user_id != user_id:
        raise NotFoundError("Run not found")
    return run


async def list_runs(
    session: AsyncSession, user_id: uuid.UUID, *, limit: int = 20, cursor: str | None = None
) -> tuple[list[tuple[WorkflowRun, str, str | None, str | None]], str | None]:
    """Run history across the user's workflows, newest first (plan 9.6).

    Returns each run with its workflow title and the attribution of its first step, using
    two queries rather than one per row: the attribution lives on `workflow_steps`, and a
    history page showing "which model ran this" would otherwise be an N+1.
    """
    query = (
        select(WorkflowRun, Workflow.title)
        .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
        .where(Workflow.user_id == user_id)
    )
    if cursor:
        try:
            before = datetime.fromisoformat(cursor)
        except ValueError as exc:
            raise AuronError(
                ErrorCode.VALIDATION_ERROR, "cursor is not a valid ISO-8601 timestamp"
            ) from exc
        query = query.where(WorkflowRun.created_at < before)
    query = query.order_by(WorkflowRun.created_at.desc()).limit(limit + 1)

    rows = list((await session.execute(query)).all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _cursor(rows[-1][0].created_at)

    run_ids = [run.id for run, _ in rows]
    attribution: dict[uuid.UUID, tuple[str | None, str | None]] = {}
    if run_ids:
        steps = (
            await session.execute(
                select(
                    WorkflowStep.run_id,
                    WorkflowStep.provider_type,
                    WorkflowStep.model_name,
                )
                .where(WorkflowStep.run_id.in_(run_ids))
                .order_by(WorkflowStep.run_id, WorkflowStep.sequence)
            )
        ).all()
        for run_id, provider_type, model_name in steps:
            # First step wins: every step of a healthy run carries the same attribution,
            # and the first one answers "what ran this" without a second round trip.
            attribution.setdefault(run_id, (provider_type, model_name))

    return [
        (run, title, *attribution.get(run.id, (None, None))) for run, title in rows
    ], next_cursor


async def load_run_bundle(
    session: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID
) -> tuple[
    WorkflowRun,
    Workflow,
    list[WorkflowStep],
    list[WorkflowSource],
    list[WorkflowReview],
    list[WorkflowApproval],
]:
    """Everything an export, a stream, or the run page needs, ownership checked."""
    run = await get_run(session, user_id, run_id)
    workflow = await session.get(Workflow, run.workflow_id)
    if workflow is None:  # pragma: no cover - cascade deletes runs with workflows
        raise NotFoundError("Run not found")
    steps = list(
        (
            await session.execute(
                select(WorkflowStep)
                .where(WorkflowStep.run_id == run.id)
                .order_by(WorkflowStep.sequence)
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
    reviews = list(
        (
            await session.execute(
                select(WorkflowReview)
                .where(WorkflowReview.run_id == run.id)
                .order_by(WorkflowReview.round)
            )
        )
        .scalars()
        .all()
    )
    approvals = list(
        (
            await session.execute(
                select(WorkflowApproval)
                .where(WorkflowApproval.run_id == run.id)
                .order_by(WorkflowApproval.created_at)
            )
        )
        .scalars()
        .all()
    )
    return run, workflow, steps, sources, reviews, approvals


async def request_cancel(
    session: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID
) -> WorkflowRun:
    """Set the cancel flag and record that the request was made (plan 11.3).

    The event is written here rather than in the engine because the request can arrive
    while no engine code is executing — waiting for a node boundary to log it would hide
    the request until after the thing it was asking to stop.
    """
    run = await get_run(session, user_id, run_id)
    if run.status in _TERMINAL_VALUES or run.cancel_requested_at is not None:
        return run

    if run.status == RunStatus.AWAITING_APPROVAL.value:
        # Nothing is running to observe the flag: the run is parked, and the only thing
        # that would read it is the resume that the request is meant to prevent. So the
        # parked run is cancelled here, and its checkpoint dropped so it cannot be resumed
        # afterwards.
        run.status = RunStatus.CANCELLED.value
        run.cancel_requested_at = datetime.now(UTC)
        run.completed_at = datetime.now(UTC)
        run.checkpoint_json = None
        run.error_code = ErrorCode.CANCELLED.value
        run.error_message = "cancelled while waiting for a decision"
        workflow = await session.get(Workflow, run.workflow_id)
        if workflow is not None:
            workflow.status = RunStatus.CANCELLED.value
        await session.commit()
        await session.refresh(run)
        await EventRecorder(session, run.id).emit(
            EventType.RUN_CANCELLED,
            message="cancelled while waiting for approval",
            metadata={"status": RunStatus.CANCELLED.value, "error_code": ErrorCode.CANCELLED.value},
        )
        return run

    run.cancel_requested_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(run)

    await EventRecorder(session, run.id).emit(
        EventType.RUN_CANCEL_REQUESTED,
        message="cancellation requested; it takes effect at the next node boundary",
        metadata={"status": run.status},
    )
    return run


async def list_events(
    session: AsyncSession, run_id: uuid.UUID, *, after: int = 0, limit: int = 500
) -> list[AgentEvent]:
    """The replay query: everything newer than the id the client last saw."""
    result = await session.execute(
        select(AgentEvent)
        .where(AgentEvent.run_id == run_id, AgentEvent.id > after)
        .order_by(AgentEvent.id)
        .limit(limit)
    )
    return list(result.scalars().all())


# --- human approval (plan 5.8) --------------------------------------------


async def decide_approval(
    session: AsyncSession,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    decision: str,
    note: str,
    settings: Settings,
    revision_draft_hash: str | None = None,
) -> tuple[WorkflowRun, asyncio.Task[None]]:
    """Record a human decision and continue the run from its checkpoint.

    The approval row is the authority, not the status column: the unique constraint on
    `run_id` is what stops a second decision landing while the first is still being
    applied, because the status only changes once the resumed engine reaches it.
    """
    run = await get_run(session, user_id, run_id)
    if RunStatus(run.status) is not RunStatus.AWAITING_APPROVAL:
        raise AuronError(
            ErrorCode.APPROVAL_NOT_PENDING,
            f"this run is {run.status}, not waiting for a decision",
            status_code=409,
        )
    if not run.checkpoint_json:
        # Awaiting approval with no checkpoint should be impossible; refusing to guess is
        # better than approving a run whose state was never written down.
        raise AuronError(
            ErrorCode.APPROVAL_NOT_PENDING,
            "this run has no saved state to continue from",
            status_code=409,
        )

    note = (note or "").strip()
    # A revision request with no reason is unactionable and a rejection with no reason is
    # unreviewable, so both are refused here rather than written down empty.
    if decision in ("revise", "reject") and not note:
        raise AuronError(
            ErrorCode.VALIDATION_ERROR,
            "a note is required when asking for a revision or rejecting a draft",
            status_code=422,
        )

    checkpoint = run.checkpoint_json or {}
    round_number = int((checkpoint.get("state") or {}).get("round") or 0)
    draft_hash = checkpoint.get("draft_hash")
    draft_preview = checkpoint.get("draft_preview")

    # The page may have been open while the draft changed underneath it. A decision that
    # names a different draft is refused rather than recorded against this one, because
    # the approval row is a claim about what the person actually read.
    #
    # Naming *no* draft is just as bad once a run has one: it would let a client approve
    # whatever happens to be in the checkpoint without ever seeing it. Parked runs always
    # carry a hash (_pause_for_approval writes it), so require the caller to echo it.
    if draft_hash is not None:
        if revision_draft_hash is None:
            raise AuronError(
                ErrorCode.VALIDATION_ERROR,
                "revision_draft_hash is required when deciding a parked draft",
                status_code=422,
            )
        if revision_draft_hash != draft_hash:
            raise AuronError(
                ErrorCode.CONFLICT,
                "the draft changed since it was displayed; reload the run before deciding",
                status_code=409,
            )

    session.add(
        WorkflowApproval(
            run_id=run.id,
            actor="human",
            decision=decision,
            note=note,
            round=round_number,
            draft_hash=draft_hash,
            draft_preview=draft_preview,
            revision_draft_hash=revision_draft_hash,
        )
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AuronError(
            ErrorCode.CONFLICT,
            "this run has already been decided",
            status_code=409,
        ) from None

    # Emitted before the resume task starts, so the log reads "decided" then the work the
    # decision caused, in that order, for anyone watching the stream.
    await EventRecorder(session, run.id).emit(
        EventType.APPROVAL_DECIDED,
        message=f"a person decided: {decision}",
        metadata={"decision": decision, "note": note, "round": round_number},
    )

    task = asyncio.create_task(execute_decision(run.id, settings, decision, note))
    _active_tasks.add(task)
    task.add_done_callback(_active_tasks.discard)
    return run, task


# --- creation -------------------------------------------------------------


def _effective_objective(payload) -> str:
    """What the agents are actually asked for.

    A blank objective is not an error: the title is the assignment, and any instructions
    sharpen it. The composed text is what gets stored, so the record shows the real prompt
    rather than leaving the objective empty and inventing it later at plan time.
    """
    if payload.objective:
        return payload.objective
    title = payload.title.strip()
    instructions = (payload.instructions or "").strip()
    if not instructions:
        return title
    return f"{title.rstrip('.')}. {instructions}"


async def create_workflow(
    session: AsyncSession, user: User, payload, settings: Settings
) -> Workflow:
    for provider_id, label in (
        (payload.primary_provider_id, "primary"),
        (payload.fallback_provider_id, "fallback"),
    ):
        if provider_id is None:
            continue
        config = await session.get(ProviderConfig, provider_id)
        if config is None or config.user_id != user.id:
            raise NotFoundError(f"The {label} provider configuration was not found")

    project_id = getattr(payload, "project_id", None)
    if project_id is not None:
        from app.services.projects import get_project

        await get_project(session, user.id, project_id)

    workflow = Workflow(
        user_id=user.id,
        project_id=project_id,
        title=payload.title.strip(),
        objective=_effective_objective(payload),
        instructions=(payload.instructions or "").strip() or None,
        status="draft",
        primary_provider_id=payload.primary_provider_id,
        fallback_provider_id=payload.fallback_provider_id,
    )
    session.add(workflow)
    await session.commit()
    await session.refresh(workflow)
    return workflow


# --- provider selection ---------------------------------------------------


async def _enabled_providers(session: AsyncSession, user_id: uuid.UUID) -> list[ProviderConfig]:
    result = await session.execute(
        select(ProviderConfig)
        .where(ProviderConfig.user_id == user_id, ProviderConfig.is_enabled.is_(True))
        .order_by(ProviderConfig.is_default.desc(), ProviderConfig.created_at)
    )
    own = list(result.scalars().all())
    if own:
        return own

    # Students do not configure API keys; fall back to platform-managed admin providers.
    owner = await session.get(User, user_id)
    if owner is None or getattr(owner, "role", "student") != "student":
        return []

    platform_result = await session.execute(
        select(ProviderConfig)
        .join(User, ProviderConfig.user_id == User.id)
        .where(User.role == "admin", ProviderConfig.is_enabled.is_(True))
        .order_by(ProviderConfig.is_default.desc(), ProviderConfig.created_at)
    )
    return list(platform_result.scalars().all())


def fallback_eligible(config: ProviderConfig) -> bool:
    """A provider may only serve as a fallback if its probe verified structured output.

    Plan 6.3: falling back to a model that cannot honour the output schema turns a
    recoverable provider outage into a corrupt run.
    """
    if not config.is_enabled:
        return False
    capabilities = config.last_test_capabilities_json or {}
    return config.last_test_ok is True and capabilities.get("structured_output") is True


async def select_provider_configs(
    session: AsyncSession, workflow: Workflow
) -> tuple[ProviderConfig, ProviderConfig | None]:
    candidates = await _enabled_providers(session, workflow.user_id)
    by_id = {config.id: config for config in candidates}

    primary = by_id.get(workflow.primary_provider_id) if workflow.primary_provider_id else None
    if primary is None:
        primary = next((config for config in candidates if config.is_default), None)
    if primary is None and candidates:
        primary = candidates[0]

    if primary is None:
        raise AuronError(
            ErrorCode.WORKFLOW_NOT_RUNNABLE,
            "No model provider is configured, so this workflow has nothing to run on. "
            "Add an OpenAI-compatible endpoint or a local Ollama runtime first.",
            status_code=409,
        )

    fallback: ProviderConfig | None = None
    if workflow.fallback_provider_id:
        explicit = by_id.get(workflow.fallback_provider_id)
        if explicit is not None and explicit.id != primary.id and fallback_eligible(explicit):
            fallback = explicit
    if fallback is None:
        fallback = next(
            (
                config
                for config in candidates
                if config.id != primary.id and fallback_eligible(config)
            ),
            None,
        )

    return primary, fallback


def build_resolver(
    primary: ProviderConfig, fallback: ProviderConfig | None, settings: Settings
) -> ProviderResolver:
    """One retry budget, not two: the engine's step loop owns retries (see engine).

    The resolver is given zero internal retries so `max_step_retries` is the total number
    of attempts rather than a multiplier applied on top of provider-level retries.
    """
    return ProviderResolver(
        primary=runtime.make_provider(primary, settings),
        fallback=runtime.make_provider(fallback, settings) if fallback is not None else None,
        policy=settings.fallback_policy,
        max_retries=0,
    )


# --- starting a run -------------------------------------------------------


async def _next_run_number(session: AsyncSession, workflow_id: uuid.UUID) -> int:
    result = await session.execute(
        select(WorkflowRun.run_number)
        .where(WorkflowRun.workflow_id == workflow_id)
        .order_by(WorkflowRun.run_number.desc())
        .limit(1)
    )
    latest = result.scalar_one_or_none()
    return int(latest or 0) + 1


async def tokens_spent_today(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Tokens this account has spent since 00:00 UTC, across every workflow it owns.

    Uses `created_at`, not `completed_at`: a run that is still going has already spent the
    tokens it reports, and a cap that only counts finished work lets a long run slip under
    it. Billed in + out because the operator pays for both.
    """
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = await session.execute(
        select(func.coalesce(func.sum(WorkflowRun.tokens_in + WorkflowRun.tokens_out), 0))
        .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
        .where(Workflow.user_id == user_id, WorkflowRun.created_at >= midnight)
    )
    return int(total.scalar_one())


async def _enforce_daily_cap(session: AsyncSession, user_id: uuid.UUID, settings: Settings) -> None:
    """Refuse a new run once today's spend has reached the configured ceiling (plan 7).

    A demo URL without this spends whatever a crawler or a forgotten browser tab can
    reach. The per-run budget bounds one run; nothing else bounds the twenty after it.
    """
    cap = settings.auron_daily_token_cap
    if cap <= 0:
        return
    spent = await tokens_spent_today(session, user_id)
    if spent >= cap:
        raise AuronError(
            ErrorCode.SPEND_CAP_REACHED,
            f"This account has reached its daily limit of {cap:,} tokens "
            f"({spent:,} used today, measured in UTC). It resets at 00:00 UTC.",
            status_code=409,
            details={"cap": cap, "spent": spent},
        )


async def start_run(
    session: AsyncSession,
    workflow: Workflow,
    *,
    idempotency_key: str | None,
    trigger: str = "initial",
    budget_overrides: dict[str, int] | None = None,
    request_text: str | None = None,
    settings: Settings,
) -> tuple[WorkflowRun, bool]:
    """Create a queued run, or return the one this idempotency key already created.

    A double-clicked Run button must not spend the budget twice, so the key is checked
    before anything else and stored with a unique constraint behind it. Two checks in
    this function are check-then-act: no active run, and no daily cap reached. They are
    serialized per account with an advisory lock; the partial unique index on
    `workflow_runs` is the database-level backstop for the first one.
    """
    # Captured before any rollback can expire the ORM instance.
    workflow_id = workflow.id
    user_id = workflow.user_id
    await _serialize_user_starts(session, user_id)

    if idempotency_key:
        existing = await session.execute(
            select(WorkflowRun).where(
                WorkflowRun.workflow_id == workflow_id,
                WorkflowRun.idempotency_key == idempotency_key,
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            return found, False

    active = await session.execute(
        select(WorkflowRun).where(
            WorkflowRun.workflow_id == workflow_id,
            WorkflowRun.status.notin_(_TERMINAL_VALUES),
        )
    )
    if active.scalars().first() is not None:
        raise AuronError(
            ErrorCode.RUN_ALREADY_ACTIVE,
            "This workflow already has a run in progress.",
            status_code=409,
        )

    # Refuse synchronously rather than queueing a run that cannot start. The engine
    # checks again before executing, because a provider can be deleted in between.
    await select_provider_configs(session, workflow)
    await _enforce_daily_cap(session, user_id, settings)

    budgets = Budgets.from_settings(settings, budget_overrides)
    for attempt in (1, 2):
        run = WorkflowRun(
            workflow_id=workflow_id,
            run_number=await _next_run_number(session, workflow_id),
            trigger=trigger,
            status=RunStatus.QUEUED.value,
            budgets_json=budgets.as_dict(),
            idempotency_key=idempotency_key,
            request_text=request_text,
        )
        session.add(run)
        try:
            await session.commit()
        except IntegrityError:
            # Two writers raced. The rollback released the advisory lock, so take it
            # again before re-reading; the winner has committed by the time the
            # constraint fires.
            await session.rollback()
            await _serialize_user_starts(session, user_id)
            if idempotency_key:
                existing = await session.execute(
                    select(WorkflowRun).where(
                        WorkflowRun.workflow_id == workflow_id,
                        WorkflowRun.idempotency_key == idempotency_key,
                    )
                )
                found = existing.scalar_one_or_none()
                if found is not None:
                    return found, False
            active = await session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.workflow_id == workflow_id,
                    WorkflowRun.status.notin_(_TERMINAL_VALUES),
                )
            )
            if active.scalars().first() is not None:
                raise AuronError(
                    ErrorCode.RUN_ALREADY_ACTIVE,
                    "This workflow already has a run in progress.",
                    status_code=409,
                ) from None
            if attempt == 2:
                raise AuronError(
                    ErrorCode.CONFLICT,
                    "Could not allocate a run number; try again.",
                    status_code=409,
                ) from None
            continue
        workflow.status = RunStatus.QUEUED.value
        if (
            request_text
            and is_placeholder_title(workflow.title)
            and not is_placeholder_title(request_text)
        ):
            workflow.title = smart_title(request_text)
        await session.commit()
        await session.refresh(run)
        return run, True

    raise AuronError(ErrorCode.INTERNAL, "run creation failed", status_code=500)


def launch_run(
    run_id: uuid.UUID,
    settings: Settings,
    *,
    mode: str = "auto",
    skill_slug: str | None = None,
) -> asyncio.Task[None]:
    task = asyncio.create_task(execute_run(run_id, settings, mode=mode, skill_slug=skill_slug))
    _active_tasks.add(task)
    task.add_done_callback(_active_tasks.discard)
    return task


# --- execution ------------------------------------------------------------


#: How much of the conversation history is carried into a follow-up. Long enough to
#: preserve the thread across multiple turns, short enough that earlier answers cannot
#: crowd out the new sources and the new question. Full earlier answers remain on their
#: own runs.
_MAX_PRIOR_ANSWER_CHARS = 6000
_MAX_OLDER_ANSWER_CHARS = 3000
_MAX_PRIOR_REQUEST_CHARS = 1200
_MAX_HISTORY_CHARS = 18000


def _clip(text: str, limit: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "…"


async def _run_objective(
    session: AsyncSession,
    run: WorkflowRun,
    workflow: Workflow,
    *,
    mode: str = "auto",
) -> str:
    """The objective this run's agents receive.

    An initial run uses the workflow objective unchanged. A follow-up is raw text, so it
    needs the earlier turns around it to be intelligible to agents that have never seen
    this conversation. The raw text stays in `request_text` for the chat; only the engine
    sees this composed version.
    """
    request = (run.request_text or "").strip()
    if not request:
        return workflow.objective

    priors = [
        prior
        for prior in (
            await session.execute(
                select(WorkflowRun)
                .where(
                    WorkflowRun.workflow_id == workflow.id,
                    WorkflowRun.run_number < run.run_number,
                    WorkflowRun.final_output.is_not(None),
                )
                .order_by(WorkflowRun.run_number.asc())
            )
        )
        .scalars()
        .all()
        if (prior.final_output or "").strip()
    ]
    if not priors:
        return request

    nl = chr(10)
    selected: list[str] = []
    used_chars = 0
    for index, prior in enumerate(reversed(priors)):
        is_latest = index == 0
        answer_limit = _MAX_PRIOR_ANSWER_CHARS if is_latest else _MAX_OLDER_ANSWER_CHARS
        prior_request = prior.request_text or workflow.objective
        block = (
            f"Turn {prior.run_number} — User:{nl}"
            + _clip(prior_request, _MAX_PRIOR_REQUEST_CHARS)
            + nl
            + nl
            + f"Turn {prior.run_number} — Assistant "
            "(earlier citation labels belong only to that turn):"
            + nl
            + _clip(prior.final_output or "", answer_limit)
        )
        if selected and used_chars + len(block) > _MAX_HISTORY_CHARS:
            break
        selected.append(block)
        used_chars += len(block)

    trimmed = len(selected) < len(priors)
    selected.reverse()

    sections = [
        "This is a follow-up in an ongoing conversation. Read the conversation history "
        "below and respond naturally in context; do not restart earlier tasks.",
    ]
    if trimmed:
        sections.append("(Earlier turns omitted for length.)")
    sections.extend(selected)
    sections.append(f"Follow-up request:{nl}" + request)
    if mode == "chat":
        sections.append(
            "Respond naturally and conversationally using the conversation history above. "
            "Do not fabricate citations or reuse citation labels from the earlier answer."
        )
    else:
        sections.append(
            "If web research is needed for this follow-up, retrieve fresh web sources and "
            "cite only the sources retrieved in this run. Do not reuse citation labels "
            "from the earlier answer. If this is a conversational follow-up that can be "
            "answered directly from the conversation history or general knowledge, answer "
            "directly without web search."
        )
    return (nl + nl).join(sections)


async def _conversation_history(
    session: AsyncSession, run: WorkflowRun, workflow: Workflow
) -> list[Message]:
    """Chronological alternating user/assistant messages for native multi-turn chat."""
    request = (run.request_text or "").strip()
    if not request:
        return []

    priors = [
        prior
        for prior in (
            await session.execute(
                select(WorkflowRun)
                .where(
                    WorkflowRun.workflow_id == workflow.id,
                    WorkflowRun.run_number < run.run_number,
                    WorkflowRun.final_output.is_not(None),
                )
                .order_by(WorkflowRun.run_number.asc())
            )
        )
        .scalars()
        .all()
        if (prior.final_output or "").strip()
    ]
    if not priors:
        return []

    pairs: list[tuple[str, str]] = []
    used_chars = 0
    for index, prior in enumerate(reversed(priors)):
        is_latest = index == 0
        answer_limit = _MAX_PRIOR_ANSWER_CHARS if is_latest else _MAX_OLDER_ANSWER_CHARS
        user_text = _clip(prior.request_text or workflow.objective, _MAX_PRIOR_REQUEST_CHARS)
        assistant_text = _clip(prior.final_output or "", answer_limit)
        size = len(user_text) + len(assistant_text)
        if pairs and used_chars + size > _MAX_HISTORY_CHARS:
            break
        pairs.append((user_text, assistant_text))
        used_chars += size

    pairs.reverse()
    messages: list[Message] = []
    for user_text, assistant_text in pairs:
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "assistant", "content": assistant_text})
    return messages


async def _build_engine(
    session: AsyncSession,
    run: WorkflowRun,
    workflow: Workflow,
    settings: Settings,
    *,
    mode: str = "auto",
    skill_slug: str | None = None,
) -> WorkflowEngine | None:
    """Assemble an engine, or record why the run cannot proceed.

    Shared by the first execution and by a resume after a human decision: a resumed run
    that used a different resolver, search backend, or budget than the original would not
    be a continuation of it.
    """
    budgets = Budgets.from_settings(settings, run.budgets_json)

    try:
        primary, fallback = await select_provider_configs(session, workflow)
    except AuronError as exc:
        run.status = RunStatus.FAILED.value
        run.error_code = exc.error_code.value
        run.error_message = exc.message
        run.completed_at = datetime.now(UTC)
        workflow.status = RunStatus.FAILED.value
        run.checkpoint_json = None
        await session.commit()
        return None

    search: SearchProvider | None
    search_error: SearchError | None = None
    try:
        search = runtime.make_search_provider(settings)
    except SearchError as exc:
        # Left None so the engine fails the research step with `search_unavailable`,
        # carrying this message into the run record where the user will look.
        logger.info("search provider unavailable for run %s: %s", run.id, exc)
        search, search_error = None, exc

    resolved_skill = await skill_service.resolve_skill(session, workflow.user_id, skill_slug)
    effective_mode = mode
    skill_instructions: str | None = None
    active_skill_slug: str | None = None
    if resolved_skill is not None:
        skill_instructions = resolved_skill.instructions
        active_skill_slug = resolved_skill.slug
        if mode == "auto" and resolved_skill.default_mode != "auto":
            effective_mode = resolved_skill.default_mode

    return WorkflowEngine(
        session,
        run=run,
        workflow=workflow,
        objective=await _run_objective(session, run, workflow, mode=effective_mode),
        current_request=(run.request_text or "").strip() or workflow.objective,
        history=await _conversation_history(session, run, workflow),
        budgets=budgets,
        resolver=build_resolver(primary, fallback, settings),
        search=search,
        settings=settings,
        search_unavailable_reason=str(search_error) if search_error else None,
        mode=effective_mode,
        skill_slug=active_skill_slug,
        skill_instructions=skill_instructions,
    )


async def _close_engine(engine: WorkflowEngine) -> None:
    """Release provider connection pools without masking the run's outcome."""
    try:
        await engine.resolver.aclose()
    except Exception:  # noqa: BLE001 - cleanup failure must not change the run result
        logger.warning(
            "could not close provider clients for run %s", engine.run.id, exc_info=True
        )


async def execute_run(
    run_id: uuid.UUID,
    settings: Settings,
    *,
    mode: str = "auto",
    skill_slug: str | None = None,
) -> None:
    """Run the graph in its own session, outside any request."""
    async with get_sessionmaker()() as session:
        run = await session.get(WorkflowRun, run_id)
        if run is None:
            logger.warning("run %s disappeared before it started", run_id)
            return
        workflow = await session.get(Workflow, run.workflow_id)
        if workflow is None:  # pragma: no cover - cascade deletes runs with workflows
            return

        engine = await _build_engine(
            session, run, workflow, settings, mode=mode, skill_slug=skill_slug
        )
        if engine is not None:
            try:
                await engine.execute()
            finally:
                await _close_engine(engine)


async def execute_decision(run_id: uuid.UUID, settings: Settings, decision: str, note: str) -> None:
    """Continue a run a person just decided on, in its own session."""
    async with get_sessionmaker()() as session:
        run = await session.get(WorkflowRun, run_id)
        if run is None:  # pragma: no cover - the row was committed before the task started
            return
        workflow = await session.get(Workflow, run.workflow_id)
        if workflow is None:  # pragma: no cover - cascade deletes runs with workflows
            return

        engine = await _build_engine(session, run, workflow, settings)
        if engine is not None:
            try:
                await engine.resume(decision, note)
            finally:
                await _close_engine(engine)


# --- startup recovery -----------------------------------------------------


async def recover_orphaned_runs(session: AsyncSession) -> list[uuid.UUID]:
    """Fail runs that were in flight when the process died (plan 11.4).

    Without this the UI shows a workflow "running" forever, which is a worse lie than
    an honest `interrupted`. There is no job queue in v1, so at startup any non-terminal
    run is by definition orphaned — with one exception, and it matters: a run parked at
    the human gate is *supposed* to outlive the process, which is why its state is written
    to the run row. Failing it on restart would mean the gate only works if nobody ever
    deploys. A parked run that already carries a decision is a different story: its resume
    was interrupted, and no further decision is possible, so it is failed like any other.
    """
    result = await session.execute(
        select(WorkflowRun).where(WorkflowRun.status.notin_(_TERMINAL_VALUES))
    )
    candidates = list(result.scalars().all())
    if not candidates:
        return []

    decided = {
        row
        for row in (
            await session.execute(
                select(WorkflowApproval.run_id).where(
                    WorkflowApproval.run_id.in_([run.id for run in candidates])
                )
            )
        )
        .scalars()
        .all()
    }
    orphans = [
        run
        for run in candidates
        if not (
            run.status == RunStatus.AWAITING_APPROVAL.value
            and run.checkpoint_json
            and run.id not in decided
        )
    ]
    if not orphans:
        logger.info("no orphaned runs; parked approvals left waiting")
        return []

    now = datetime.now(UTC)
    touched: list[uuid.UUID] = []
    for run in orphans:
        run.status = RunStatus.FAILED.value
        run.error_code = ErrorCode.INTERRUPTED.value
        run.error_message = "The server restarted while this run was in progress."
        run.completed_at = now
        run.checkpoint_json = None
        workflow = await session.get(Workflow, run.workflow_id)
        if workflow is not None:
            workflow.status = RunStatus.FAILED.value
        touched.append(run.id)

    await session.commit()

    for run in orphans:
        # Recorded as an event too, so a client that opens the monitor on an interrupted
        # run sees why it stopped instead of a run with a status and no explanation.
        await EventRecorder(session, run.id).emit(
            EventType.RUN_FAILED,
            message="the server restarted while this run was in progress",
            metadata={
                "status": RunStatus.FAILED.value,
                "error_code": ErrorCode.INTERRUPTED.value,
            },
        )

    logger.warning("marked %d interrupted run(s) as failed: %s", len(touched), touched)
    return touched
