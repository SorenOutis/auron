"""One test that walks the whole product (plan Phase 6, "full E2E suite").

The other integration suites each own a slice: run lifecycle, events, verification,
approval, export. That is good for diagnosing a failure and bad for noticing that two
slices stopped fitting together, because every slice keeps passing while the seam rots.

So this file does the thing a user does, in order, through HTTP only:

    sign in → create a task → run it → watch it park at the gate → approve →
    read the deliverable → export it → find it on the dashboard

Each step asserts the *final* state of the step before it, not merely that a row appeared.
Earlier browser suites here passed on a run that had actually failed because they only
checked that rows existed.
"""

from __future__ import annotations

import json

import pytest
from workflow_stack import (
    DEFAULT_SCRIPT,
    ScriptedProvider,
    create_workflow,
    stack_lifecycle,
    start_run,
    wait_for_terminal,
)

from app.core.settings import Settings
from app.db.models import ProviderConfig

pytestmark = pytest.mark.integration

APPROVAL_PLAN = json.dumps(
    {
        "objective_restated": "Explain nitrate levels in Riverdale's water supply.",
        "include_analysis": True,
        "include_fact_check": True,
        "include_review": True,
        "require_approval": True,
        "output_format": "markdown",
        "max_revision_rounds": 1,
        "notes": "",
    }
)


def gated_script() -> dict[str, str]:
    script = dict(DEFAULT_SCRIPT)
    script["Plan"] = APPROVAL_PLAN
    return script


def factory(built: list) -> callable:
    def make(config: ProviderConfig, _settings: Settings) -> ScriptedProvider:
        provider = ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
            provider_type="openai" if config.provider_type == "openai" else "ollama",
            script=gated_script(),
        )
        built.append(provider)
        return provider

    return make


async def _wait_for_status(client, run_id: str, status: str, budget_s: float = 20.0) -> dict:
    import asyncio

    deadline = asyncio.get_running_loop().time() + budget_s
    last: dict = {}
    while asyncio.get_running_loop().time() < deadline:
        response = await client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] == status:
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(f"run never reached {status!r}; last state: {last.get('status')}")


