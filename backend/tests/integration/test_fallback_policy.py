"""The fallback policy, observed at the level of a run.

`tests/test_fallback.py` proves the resolver's rules in isolation: which error classes may
switch providers, how many retries precede a switch, what the combined failure says. What it
cannot prove is the outcome a person sees after a run — that a connection blip still delivers
a draft, that a rejected key stops the run instead of quietly spending someone else's quota,
and that the failure is recorded rather than inferred.

All three of these were drilled by hand against the live gateway before this file existed.
A drill that lives in a conversation is not a guarantee, so here is the same matrix, offline,
with a fallback that is configured, eligible, and proves it was never used.
"""

from __future__ import annotations

import uuid

import pytest

from app.providers.base import ErrorClass
from app.providers.fake import FakeProvider
from app.workflows import runtime
from tests.integration.workflow_stack import (
    ScriptedProvider,
    Stack,
    create_workflow,
    start_run,
    wait_for_terminal,
)

pytestmark = pytest.mark.integration


def _factory(stack: Stack, failures: dict[uuid.UUID, tuple[ErrorClass, int]], **scripts):
    """One provider per config, keyed by config id, so a test can count the calls it got."""
    made: dict[uuid.UUID, FakeProvider] = {}

    def build(config, _settings):
        provider = ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
            fail_with=failures.get(config.id, (None, 0))[0],
            fail_times=failures.get(config.id, (None, 0))[1],
            **scripts,
        )
        made[config.id] = provider
        return provider

    return build, made


@pytest.fixture(autouse=True)
def _search_is_fake():
    runtime.set_factories(
        search=lambda _s: __import__(
            "app.search.fake", fromlist=["FakeSearchProvider"]
        ).FakeSearchProvider()
    )


async def test_an_auth_failure_fails_the_run_instead_of_asking_the_fallback(stack: Stack):
    """A rejected key is a configuration decision, not an outage.

    Spreading it to the fallback would deliver a draft while the operator believes their
    primary is working, and it would bill a second provider to hide a 401.
    """
    build, made = _factory(stack, {stack.primary.id: (ErrorClass.AUTH, 99)})
    runtime.set_factories(provider=build)

    async with stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed", run
    assert run["error_code"] == "provider_auth", run
    assert run["fallback_used"] is False
    # The fallback existed and was eligible; the policy is what kept it quiet.
    assert made[stack.fallback.id].calls == []
    assert all(step["provider_config_id"] != str(stack.fallback.id) for step in run["steps"])


async def test_a_schema_failure_fails_the_run_instead_of_asking_the_fallback(stack: Stack):
    """A model that cannot hold a schema will not hold it on the second provider either.

    Retrying there would spend the backup's budget on the same malformed reply and call the
    result progress. The failing step keeps the raw reply instead.
    """
    prose = "I would rather not answer in JSON." * 1

    made: dict[uuid.UUID, FakeProvider] = {}

    def build(config, _settings):
        if config.id == stack.primary.id:
            provider = FakeProvider(
                config_id=config.id,
                model_name=config.model_name,
                responses=[prose] * 20,
            )
        else:
            provider = ScriptedProvider(config_id=config.id, model_name=config.model_name)
        made[config.id] = provider
        return provider

    runtime.set_factories(provider=build)

    async with stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])

    assert run["status"] == "failed", run
    assert run["error_code"] == "schema_validation", run
    assert run["fallback_used"] is False
    assert made[stack.fallback.id].calls == [], (
        "the fallback was asked to hold a schema that had already failed"
    )


async def test_when_the_fallback_fails_too_the_run_says_so(stack: Stack):
    """Two failures are two facts. Reporting only the second hides which provider is down.

    With no diagnostic trail, "the run failed" is indistinguishable from a bug in the
    engine — and the engine already knows the difference.
    """
    build, made = _factory(
        stack,
        {
            stack.primary.id: (ErrorClass.CONNECTION, 99),
            stack.fallback.id: (ErrorClass.CONNECTION, 99),
        },
    )
    runtime.set_factories(provider=build)

    async with stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])
        replay = await client.get(f"/api/runs/{run['id']}/events/replay")

    assert run["status"] == "failed", run
    # Both were tried: the fallback is not a decoration on the config page.
    assert made[stack.fallback.id].calls, "the fallback was never attempted"
    message = (run["error_message"] or "").lower()
    assert "fallback" in message, run["error_message"]

    # ...and the record says so, in three places, because a run that reached for the
    # backup and found it down is a different situation from one that never tried.
    failed = next(step for step in run["steps"] if step["status"] == "failed")
    assert failed["fallback_triggered"] is True
    assert "connection" in failed["fallback_reason"]
    events = replay.json()
    switched = [event for event in events if event["type"] == "provider.switched"]
    assert switched, [event["type"] for event in events]
    # The wording matters: an event claiming the fallback answered would be a lie about
    # the one thing this run has to report.
    assert "failed" in switched[0]["message"].lower(), switched[0]["message"]

    # `fallback_used` keeps its meaning: output came from the fallback. Nothing was
    # delivered here, so the run does not claim the backup answered it.
    assert run["fallback_used"] is False
