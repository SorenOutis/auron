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

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuronError, ErrorCode, NotFoundError
from app.core.settings import Settings
from app.db.models import ProviderConfig, User, Workflow, WorkflowRun
from app.db.session import get_sessionmaker
from app.providers.resolver import ProviderResolver
from app.search import SearchError
from app.search.base import SearchProvider
from app.workflows import runtime
from app.workflows.engine import Budgets, WorkflowEngine
from app.workflows.states import TERMINAL_STATUSES, RunStatus

logger = logging.getLogger(__name__)

_TERMINAL_VALUES = tuple(status.value for status in TERMINAL_STATUSES)

#: Keeps a reference to in-flight run tasks so they are not garbage collected mid-run.
_active_tasks: set[asyncio.Task[None]] = set()


# --- lookups --------------------------------------------------------------


async def list_workflows(
    session: AsyncSession, user_id: uuid.UUID, *, limit: int = 20, cursor: str | None = None
) -> tuple[list[Workflow], str | None]:
    query = select(Workflow).where(Workflow.user_id == user_id)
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
        next_cursor = rows[-1].created_at.isoformat()
    return rows, next_cursor


async def get_workflow(
    session: AsyncSession, user_id: uuid.UUID, workflow_id: uuid.UUID
) -> Workflow:
    workflow = await session.get(Workflow, workflow_id)
    if workflow is None or workflow.user_id != user_id:
        raise NotFoundError("Workflow not found")
    return workflow


async def get_run(session: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> WorkflowRun:
    run = await session.get(WorkflowRun, run_id)
    if run is None:
        raise NotFoundError("Run not found")
    workflow = await session.get(Workflow, run.workflow_id)
    if workflow is None or workflow.user_id != user_id:
        raise NotFoundError("Run not found")
    return run


# --- creation -------------------------------------------------------------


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

    workflow = Workflow(
        user_id=user.id,
        title=payload.title.strip(),
        objective=payload.objective.strip(),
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
    return list(result.scalars().all())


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


async def start_run(
    session: AsyncSession,
    workflow: Workflow,
    *,
    idempotency_key: str | None,
    trigger: str = "initial",
    budget_overrides: dict[str, int] | None = None,
    settings: Settings,
) -> tuple[WorkflowRun, bool]:
    """Create a queued run, or return the one this idempotency key already created.

    A double-clicked Run button must not spend the budget twice, so the key is checked
    before anything else and stored with a unique constraint behind it.
    """
    if idempotency_key:
        existing = await session.execute(
            select(WorkflowRun).where(
                WorkflowRun.workflow_id == workflow.id,
                WorkflowRun.idempotency_key == idempotency_key,
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            return found, False

    active = await session.execute(
        select(WorkflowRun).where(
            WorkflowRun.workflow_id == workflow.id,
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

    budgets = Budgets.from_settings(settings, budget_overrides)
    for attempt in (1, 2):
        run = WorkflowRun(
            workflow_id=workflow.id,
            run_number=await _next_run_number(session, workflow.id),
            trigger=trigger,
            status=RunStatus.QUEUED.value,
            budgets_json=budgets.as_dict(),
            idempotency_key=idempotency_key,
        )
        session.add(run)
        try:
            await session.commit()
        except IntegrityError:
            # Two concurrent requests picked the same run_number; the unique constraint
            # is the authority, not the SELECT above.
            await session.rollback()
            if attempt == 2:
                raise AuronError(
                    ErrorCode.CONFLICT, "Could not allocate a run number; try again.",
                    status_code=409,
                ) from None
            continue
        workflow.status = RunStatus.QUEUED.value
        await session.commit()
        await session.refresh(run)
        return run, True

    raise AuronError(ErrorCode.INTERNAL, "run creation failed", status_code=500)


def launch_run(run_id: uuid.UUID, settings: Settings) -> asyncio.Task[None]:
    task = asyncio.create_task(execute_run(run_id, settings))
    _active_tasks.add(task)
    task.add_done_callback(_active_tasks.discard)
    return task


# --- execution ------------------------------------------------------------


async def execute_run(run_id: uuid.UUID, settings: Settings) -> None:
    """Run the graph in its own session, outside any request."""
    async with get_sessionmaker()() as session:
        run = await session.get(WorkflowRun, run_id)
        if run is None:
            logger.warning("run %s disappeared before it started", run_id)
            return
        workflow = await session.get(Workflow, run.workflow_id)
        if workflow is None:  # pragma: no cover - cascade deletes runs with workflows
            return

        budgets = Budgets.from_settings(settings, run.budgets_json)

        try:
            primary, fallback = await select_provider_configs(session, workflow)
        except AuronError as exc:
            run.status = RunStatus.FAILED.value
            run.error_code = exc.error_code.value
            run.error_message = exc.message
            run.completed_at = datetime.now(UTC)
            workflow.status = RunStatus.FAILED.value
            await session.commit()
            return

        search: SearchProvider | None
        search_error: SearchError | None = None
        try:
            search = runtime.make_search_provider(settings)
        except SearchError as exc:
            # Left None so the engine fails the research step with `search_unavailable`,
            # carrying this message into the run record where the user will look.
            logger.info("search provider unavailable for run %s: %s", run_id, exc)
            search, search_error = None, exc

        engine = WorkflowEngine(
            session,
            run=run,
            workflow=workflow,
            budgets=budgets,
            resolver=build_resolver(primary, fallback, settings),
            search=search,
            settings=settings,
            search_unavailable_reason=str(search_error) if search_error else None,
        )
        await engine.execute()


# --- startup recovery -----------------------------------------------------


async def recover_orphaned_runs(session: AsyncSession) -> list[uuid.UUID]:
    """Fail runs that were in flight when the process died (plan 11.4).

    Without this the UI shows a workflow "running" forever, which is a worse lie than
    an honest `interrupted`. There is no job queue in v1, so at startup any non-terminal
    run is by definition orphaned.
    """
    result = await session.execute(
        select(WorkflowRun).where(WorkflowRun.status.notin_(_TERMINAL_VALUES))
    )
    orphans = list(result.scalars().all())
    if not orphans:
        return []

    now = datetime.now(UTC)
    touched: list[uuid.UUID] = []
    for run in orphans:
        run.status = RunStatus.FAILED.value
        run.error_code = ErrorCode.INTERRUPTED.value
        run.error_message = "The server restarted while this run was in progress."
        run.completed_at = now
        workflow = await session.get(Workflow, run.workflow_id)
        if workflow is not None:
            workflow.status = RunStatus.FAILED.value
        touched.append(run.id)

    await session.commit()
    logger.warning("marked %d interrupted run(s) as failed: %s", len(touched), touched)
    return touched