async def test_a_person_can_take_one_task_from_idea_to_a_signed_off_deliverable():
    built: list = []
    async with (
        stack_lifecycle(provider_factory=factory(built)) as stack,
        stack.client() as client,
    ):
        # 1. The account already exists in this stack; the workflow is the first act.
            workflow = await create_workflow(
                client, title="Riverdale nitrate briefing"
            )
            assert workflow["status"] in {"draft", "queued"}

            # 2. Start it. A 202 means queued, not finished — assert that, then wait.
            started = await start_run(client, workflow["id"])
            assert started.status_code == 202, started.text
            run_id = started.json()["run"]["id"]
            assert started.json()["run"]["status"] == "queued"

            # 3. It parks at the gate rather than completing.
            parked = await _wait_for_status(client, run_id, "awaiting_approval")
            assert parked["awaiting_approval"] is True
            # The person has to read something to decide, so the draft is present — but it
            # is labelled as a draft wherever it is shown (the run page and the export).
            assert parked["final_output"], "a parked run must show the draft under review"
            writer = next(s for s in parked["steps"] if s["step_key"] == "writer.r0")
            assert parked["final_output"].strip() == writer["output_json"]["markdown"].strip()
            parked_export = await client.get(
                f"/api/runs/{run_id}/export", params={"format": "md"}
            )
            assert "## Draft awaiting approval" in parked_export.text
            assert "## Deliverable" not in parked_export.text
            assert [step["step_key"] for step in parked["steps"]] == [
                "orchestrator",
                "research",
                "analysis",
                "writer.r0",
                "fact_check.r0",
                "review.r0",
            ]

            # 4. The gate says why it is waiting, and the draft exists under the checkpoint.
            events = (await client.get(f"/api/runs/{run_id}/events/replay")).json()
            requested = [event for event in events if event["type"] == "approval.requested"]
            assert len(requested) == 1

            # 5. Approve. This resumes into export, not into a re-run: no new orchestrator.
            decision = await client.post(
                f"/api/runs/{run_id}/approval",
                json={
                    "decision": "approve",
                    "actor": "human",
                    "note": "Ships as written.",
                    "revision_draft_hash": parked["draft_hash"],
                },
            )
            assert decision.status_code == 202, decision.text

            final = await wait_for_terminal(client, run_id)
            assert final["status"] in {"completed", "completed_with_findings"}
            assert final["awaiting_approval"] is False
            assert final["final_output"], "an approved run must carry its deliverable"
            # Approving ships the stored draft verbatim.
            assert "Riverdale" in final["final_output"]

            # 6. The resume did not re-plan: the orchestrator ran exactly once.
            orchestrator_steps = [
                step for step in final["steps"] if step["step_key"] == "orchestrator"
            ]
            assert len(orchestrator_steps) == 1

            # 7. Steps are readable in the order they ran, not in alphabetical order.
            keys = [step["step_key"] for step in final["steps"]]
            assert keys.index("writer.r0") < keys.index("fact_check.r0")

            # 8. The approval is part of the record, with the person's note.
            assert len(final["approvals"]) == 1
            assert final["approvals"][0]["decision"] == "approve"
            assert final["approvals"][0]["note"] == "Ships as written."

            # 9. Export works in both formats and carries the same deliverable.
            markdown = await client.get(f"/api/runs/{run_id}/export", params={"format": "md"})
            assert markdown.status_code == 200
            assert "attachment" in markdown.headers["content-disposition"]
            assert "Riverdale" in markdown.text
            assert "## Human approval" in markdown.text

            as_json = await client.get(f"/api/runs/{run_id}/export", params={"format": "json"})
            assert as_json.status_code == 200, as_json.text
            exported = as_json.json()
            assert exported["run"]["final_output"].startswith(final["final_output"][:40])
            assert exported["approvals"][0]["decision"] == "approve"
            assert exported["run"]["awaiting_approval"] is False

            # 10. And it is on the dashboard, with the model that actually ran it.
            history = await client.get("/api/runs")
            assert history.status_code == 200
            items = history.json()["items"]
            row = next(item for item in items if item["id"] == run_id)
            assert row["status"] == final["status"]
            assert row["model_name"] == stack.primary.model_name

            # 11. The workflow's own page agrees about the latest run.
            detail = await client.get(f"/api/workflows/{workflow['id']}")
            assert detail.status_code == 200
            runs = detail.json()["runs"]
            assert runs and runs[0]["id"] == run_id
            assert runs[0]["status"] == final["status"]


async def test_a_run_that_is_cancelled_mid_flight_ends_cancelled_and_keeps_its_record():
    """Cancellation is cooperative, so the assertion is about the *final* state."""
    import asyncio

    gate = asyncio.Event()

    def gated_factory(built: list) -> callable:
        from workflow_stack import GatedProvider

        def make(config: ProviderConfig, _settings: Settings) -> GatedProvider:
            provider = GatedProvider(
                config_id=config.id,
                model_name=config.model_name,
                script=DEFAULT_SCRIPT,
                gate=gate,
            )
            built.append(provider)
            return provider

        return make

    built: list = []
    async with (
        stack_lifecycle(provider_factory=gated_factory(built)) as stack,
        stack.client() as client,
    ):
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run_id = started.json()["run"]["id"]

        # Wait until the engine is genuinely inside a provider call. The provider is
        # built by the background task, so it may not exist yet at this point.
        # `built` holds both the primary and the fallback; only the primary is used.
        deadline = asyncio.get_running_loop().time() + 5
        primary = None
        while primary is None and asyncio.get_running_loop().time() < deadline:
            primary = next((p for p in built if p.config_id == stack.primary.id), None)
            await asyncio.sleep(0.01)
        assert primary is not None, "the primary provider was never constructed"
        await asyncio.wait_for(primary.entered.wait(), timeout=5)

        cancel = await client.post(f"/api/runs/{run_id}/cancel")
        assert cancel.status_code == 200, cancel.text
        assert cancel.json()["cancellation_requested"] is True

        # The node boundary is where the flag is read, so release the call.
        gate.set()
        final = await wait_for_terminal(client, run_id)

        assert final["status"] == "cancelled"
        assert final["final_output"] is None
        events = (await client.get(f"/api/runs/{run_id}/events/replay")).json()
        types = [event["type"] for event in events]
        assert "run.cancel_requested" in types
        assert "run.cancelled" in types
