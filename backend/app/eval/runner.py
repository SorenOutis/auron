"""Running the golden set.

The suite drives the *product*, not a shortcut past it: each task becomes a real workflow,
a real run started the way the API starts one, and the real engine executes it. If the
suite called the agents directly it would keep passing after the run lifecycle broke,
which is most of what there is to measure.

An eval run is not a user's run. It is awaited in-process instead of launched as a
background task so the suite stays sequential — five real runs share one provider, one
search key, and one rate limit, and firing them concurrently would measure throttling
rather than quality.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import Settings
from app.db.models import ProviderConfig, User
from app.eval.checks import CheckContext, SourceSummary
from app.eval.judge import ModelJudge
from app.eval.scoring import (
    EvalReport,
    RubricVerdict,
    TaskResult,
    meets_expectations,
    score_task,
)
from app.eval.tasks import GoldenTask, load_tasks
from app.schemas.workflow import WorkflowCreate
from app.services.workflows import create_workflow, execute_run, load_run_bundle, start_run
from app.workflows import runtime
from app.workflows.states import TERMINAL_STATUSES

TERMINAL = {status.value for status in TERMINAL_STATUSES}


async def default_judge(
    maker: async_sessionmaker[AsyncSession], user: User, settings: Settings
) -> ModelJudge | None:
    """Judge with the account's default provider — the same model that wrote the drafts."""
    async with maker() as session:
        config = (
            await session.execute(
                select(ProviderConfig)
                .where(ProviderConfig.user_id == user.id, ProviderConfig.is_enabled.is_(True))
                .order_by(ProviderConfig.is_default.desc(), ProviderConfig.created_at)
                .limit(1)
            )
        ).scalar_one_or_none()
        if config is None:
            return None
        provider = runtime.make_provider(config, settings)
    return ModelJudge(provider)


async def run_task(
    task: GoldenTask,
    *,
    maker: async_sessionmaker[AsyncSession],
    user: User,
    settings: Settings,
    judge: ModelJudge | None = None,
) -> TaskResult:
    async with maker() as session:
        workflow = await create_workflow(
            session,
            user,
            WorkflowCreate(
                title=f"Eval — {task.title}",
                objective=task.objective,
                instructions="This is an evaluation run. Follow the plan as usual.",
            ),
            settings,
        )
        run, _created = await start_run(
            session,
            workflow,
            idempotency_key=f"eval-{task.id}-{uuid.uuid4().hex[:12]}",
            settings=settings,
        )
        run_id = run.id

    started = time.monotonic()
    await execute_run(run_id, settings)
    duration = time.monotonic() - started

    async with maker() as session:
        run, _workflow, steps, sources, _reviews, _approvals = await load_run_bundle(
            session, user.id, run_id
        )
        deliverable = run.final_output or ""
        findings = [dict(item) for item in (run.findings_json or [])]
        context = CheckContext(
            deliverable=deliverable,
            sources=[
                SourceSummary(source_id=item.source_id, title=item.title or "", url=item.url)
                for item in sources
            ],
            findings=findings,
            status=run.status,
        )
        judged: dict[str, RubricVerdict] = {}
        if judge is not None:
            titles = [item.title or item.url for item in sources]
            for item in task.judged_items:
                judged[item.id] = await judge.verdict(task, item, deliverable, titles)

    result = TaskResult(
        task_id=task.id,
        title=task.title,
        status=run.status,
        score=0.0,
        passed_expectations=False,
        run_id=str(run_id),
        # Every step records which model answered it; the first non-empty one is enough
        # to name the suite, and it is a fact from the run rather than a CLI assumption.
        model_name=next((step.model_name for step in steps if step.model_name), None),
        provider_type=next((step.provider_type for step in steps if step.provider_type), None),
        fallback_used=bool(run.fallback_used),
        error_code=run.error_code,
        duration_s=duration,
        tokens_in=run.tokens_in or 0,
        tokens_out=run.tokens_out or 0,
        steps=len(steps),
        sources=len(sources),
        findings={
            severity: sum(1 for item in findings if item.get("severity") == severity)
            for severity in ("high", "medium", "low")
        },
        notes=[str(note) for note in (run.warnings_json or [])],
    )
    if run.error_message:
        result.notes.append(run.error_message)
    if run.fallback_used:
        result.notes.append(
            "the run fell back to another provider mid-flight, so this task was measured "
            "on a model other than the configured one"
        )

    result.score, result.items = score_task(task, context=context, judged=judged)
    if run.status not in task.expectations.allowed_statuses:
        result.notes.append(
            f"run ended {run.status}, which this task does not accept: "
            "the rubric was scored against whatever it produced"
        )
    result.passed_expectations = meets_expectations(task, result)
    return result


async def run_suite(
    *,
    label: str,
    maker: async_sessionmaker[AsyncSession],
    user: User,
    settings: Settings,
    tasks: list[GoldenTask] | None = None,
    use_judge: bool = True,
    judge: ModelJudge | None = None,
    suite: str = "golden-v1",
    on_task=None,
) -> EvalReport:
    """Run every golden task in order and return the report (nothing is stored here)."""
    chosen = tasks if tasks is not None else load_tasks()
    active_judge = judge
    if use_judge and active_judge is None:
        active_judge = await default_judge(maker, user, settings)

    results: list[TaskResult] = []
    # Only close a judge this function created; a caller-supplied judge belongs to
    # the caller and may be reused across suites.
    owned_judge = use_judge and judge is None and active_judge is not None
    try:
        for task in chosen:
            result = await run_task(
                task,
                maker=maker,
                user=user,
                settings=settings,
                judge=active_judge,
            )
            results.append(result)
            if on_task is not None:
                on_task(result)
    finally:
        if owned_judge and active_judge is not None:
            await active_judge.aclose()

    report = EvalReport(
        label=label,
        suite=suite,
        results=results,
        created_at=datetime.now(UTC).isoformat(),
    )
    if not use_judge:
        report.notes.append(
            "judged rubric items did not run, so their weight scored zero; "
            "compare only against reports produced with the same setting"
        )
    if use_judge and active_judge is None:
        report.notes.append("no provider was available to judge, so judged items scored zero")
    return report


__all__ = ["TERMINAL", "default_judge", "run_suite", "run_task"]
