"""End-to-end workflow tests against a real PostgreSQL (plan 14.3, 14.4).

Unlike the other integration tests, these **commit**. A run executes in a background
task on its own connection, so it cannot see rows sitting in a rolled-back outer
transaction — testing the real path means writing real rows and cleaning them up
afterwards by deleting the account (every table cascades from `users`).

The stack itself lives in `workflow_stack.py`, because the event, export, and history
tests need the identical fixture.

Everything runs on `FakeProvider` and `FakeSearchProvider` injected through
`app.workflows.runtime`. Nothing here reaches the network.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select
from workflow_stack import (
    ScriptedProvider,
    Stack,
)
from workflow_stack import (
    create_workflow as _create_workflow,
)
from workflow_stack import (
    start_run as _start_run,
)
from workflow_stack import (
    wait_for_terminal as _wait_for_terminal,
)

from app.core.security import hash_password
from app.core.settings import Settings
from app.db.models import (
    AgentEvent,
    ProviderConfig,
    User,
    Workflow,
    WorkflowRun,
    WorkflowStep,
)
from app.providers.base import ErrorClass
from app.providers.fake import FakeProvider
from app.search.base import SearchError
from app.search.fake import FakeSearchProvider
from app.services.watchdog import fail_stale_runs
from app.services.workflows import execute_run, recover_orphaned_runs
from app.workflows import runtime

pytestmark = pytest.mark.integration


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
    assert [step["step_key"] for step in run["steps"]] == [
        "orchestrator",
        "research",
        "analysis",
        "writer.r0",
        "fact_check.r0",
        "review.r0",
    ]
    for step in run["steps"]:
        assert step["status"] == "completed"
        assert step["provider_config_id"] == str(stack.primary.id)
        assert step["model_name"] == "primary-model"
        assert step["agent_version"]

    # The plan is persisted, and every branch it asks for now runs.
    assert run["plan_json"]["include_fact_check"] is True
    assert run["plan_json"]["include_review"] is True
    orchestrator_step = run["steps"][0]
    assert orchestrator_step["output_json"]["implemented_nodes"] == [
        "analysis",
        "fact_check",
        "review",
    ]
    # The fact check came back clean, so the run is a plain success.
    assert run["findings"] == []
    assert [review["verdict"] for review in run["reviews"]] == ["approve"]

    # Sources are Auron's, numbered by Auron, hashed for audit.
    assert [source["source_id"] for source in run["sources"]] == ["S1", "S2", "S3", "S4"]
    for source in run["sources"]:
        assert len(source["content_hash"]) == 64
        assert source["url"].startswith("https://example.org/")
        assert source["source_metadata_json"]["characters"] > 0

    # Citation audit ran in code, not by asking a model.
    writer_step = next(step for step in run["steps"] if step["agent_name"] == "writer")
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


# --- conversations --------------------------------------------------------


async def test_a_follow_up_is_the_next_turn_in_the_same_conversation(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        first = await _start_run(client, workflow["id"])
        await _wait_for_terminal(client, first.json()["run"]["id"])

        follow_up = await _start_run(
            client, workflow["id"], message="What about queueing delay at the uplink?"
        )
        assert follow_up.status_code == 202, follow_up.text
        assert follow_up.json()["run"]["run_number"] == 2
        # The chat displays this text as the second user turn.
        assert follow_up.json()["run"]["request_text"] == (
            "What about queueing delay at the uplink?"
        )

        second = await _wait_for_terminal(client, follow_up.json()["run"]["id"])
        detail = await client.get(f"/api/workflows/{workflow['id']}")

    assert second["status"] == "completed"
    body = detail.json()
    # Newest first: the reader sees one conversation, not a second workflow.
    assert [run["run_number"] for run in body["runs"]] == [2, 1]
    assert body["runs"][0]["request_text"] == "What about queueing delay at the uplink?"
    assert body["runs"][1]["request_text"] is None
    assert body["runs"][1]["status"] == "completed"


async def test_a_follow_up_hands_the_agents_the_earlier_turn(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        first = await _start_run(client, workflow["id"])
        first_run = await _wait_for_terminal(client, first.json()["run"]["id"])

        request = "How does that change during an uplink stall?"
        follow_up = await _start_run(client, workflow["id"], message=request)
        second = await _wait_for_terminal(client, follow_up.json()["run"]["id"])

    async with stack.maker() as session:
        step = await session.scalar(
            select(WorkflowStep)
            .where(WorkflowStep.run_id == uuid.UUID(second["id"]))
            .where(WorkflowStep.step_key == "orchestrator")
        )

    assert step is not None and step.input_json is not None
    objective = step.input_json["objective"]
    # The agent has never seen this conversation, so the composed objective carries the
    # question already answered and the new one; "that" needs a referent.
    assert request in objective
    assert request in objective.split("Follow-up request:")[1]
    assert first_run["final_output"].strip()[:200] in objective
    # Fresh evidence for this turn, not a reuse of the earlier run's labels.
    assert "Do not reuse citation labels from the earlier answer" in objective


async def test_a_multi_turn_follow_up_includes_all_earlier_turns(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client, title="hello", objective=None)
        first = await _start_run(client, workflow["id"])
        first_run = await _wait_for_terminal(client, first.json()["run"]["id"])

        second_msg = "My favorite color is cobalt blue."
        follow_up_2 = await _start_run(client, workflow["id"], message=second_msg)
        second_run = await _wait_for_terminal(client, follow_up_2.json()["run"]["id"])

        third_msg = "What was my first message and favorite color?"
        follow_up_3 = await _start_run(client, workflow["id"], message=third_msg)
        third_run = await _wait_for_terminal(client, follow_up_3.json()["run"]["id"])

    async with stack.maker() as session:
        step = await session.scalar(
            select(WorkflowStep)
            .where(WorkflowStep.run_id == uuid.UUID(third_run["id"]))
            .where(WorkflowStep.step_key == "orchestrator")
        )

    assert step is not None and step.input_json is not None
    objective = step.input_json["objective"]
    turn_1_pos = objective.index("Turn 1 — User:")
    turn_2_pos = objective.index("Turn 2 — User:")
    follow_up_pos = objective.index("Follow-up request:")
    assert turn_1_pos < turn_2_pos < follow_up_pos
    assert "hello" in objective[turn_1_pos:turn_2_pos]
    assert first_run["final_output"].strip()[:100] in objective[turn_1_pos:turn_2_pos]
    assert second_msg in objective[turn_2_pos:follow_up_pos]
    assert second_run["final_output"].strip()[:100] in objective[turn_2_pos:follow_up_pos]
    assert third_msg in objective[follow_up_pos:]


# --- paging and input validation -----------------------------------------


async def test_malformed_cursors_are_refused(stack: Stack):
    async with stack.client() as client:
        for path in ("/api/workflows?cursor=not-a-date", "/api/runs?cursor=not-a-date"):
            response = await client.get(path)
            assert response.status_code == 400, response.text
            assert response.json()["error_code"] == "validation_error"
            assert "ISO-8601" in response.json()["message"]


async def test_workflow_history_cursor_round_trips(stack: Stack):
    async with stack.client() as client:
        first = await _create_workflow(client, title="First question")
        second = await _create_workflow(client, title="Second question")

        page = await client.get("/api/workflows", params={"limit": 1})
        assert page.status_code == 200, page.text
        assert [item["id"] for item in page.json()["items"]] == [second["id"]]
        cursor = page.json()["next_cursor"]
        assert cursor

        rest = await client.get("/api/workflows", params={"limit": 1, "cursor": cursor})

    assert rest.status_code == 200, rest.text
    assert [item["id"] for item in rest.json()["items"]] == [first["id"]]


async def test_creating_with_an_unknown_provider_is_refused(stack: Stack):
    async with stack.client() as client:
        for field, label in (
            ("primary_provider_id", "primary"),
            ("fallback_provider_id", "fallback"),
        ):
            response = await client.post(
                "/api/workflows",
                json={
                    "title": "Explain Riverdale nitrate",
                    "objective": "Explain the river.",
                    field: str(uuid.uuid4()),
                },
            )
            assert response.status_code == 404, response.text
            assert f"The {label} provider configuration was not found" in response.text


async def test_cancelling_a_finished_run_is_a_no_op(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

        response = await client.post(f"/api/runs/{run['id']}/cancel")
        after = (await client.get(f"/api/runs/{run['id']}")).json()

    assert response.status_code == 200, response.text
    assert response.json()["cancellation_requested"] is False
    assert after["status"] == "completed"
    assert after["cancel_requested_at"] is None
    assert after["final_output"] == run["final_output"]


# --- deletion -------------------------------------------------------------


async def test_deleting_a_conversation_removes_its_runs_and_record(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(client, workflow["id"])
        await _wait_for_terminal(client, started.json()["run"]["id"])

        response = await client.delete(f"/api/workflows/{workflow['id']}")
        detail = await client.get(f"/api/workflows/{workflow['id']}")
        listed = await client.get("/api/workflows")

    assert response.status_code == 204
    assert detail.status_code == 404
    assert all(item["id"] != workflow["id"] for item in listed.json()["items"])

    async with stack.maker() as session:
        assert await session.get(Workflow, uuid.UUID(workflow["id"])) is None
        run_ids = list(
            (
                await session.execute(
                    select(WorkflowRun.id).where(
                        WorkflowRun.workflow_id == uuid.UUID(workflow["id"])
                    )
                )
            )
            .scalars()
            .all()
        )
        step_ids = list(
            (
                await session.execute(
                    select(WorkflowStep.id).where(WorkflowStep.run_id.in_(run_ids))
                )
            )
            .scalars()
            .all()
        )
    assert run_ids == []
    assert step_ids == []


async def test_deleting_a_conversation_is_refused_while_a_run_is_active(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        async with stack.maker() as session:
            session.add(
                WorkflowRun(
                    workflow_id=uuid.UUID(workflow["id"]),
                    run_number=1,
                    status="planning",
                    trigger="initial",
                )
            )
            await session.commit()

        response = await client.delete(f"/api/workflows/{workflow['id']}")

    assert response.status_code == 409
    assert "Cancel it before deleting" in response.text


async def test_a_parked_conversation_can_be_discarded_without_a_decision(stack: Stack):
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        async with stack.maker() as session:
            session.add(
                WorkflowRun(
                    workflow_id=uuid.UUID(workflow["id"]),
                    run_number=1,
                    status="awaiting_approval",
                    trigger="initial",
                )
            )
            await session.commit()

        response = await client.delete(f"/api/workflows/{workflow['id']}")

    assert response.status_code == 204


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
            (
                await session.execute(
                    select(WorkflowRun).where(WorkflowRun.workflow_id == uuid.UUID(workflow["id"]))
                )
            )
            .scalars()
            .all()
        )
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
        role="admin",
        status="active",
        email_verified_at=datetime.now(UTC),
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


async def test_token_ceiling_counts_input_and_output_tokens(stack: Stack):
    # FakeProvider reports 10 in + 20 out per call. A ceiling of 25 is above the first
    # step's output alone, so an output-only check would let the run continue; the whole
    # point of the documented ceiling is that it counts 30.
    async with stack.client() as client:
        workflow = await _create_workflow(client)
        started = await _start_run(
            client, workflow["id"], budgets={"max_tokens_per_workflow": 25}
        )
        run = await _wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "budget_exceeded"
    assert len(run["steps"]) == 1
    assert "30 used" in (run["error_message"] or "")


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
        return ScriptedProvider(
            config_id=config.id,
            model_name=model,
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
        return ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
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
    assert len(keys) == 6


async def test_ineligible_fallback_is_not_used(stack: Stack):
    async with stack.maker() as session:
        config = await session.get(ProviderConfig, stack.fallback.id)
        # A provider that never passed the structured-output probe must not be trusted
        # with a schema even when it is up (plan 6.3).
        config.last_test_capabilities_json = {"structured_output": False}
        await session.commit()

    def provider_factory(config: ProviderConfig, _settings: Settings) -> FakeProvider:
        return ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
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


# --- the watchdog ---------------------------------------------------------


async def test_a_run_that_stops_recording_progress_is_failed(stack: Stack):
    """Recovery only runs at boot. A task that dies while the process stays up leaves the
    chat turn saying "working" forever, so the sweep has to end that run itself."""
    async with stack.maker() as session:
        workflow = Workflow(
            user_id=stack.user.id,
            title="Stalled",
            objective="A task whose background task silently vanished.",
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
            created_at=datetime.now(UTC) - timedelta(minutes=90),
            started_at=datetime.now(UTC) - timedelta(minutes=90),
        )
        session.add(run)
        await session.commit()
        run_id = run.id

        touched = await fail_stale_runs(session, stale_after_seconds=1800)
        assert run_id in touched

        await session.refresh(run)
        await session.refresh(workflow)
        assert run.status == "failed"
        assert run.error_code == "interrupted"
        assert "stopped reporting progress" in run.error_message
        assert run.completed_at is not None
        assert workflow.status == "failed"

        # The record has to explain itself too: a failed run whose monitor shows nothing
        # gives the reader a status with no reason.
        event = await session.scalar(
            select(AgentEvent)
            .where(AgentEvent.run_id == run_id, AgentEvent.event_type == "run.failed")
            .order_by(AgentEvent.id.desc())
        )
        assert event is not None
        assert "no progress" in (event.message or "")


async def test_a_slow_run_is_not_mistaken_for_a_dead_one(stack: Stack):
    """The threshold is measured from the newest activity, not the start: a run that has
    been going for hours but is still finishing steps must survive the sweep."""
    async with stack.maker() as session:
        workflow = Workflow(
            user_id=stack.user.id,
            title="Slow",
            objective="A long task that is still moving.",
            status="writing",
        )
        session.add(workflow)
        await session.flush()
        run = WorkflowRun(
            workflow_id=workflow.id,
            run_number=1,
            trigger="initial",
            status="writing",
            budgets_json={},
            created_at=datetime.now(UTC) - timedelta(hours=3),
            started_at=datetime.now(UTC) - timedelta(hours=3),
        )
        session.add(run)
        await session.flush()
        session.add(
            WorkflowStep(
                run_id=run.id,
                sequence=1,
                step_key="writer.r0",
                agent_name="writer",
                status="running",
                started_at=datetime.now(UTC) - timedelta(minutes=1),
            )
        )
        await session.commit()

        assert await fail_stale_runs(session, stale_after_seconds=1800) == []


async def test_a_parked_run_is_never_stale(stack: Stack):
    """Waiting for a person is not a stall, even after hours."""
    async with stack.maker() as session:
        workflow = Workflow(
            user_id=stack.user.id,
            title="Parked",
            objective="Waiting on a decision.",
            status="awaiting_approval",
        )
        session.add(workflow)
        await session.flush()
        run = WorkflowRun(
            workflow_id=workflow.id,
            run_number=1,
            trigger="initial",
            status="awaiting_approval",
            budgets_json={},
            checkpoint_json={"state": {}},
            created_at=datetime.now(UTC) - timedelta(hours=5),
            started_at=datetime.now(UTC) - timedelta(hours=5),
        )
        session.add(run)
        await session.commit()

        assert await fail_stale_runs(session, stale_after_seconds=1800) == []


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
            (
                await session.execute(
                    select(WorkflowStep).where(WorkflowStep.run_id == uuid.UUID(run_id))
                )
            )
            .scalars()
            .all()
        )

    # Six nodes, one row each: the unique (run_id, step_key) constraint proves a
    # retried or revisited node never inserts a second row.
    assert len(steps) == 6
    assert {step.step_key for step in steps} == {
        "orchestrator",
        "research",
        "analysis",
        "writer.r0",
        "fact_check.r0",
        "review.r0",
    }


# --- the objective is optional --------------------------------------------


async def test_a_workflow_without_an_objective_takes_its_title_as_the_objective(stack: Stack):
    async with stack.client() as client:
        response = await client.post("/api/workflows", json={"title": "Computer programming Java"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["objective"] == "Computer programming Java"

    # The stored value is what the planner will be handed, so the record and the prompt
    # cannot drift apart: there is no second, invisible objective.
    async with stack.maker() as session:
        stored = await session.get(Workflow, uuid.UUID(body["id"]))
    assert stored is not None
    assert stored.objective == "Computer programming Java"


async def test_instructions_join_the_title_when_the_objective_is_blank(stack: Stack):
    async with stack.client() as client:
        response = await client.post(
            "/api/workflows",
            json={
                "title": "Computer programming Java.",
                "objective": "   ",
                "instructions": "A syllabus for beginners, 600 words.",
            },
        )

    assert response.status_code == 201, response.text
    # One sentence, not a title glued to a fragment with two full stops.
    assert response.json()["objective"] == (
        "Computer programming Java. A syllabus for beginners, 600 words."
    )


async def test_a_short_objective_is_refused_rather_than_silently_expanded(stack: Stack):
    async with stack.client() as client:
        response = await client.post("/api/workflows", json={"title": "Java", "objective": "Java"})

    assert response.status_code == 422, response.text
    assert "at least 10 characters" in response.text


async def test_a_blank_title_is_refused(stack: Stack):
    async with stack.client() as client:
        response = await client.post("/api/workflows", json={"title": "   "})

    assert response.status_code == 422, response.text
