"""Budgets and rate limits, measured rather than assumed (plan Phase 6).

Every limit in `Budgets` exists to stop a runaway spend, and a limit that is never exceeded
in a test is a limit nobody knows works. So each test here *reaches* a ceiling and asserts
three things: the run stops, it stops with the right error code, and it says so in its event
log. The third one matters because a run that dies on a budget with no line in the record
is indistinguishable from one that crashed.

The rate limiter is in-process and shared by every request in the app, so these tests set
its limit deliberately and clear its history rather than hammering the real ceiling.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import func, select
from workflow_stack import (
    DEFAULT_SCRIPT,
    ScriptedProvider,
    create_workflow,
    stack_lifecycle,
    start_run,
    wait_for_terminal,
)

from app.core.ratelimit import SlidingWindowLimiter
from app.core.settings import Settings
from app.db.models import ProviderConfig, WorkflowRun

pytestmark = pytest.mark.integration


class SlowProvider(ScriptedProvider):
    """A provider that takes time, so a wallclock ceiling is reachable in a test."""

    def __init__(self, *args, delay_s: float = 0.4, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.delay_s = delay_s

    async def complete(self, *args, **kwargs):
        await asyncio.sleep(self.delay_s)
        return await super().complete(*args, **kwargs)


def slow_factory(built: list) -> callable:
    def factory(config: ProviderConfig, _settings: Settings) -> SlowProvider:
        provider = SlowProvider(
            config_id=config.id,
            model_name=config.model_name,
            provider_type="openai" if config.provider_type == "openai" else "ollama",
            script=DEFAULT_SCRIPT,
        )
        built.append(provider)
        return provider

    return factory


async def _events(client, run_id: str) -> list[dict]:
    response = await client.get(f"/api/runs/{run_id}/events/replay", params={"limit": 200})
    assert response.status_code == 200, response.text
    body = response.json()
    return body if isinstance(body, list) else body["events"]


# --- budgets --------------------------------------------------------------


async def test_a_wallclock_ceiling_stops_the_run_and_is_recorded():
    built: list = []
    async with (
        stack_lifecycle(provider_factory=slow_factory(built)) as stack,
        stack.client() as client,
    ):
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"], budgets={"max_wallclock_seconds": 1})
        assert started.status_code == 202, started.text
        run = await wait_for_terminal(client, started.json()["run"]["id"])
        events = await _events(client, run["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "timeout"
    assert run["budgets_json"]["max_wallclock_seconds"] == 1
    # It stopped partway through, not at the end: there is a next step it never began.
    assert len(run["steps"]) < 4
    budget_events = [event for event in events if event["type"] == "budget.exceeded"]
    assert budget_events, "a run that dies on a budget must say so in its log"
    assert budget_events[0]["data"]["error_code"] == "timeout"


async def test_the_source_budget_caps_what_research_retrieves():
    async with stack_lifecycle() as stack, stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"], budgets={"max_sources_per_run": 2})
        run = await wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] in {"completed", "completed_with_findings"}
    assert run["budgets_json"]["max_sources_per_run"] == 2
    assert 1 <= len(run["sources"]) <= 2


async def test_a_retryable_failure_is_retried_within_the_step_budget_not_beyond_it():
    """`max_step_retries` is a total attempt count, and the record shows the attempts."""

    class FlakyProvider(ScriptedProvider):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            self.failures_left = 1

        async def complete(self, *args, **kwargs):
            if self.failures_left > 0:
                self.failures_left -= 1
                from app.providers.base import ErrorClass, ProviderError

                raise ProviderError(ErrorClass.CONNECTION, "injected blip")
            return await super().complete(*args, **kwargs)

    built: list = []

    def factory(config, _settings):
        provider = FlakyProvider(
            config_id=config.id, model_name=config.model_name, script=DEFAULT_SCRIPT
        )
        built.append(provider)
        return provider

    async with stack_lifecycle(provider_factory=factory) as stack, stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])
        events = await _events(client, run["id"])

    assert run["status"] in {"completed", "completed_with_findings"}
    retries = [event for event in events if event["type"] == "step.retrying"]
    assert len(retries) == 1
    assert retries[0]["data"]["attempt"] == 2
    # The step that recovered says how many attempts it took.
    orchestrator = next(step for step in run["steps"] if step["step_key"] == "orchestrator")
    assert orchestrator["attempt"] == 2


async def test_a_retry_budget_of_zero_fails_the_run_on_the_first_provider_error():
    class AlwaysFailing(ScriptedProvider):
        async def complete(self, *args, **kwargs):
            from app.providers.base import ErrorClass, ProviderError

            raise ProviderError(ErrorClass.CONNECTION, "injected outage")

    def factory(config, _settings):
        return AlwaysFailing(
            config_id=config.id, model_name=config.model_name, script=DEFAULT_SCRIPT
        )

    async with stack_lifecycle(provider_factory=factory) as stack, stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"], budgets={"max_step_retries": 1})
        run = await wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed"
    assert run["error_code"] == "provider_connection"
    assert len(run["steps"]) == 1


# --- rate limits ----------------------------------------------------------


async def test_the_run_endpoint_refuses_a_burst_and_creates_no_run_for_the_refused_request():
    from app.api.routes.workflows import start_limiter

    original = start_limiter.limit
    start_limiter.limit = 2
    start_limiter._hits.clear()
    try:
        async with stack_lifecycle() as stack, stack.client() as client:
            workflow = await create_workflow(client)
            first = await start_run(client, workflow["id"])
            assert first.status_code == 202, first.text
            # Wait for it to finish so the "already active" check is not what answers.
            await wait_for_terminal(client, first.json()["run"]["id"])

            second = await start_run(client, workflow["id"])
            assert second.status_code == 202, second.text
            await wait_for_terminal(client, second.json()["run"]["id"])

            third = await start_run(client, workflow["id"])

            async with stack.maker() as session:
                from sqlalchemy import func, select

                count = (
                    await session.execute(
                        select(func.count())
                        .select_from(WorkflowRun)
                        .where(WorkflowRun.workflow_id == workflow["id"])
                    )
                ).scalar_one()
    finally:
        start_limiter.limit = original
        start_limiter._hits.clear()

    assert third.status_code == 429
    body = third.json()
    assert body["error_code"] == "rate_limited"
    assert body["details"]["retry_after_s"] >= 1
    # Two runs were allowed; the refused request did not create a third row.
    assert count == 2


# --- the deployed spend cap ----------------------------------------------


async def test_the_daily_cap_refuses_a_new_run_and_creates_no_row():
    """The cap a public demo needs: the per-run budget does not bound the next run."""
    async with stack_lifecycle() as stack, stack.client() as client:
        workflow = await create_workflow(client)

        # Spend something first, with the cap disabled, so the test does not depend on
        # guessing what a scripted reply costs.
        first = await start_run(client, workflow["id"])
        assert first.status_code == 202, first.text
        await wait_for_terminal(client, first.json()["run"]["id"])

        async with stack.maker() as session:
            spent = (
                (
                    await session.execute(
                        select(WorkflowRun.tokens_in + WorkflowRun.tokens_out).where(
                            WorkflowRun.workflow_id == uuid.UUID(workflow["id"])
                        )
                    )
                )
                .scalars()
                .all()
            )
        spent_total = sum(spent)
        # A cap test on a fixture that spends nothing proves nothing.
        assert spent_total > 0

        original_cap = stack.settings.auron_daily_token_cap
        stack.settings.auron_daily_token_cap = spent_total  # exactly at the ceiling
        try:
            refused = await start_run(client, workflow["id"])
        finally:
            stack.settings.auron_daily_token_cap = original_cap

        async with stack.maker() as session:
            count = (
                await session.execute(
                    select(func.count())
                    .select_from(WorkflowRun)
                    .where(WorkflowRun.workflow_id == uuid.UUID(workflow["id"]))
                )
            ).scalar_one()

    assert refused.status_code == 409
    body = refused.json()
    assert body["error_code"] == "spend_cap_reached"
    # The message has to name both numbers: an operator told "limit reached" without them
    # cannot tell a breached cap from a broken one.
    assert f"{spent_total:,}" in body["message"]
    assert body["details"] == {"cap": spent_total, "spent": spent_total}
    assert count == 1


async def test_a_run_still_going_counts_against_the_cap():
    """Found by mutation testing: counting only completed runs lets a long run slip under.

    The spend a running run has already incurred is real, so `created_at` is the column that
    matters. This test marks an existing run as still going and gives it tokens, which is
    what a long run looks like from the outside.
    """
    async with stack_lifecycle() as stack, stack.client() as client:
        first = await create_workflow(client, objective="Sit in progress.")
        second = await create_workflow(client, objective="Try while that one is going.")

        started = await start_run(client, first["id"])
        run_id = started.json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        # Put the run back in flight, with spend, but no completed_at — exactly the state
        # the cap must still count.
        async with stack.maker() as session:
            row = (
                await session.execute(
                    select(WorkflowRun).where(WorkflowRun.id == uuid.UUID(run_id))
                )
            ).scalar_one()
            row.status = "researching"
            row.completed_at = None
            row.tokens_in = 900
            row.tokens_out = 100
            await session.commit()

        original_cap = stack.settings.auron_daily_token_cap
        stack.settings.auron_daily_token_cap = 500
        try:
            refused = await start_run(client, second["id"])
        finally:
            stack.settings.auron_daily_token_cap = original_cap

    assert refused.status_code == 409
    body = refused.json()
    assert body["error_code"] == "spend_cap_reached"
    assert body["details"]["spent"] >= 1000


async def test_the_cap_is_per_account_not_per_workflow():
    """Spending in one workflow must count against the cap in another."""
    async with stack_lifecycle() as stack, stack.client() as client:
        first_workflow = await create_workflow(client, objective="Spend here.")
        second_workflow = await create_workflow(client, objective="Try to spend here.")

        started = await start_run(client, first_workflow["id"])
        await wait_for_terminal(client, started.json()["run"]["id"])

        original_cap = stack.settings.auron_daily_token_cap
        stack.settings.auron_daily_token_cap = 1
        try:
            refused = await start_run(client, second_workflow["id"])
        finally:
            stack.settings.auron_daily_token_cap = original_cap

        async with stack.maker() as session:
            leftover = (
                await session.execute(
                    select(func.count())
                    .select_from(WorkflowRun)
                    .where(WorkflowRun.workflow_id == uuid.UUID(second_workflow["id"]))
                )
            ).scalar_one()

    assert refused.status_code == 409
    assert refused.json()["error_code"] == "spend_cap_reached"
    assert leftover == 0


async def test_a_zero_cap_means_no_cap():
    async with stack_lifecycle() as stack, stack.client() as client:
        workflow = await create_workflow(client)
        stack.settings.auron_daily_token_cap = 0
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])

    assert started.status_code == 202
    assert run["status"].startswith("completed")


async def test_the_limiter_counts_per_account_not_globally():
    limiter = SlidingWindowLimiter(limit=1, window_s=60)
    limiter.check("account-a")

    # A second account is unaffected by the first one's usage.
    limiter.check("account-b")


async def test_the_limiter_forgets_requests_once_the_window_passes():
    limiter = SlidingWindowLimiter(limit=1, window_s=10)
    limiter.check("account-a", now=100.0)
    limiter.check("account-a", now=111.0)
