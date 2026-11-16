"""End-to-end workflow tests against a real PostgreSQL (plan 14.3, 14.4).

Unlike the other integration tests, these **commit**. A run executes in a background
task on its own connection, so it cannot see rows sitting in a rolled-back outer
transaction — testing the real path means writing real rows and cleaning them up
afterwards by deleting the account (every table cascades from `users`).

Everything runs on `FakeProvider` and `FakeSearchProvider` injected through
`app.workflows.runtime`. Nothing here reaches the network.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.core.settings import Settings, get_settings
from app.db.models import ProviderConfig, User, Workflow, WorkflowRun, WorkflowStep
from app.db.session import dispose_engine
from app.main import create_app
from app.providers.base import ErrorClass
from app.providers.fake import FakeProvider
from app.search.base import SearchError
from app.search.fake import FakeSearchProvider
from app.services.workflows import execute_run, recover_orphaned_runs
from app.workflows import runtime
from app.workflows.states import TERMINAL_STATUSES

pytestmark = pytest.mark.integration

TERMINAL = {status.value for status in TERMINAL_STATUSES}

PLAN_JSON = json.dumps(
    {
        "objective_restated": "Explain nitrate levels in Riverdale's water supply.",
        "include_analysis": True,
        "include_fact_check": True,
        "include_review": True,
        "output_format": "markdown",
        "max_revision_rounds": 2,
        "notes": "Accuracy carries consequences here.",
    }
)
RESEARCH_JSON = json.dumps(
    {
        "summary": "Sources agree nitrate averages 4.1 mg/L, below the limit.",
        "findings": [
            {
                "claim": "Average nitrate was 4.1 mg/L in 2025.",
                "source_ids": ["S1"],
                "confidence": "high",
            },
            {
                "claim": "Buffer strips cut runoff by roughly a third.",
                "source_ids": ["S2"],
                "confidence": "medium",
            },
        ],
        "warnings": [],
        "status": "completed",
    }
)
WRITER_JSON = json.dumps(
    {
        "title": "Nitrate in Riverdale's water",
        "markdown": "# Nitrate in Riverdale's water\n\nAverage nitrate was 4.1 mg/L [S1]. "
        "Buffer strips reduce runoff [S2].\n",
        "warnings": [],
        "status": "completed",
    }
)


@dataclass
class Stack:
    settings: Settings
    app: FastAPI
    maker: async_sessionmaker[AsyncSession]
    user: User
    primary: ProviderConfig
    fallback: ProviderConfig | None
    engine: object

    def client(self, user: User | None = None) -> AsyncClient:
        self.app.dependency_overrides[get_current_user] = lambda: user or self.user
        return AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")


@pytest.fixture
async def stack() -> AsyncIterator[Stack]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async with maker() as session:
        user = User(
            id=uuid.uuid4(),
            name="Workflow Owner",
            email=f"wf-{uuid.uuid4().hex[:8]}@auron.local",
            password_hash=hash_password("unused"),
        )
        primary = ProviderConfig(
            user_id=user.id,
            provider_type="openai",
            display_name="Primary",
            base_url="https://primary.invalid/v1",
            model_name="primary-model",
            is_enabled=True,
            is_default=True,
        )
        fallback = ProviderConfig(
            user_id=user.id,
            provider_type="ollama",
            display_name="Backup",
            base_url="http://backup.invalid:11434",
            model_name="backup-model",
            is_enabled=True,
            # Only eligible because a probe verified structured output (plan 6.3).
            last_test_at=datetime.now(UTC),
            last_test_ok=True,
            last_test_capabilities_json={"structured_output": True},
        )
        # Flush the account first: the providers carry a plain `user_id` rather than a
        # relationship, so SQLAlchemy has no dependency edge to order the inserts by.
        session.add(user)
        await session.flush()
        session.add_all([primary, fallback])
        await session.commit()
        await session.refresh(user)
        await session.refresh(primary)
        await session.refresh(fallback)

    def provider_factory(config: ProviderConfig, _settings: Settings) -> FakeProvider:
        return FakeProvider(
            config_id=config.id,
            provider_type="openai" if config.provider_type == "openai" else "ollama",
            model_name=config.model_name,
            responses=[PLAN_JSON, RESEARCH_JSON, WRITER_JSON],
        )

    runtime.set_factories(provider=provider_factory, search=lambda _s: FakeSearchProvider())

    app = create_app(settings, seed=False)
    app.dependency_overrides[get_settings] = lambda: settings

    try:
        yield Stack(
            settings=settings,
            app=app,
            maker=maker,
            user=user,
            primary=primary,
            fallback=fallback,
            engine=engine,
        )
    finally:
        async with maker() as session:
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        runtime.reset_factories()
        # `app.db.session` caches its engine in an lru_cache, and the engine is bound to
        # the event loop that created it. Without this, the next test's background task
        # reuses connections from this test's (now closed) loop and asyncpg raises
        # "Event loop is closed" during teardown.
        await dispose_engine()
        await engine.dispose()


async def _create_workflow(client: AsyncClient, **overrides) -> dict:
    payload = {
        "title": "Explain Riverdale nitrate",
        "objective": "Explain nitrate levels in Riverdale's water supply and what drives them.",
        "instructions": None,
        **overrides,
    }
    response = await client.post("/api/workflows", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _start_run(client: AsyncClient, workflow_id: str, key: str | None = None, **body):
    return await client.post(
        f"/api/workflows/{workflow_id}/run",
        headers={"Idempotency-Key": key or str(uuid.uuid4())},
        json=body or None,
    )


async def _wait_for_terminal(client: AsyncClient, run_id: str, budget_s: float = 20.0) -> dict:
    deadline = time.monotonic() + budget_s
    last: dict = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in TERMINAL:
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(f"run did not terminate in {budget_s}s; last state: {last.get('status')}")


# --- the happy path -------------------------------------------------------


async def test_full_run_completes_with_provider_attribution(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        assert started.status_code == 202, started.text
        run_id = started.json()["run"]["id"]
        assert started.json()["created"] is True

        run = await _wait_for_terminal(client, run_id)

    assert run["status"] == "completed", run
    assert run["error_code"] is None
    assert run["tokens_out"] > 0

    # The deliverable, and the citation that makes it checkable.
    assert run["final_output"] is not None
    assert "[S1]" in run["final_output"]

    # Every step names the provider row and model that produced it.
    assert [step["step_key"] for step in run["steps"]] == ["orchestrator", "research", "writer.r0"]
    for step in run["steps"]:
        assert step["status"] == "completed"
        assert step["provider_config_id"] == str(stack.primary.id)
        assert step["model_name"] == "primary-model"
        assert step["agent_version"]

    # The plan is persisted, and its optional branches are masked because this build
    # does not implement them yet — recorded, not silently dropped.
    assert run["plan_json"]["include_fact_check"] is False
    orchestrator_step = run["steps"][0]
    assert any(
        "does not implement" in warning for warning in orchestrator_step["output_json"]["warnings"]
    )

    # Sources are Auron's, numbered by Auron, hashed for audit.
    assert [source["source_id"] for source in run["sources"]] == ["S1", "S2", "S3", "S4"]
    for source in run["sources"]:
        assert len(source["content_hash"]) == 64
        assert source["url"].startswith("https://example.org/")
        assert source["source_metadata_json"]["characters"] > 0

    # Citation audit ran in code, not by asking a model.
    writer_step = run["steps"][-1]
    citations = writer_step["output_json"]["citations"]
    assert citations["markers"] == ["S1", "S2"]
    assert citations["unknown"] == []


async def test_workflow_list_and_detail_reflect_the_run(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        await _wait_for_terminal(client, started.json()["run"]["id"])

        listed = await client.get("/api/workflows")
        detail = await client.get(f"/api/workflows/{workflow['id']}")

    assert listed.status_code == 200
    entry = next(item for item in listed.json()["items"] if item["id"] == workflow["id"])
    assert entry["status"] == "completed"

    body = detail.json()
    assert len(body["runs"]) == 1
    assert body["runs"][0]["status"] == "completed"


# --- idempotency ----------------------------------------------------------


async def test_replayed_idempotency_key_returns_the_existing_run(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        key = str(uuid.uuid4())

        first = await _start_run(client, workflow["id"], key=key)
        second = await _start_run(client, workflow["id"], key=key)

    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["created"] is False
    assert first.json()["run"]["id"] == second.json()["run"]["id"]

    async with stack.maker() as session:
        runs = (
            await session.execute(
                select(WorkflowRun).where(WorkflowRun.workflow_id == uuid.UUID(workflow["id"]))
            )
        ).scalars().all()
    assert len(runs) == 1, "a replayed key must not create a second run"


async def test_start_requires_an_idempotency_key(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        response = await client.post(f"/api/workflows/{workflow['id']}/run", json=None)

    assert response.status_code == 422
    assert response.json()["error_code"] == "validation_error"
    assert "Idempotency-Key" in response.json()["message"]


async def test_second_start_is_refused_while_a_run_is_active(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)

        # A run row that is not terminal, without launching it.
        async with stack.maker() as session:
            session.add(
                WorkflowRun(
                    workflow_id=uuid.UUID(workflow["id"]),
                    run_number=1,
                    trigger="initial",
                    status="planning",
                    budgets_json={},
                )
            )
            await session.commit()

        response = await _start_run(client, workflow["id"])

    assert response.status_code == 409
    assert response.json()["error_code"] == "run_already_active"


# --- failure paths --------------------------------------------------------


async def test_run_without_a_search_provider_fails_visibly(stack: Stack):
    def no_search(_settings):
        raise SearchError("TAVILY_API_KEY is not set", error_class=ErrorClass.INVALID_CONFIG)

    runtime.set_factories(
        provider=runtime.get_provider_factory(),
        search=no_search,
    )

    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "search_unavailable"
    assert "TAVILY_API_KEY" in run["error_message"]
    # The failure belongs to the research step, and it says so there.
    failed_step = next(step for step in run["steps"] if step["step_key"] == "research")
    assert failed_step["status"] == "failed"
    assert failed_step["error_code"] == "search_unavailable"


async def test_run_without_any_provider_refuses_to_start(stack: Stack):
    other = User(
        id=uuid.uuid4(),
        name="No Providers",
        email=f"empty-{uuid.uuid4().hex[:8]}@auron.local",
        password_hash=hash_password("unused"),
    )
    async with stack.maker() as session:
        session.add(other)
        await session.commit()

    try:
        async with stack.client(user=other) as client:
            workflow = await _create_workflow(client)
            response = await _start_run(client, workflow["id"])
        assert response.status_code == 409
        assert response.json()["error_code"] == "workflow_not_runnable"
    finally:
        async with stack.maker() as session:
            await session.execute(delete(User).where(User.id == other.id))
            await session.commit()


async def test_step_budget_is_enforced(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"], budgets={"max_steps": 1})
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "step_budget_exceeded"
    assert run["budgets_json"]["max_steps"] == 1
    # The budget that applied is the one captured at start, not today's settings.
    assert len(run["steps"]) == 1


async def test_token_ceiling_is_enforced(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"], budgets={"max_tokens_per_workflow": 5})
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "budget_exceeded"


async def test_schema_failure_fails_the_run_and_keeps_the_raw_reply(stack: Stack):
    # A provider that returns prose for every call cannot satisfy any schema, and the
    # repair attempt fails the same way.
    runtime.set_factories(
        provider=lambda config, _s: FakeProvider(
            config_id=config.id,
            model_name=config.model_name,
            responses=["I would rather not answer in JSON."] * 8,
        ),
        search=lambda _s: FakeSearchProvider(),
    )

    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "schema_validation"

    # The orchestrator survives its own schema failure (plan 5.1 falls back to the
    # default plan), so the step that fails is research.
    step = next(item for item in run["steps"] if item["error_code"] == "schema_validation")
    assert step["step_key"] == "research"
    # The unparseable reply is kept verbatim so the failure can be debugged later.
    assert step["output_json"]["raw"] == "I would rather not answer in JSON."


async def test_primary_outage_falls_back_and_records_it(stack: Stack):
    def provider_factory(config: ProviderConfig, _settings: Settings) -> FakeProvider:
        model = "primary-model" if config.model_name == "primary-model" else "backup-model"
        return FakeProvider(
            config_id=config.id,
            model_name=model,
            responses=[PLAN_JSON, RESEARCH_JSON, WRITER_JSON],
            # Only the primary is down, and only for its first call.
            fail_with=ErrorClass.CONNECTION,
            fail_times=1 if model == "primary-model" else 0,
        )

    runtime.set_factories(provider=provider_factory, search=lambda _s: FakeSearchProvider())

    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "completed", run
    assert run["fallback_used"] is True

    first = run["steps"][0]
    assert first["fallback_triggered"] is True
    assert "connection" in first["fallback_reason"]
    assert first["model_name"] == "backup-model"
    assert first["provider_config_id"] == str(stack.fallback.id)


async def test_transient_failure_retries_the_same_step_without_duplicating_it(stack: Stack):
    def flaky(config: ProviderConfig, _settings: Settings) -> FakeProvider:
        return FakeProvider(
            config_id=config.id,
            model_name=config.model_name,
            responses=[PLAN_JSON, RESEARCH_JSON, WRITER_JSON],
            fail_with=ErrorClass.CONNECTION,
            fail_times=1,
        )

    runtime.set_factories(provider=flaky, search=lambda _s: FakeSearchProvider())

    async with stack.client() as client:
        workflow = await _create_workflow(client)
        # No fallback provider on this workflow, and the configured one is ineligible
        # anyway once the factory makes the primary flaky: the step retries instead.
        started = await _start_run(client, workflow["id"])
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "completed", run
    orchestrator_step = run["steps"][0]
    assert orchestrator_step["attempt"] >= 2
    # A retry updates the row; the (run_id, step_key) unique constraint proves it.
    keys = [step["step_key"] for step in run["steps"]]
    assert len(keys) == len(set(keys))


async def test_ineligible_fallback_is_not_used(stack: Stack):
    async with stack.maker() as session:
        config = await session.get(ProviderConfig, stack.fallback.id)
        # A provider that never passed the structured-output probe must not be trusted
        # with a schema even when it is up (plan 6.3).
        config.last_test_capabilities_json = {"structured_output": False}
        await session.commit()

    def provider_factory(config: ProviderConfig, _settings: Settings) -> FakeProvider:
        return FakeProvider(
            config_id=config.id,
            model_name=config.model_name,
            responses=[PLAN_JSON, RESEARCH_JSON, WRITER_JSON],
            fail_with=ErrorClass.CONNECTION,
            fail_times=10 if config.id == stack.primary.id else 0,
        )

    runtime.set_factories(provider=provider_factory, search=lambda _s: FakeSearchProvider())

    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "provider_connection"
    assert run["fallback_used"] is False


# --- cancellation and recovery -------------------------------------------


async def test_cancellation_is_observed_at_a_node_boundary(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)

    async with stack.maker() as session:
        run = WorkflowRun(
            workflow_id=uuid.UUID(workflow["id"]),
            run_number=1,
            trigger="initial",
            status="queued",
            budgets_json={"max_steps": 12},
            # Cancelled before it starts: the first node boundary must notice.
            cancel_requested_at=datetime.now(UTC),
        )
        session.add(run)
        await session.commit()
        run_id = run.id

    await execute_run(run_id, stack.settings)

    async with stack.maker() as session:
        stored = await session.get(WorkflowRun, run_id)
        assert stored is not None
        assert stored.status == "cancelled"
        assert stored.completed_at is not None


async def test_orphaned_runs_are_failed_at_startup(stack: Stack):
    async with stack.maker() as session:
        workflow = Workflow(
            user_id=stack.user.id,
            title="Interrupted",
            objective="A task whose server went away mid-run.",
            status="researching",
        )
        session.add(workflow)
        await session.flush()
        run = WorkflowRun(
            workflow_id=workflow.id,
            run_number=1,
            trigger="initial",
            status="researching",
            budgets_json={},
        )
        session.add(run)
        await session.commit()
        run_id = run.id

        touched = await recover_orphaned_runs(session)
        assert run_id in touched

        await session.refresh(run)
        await session.refresh(workflow)
        assert run.status == "failed"
        assert run.error_code == "interrupted"
        assert "restarted" in run.error_message
        assert workflow.status == "failed"


# --- ownership ------------------------------------------------------------


async def test_another_account_cannot_read_the_run(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run_id = started.json()["run"]["id"]
        await _wait_for_terminal(client, run_id)

    intruder = User(
        id=uuid.uuid4(),
        name="Intruder",
        email=f"intruder-{uuid.uuid4().hex[:8]}@auron.local",
        password_hash=hash_password("unused"),
    )
    async with stack.maker() as session:
        session.add(intruder)
        await session.commit()

    try:
        async with stack.client(user=intruder) as client:
            run_response = await client.get(f"/api/runs/{run_id}")
            workflow_response = await client.get(f"/api/workflows/{workflow['id']}")

        # 404 rather than 403: confirming the id exists is itself a leak.
        assert run_response.status_code == 404
        assert workflow_response.status_code == 404
        assert run_response.json()["error_code"] == "not_found"
    finally:
        async with stack.maker() as session:
            await session.execute(delete(User).where(User.id == intruder.id))
            await session.commit()


async def test_steps_are_written_once_per_key(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run_id = started.json()["run"]["id"]
        await _wait_for_terminal(client, run_id)

    async with stack.maker() as session:
        steps = (
            await session.execute(
                select(WorkflowStep).where(WorkflowStep.run_id == uuid.UUID(run_id))
            )
        ).scalars().all()

    assert len(steps) == 3
    assert {step.step_key for step in steps} == {"orchestrator", "research", "writer.r0"}
