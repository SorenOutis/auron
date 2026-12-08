"""The human gate, end to end (plan 5.8).

A paused run is the one place where the process may legitimately outlive its own memory,
so these tests drive the real HTTP endpoints against PostgreSQL and inspect the rows
rather than the engine's attributes: a resume that only works inside one `await` would
pass any in-process assertion and fail the first deploy.

The provider is schema-keyed, so a resume that re-runs the orchestrator shows up as an
extra `Plan` reply — which is how "the gate is a resume, not a rerun" is checked.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import select
from workflow_stack import (
    DEFAULT_SCRIPT,
    REJECT_JSON,
    REVIEW_APPROVE_JSON,
    REVISE_JSON,
    REVISED_WRITER_JSON,
    ScriptedProvider,
    create_workflow,
    stack_lifecycle,
    start_run,
    wait_for_terminal,
)

from app.core.settings import Settings
from app.db.models import (
    ProviderConfig,
    WorkflowApproval,
    WorkflowRun,
    WorkflowStep,
)
from app.services.workflows import recover_orphaned_runs

pytestmark = pytest.mark.integration


def plan_json(**overrides) -> str:
    body = {
        "objective_restated": "Explain nitrate levels in Riverdale's water supply.",
        "include_analysis": True,
        "include_fact_check": True,
        "include_review": True,
        "require_approval": True,
        "output_format": "markdown",
        "max_revision_rounds": 2,
        "notes": "",
    }
    body.update(overrides)
    return json.dumps(body)


def script(**overrides) -> dict[str, str | list[str]]:
    """The default script for this module, with the gate switched on.

    A run only reaches the gate if its plan asks for one, so the flag belongs in the
    fixture rather than in each test's overrides.
    """
    merged = dict(DEFAULT_SCRIPT)
    merged["Plan"] = plan_json()
    merged.update(overrides)
    return merged


def factory_for(scripted: dict[str, str | list[str]], built: list[ScriptedProvider]):
    def factory(config: ProviderConfig, _settings: Settings) -> ScriptedProvider:
        provider = ScriptedProvider(
            config_id=config.id, model_name=config.model_name, script=scripted
        )
        built.append(provider)
        return provider

    return factory


async def wait_for_status(client, run_id: str, status: str, budget_s: float = 20.0) -> dict:
    """Wait for one specific status, not for terminal — the gate is not terminal."""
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


@asynccontextmanager
async def parked_run(scripted: dict[str, str | list[str]] | None = None) -> AsyncIterator[dict]:
    """Drive one run to the gate and keep the stack alive while the test decides.

    A context manager rather than a function returning a dict: the stack, the account, and
    the client all have to outlive the pause for the decision to mean anything, and
    returning from inside `stack_lifecycle` would tear all three down first.
    """
    built: list[ScriptedProvider] = []
    lifecycle = stack_lifecycle(provider_factory=factory_for(scripted or script(), built))
    async with lifecycle as stack, stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        assert started.status_code == 202, started.text
        run_id = started.json()["run"]["id"]
        run = await wait_for_status(client, run_id, "awaiting_approval")

        async with stack.maker() as session:
            row = await session.get(WorkflowRun, uuid.UUID(run_id))
            checkpoint = row.checkpoint_json
            steps = [step.step_key for step in await _steps(session, run_id)]

        yield {
            "stack": stack,
            "client": client,
            "run": run,
            "run_id": run_id,
            "checkpoint": checkpoint,
            "step_keys": steps,
            "providers": built,
        }


async def _steps(session, run_id: str) -> list[WorkflowStep]:
    return list(
        (
            await session.execute(
                select(WorkflowStep)
                .where(WorkflowStep.run_id == uuid.UUID(run_id))
                .order_by(WorkflowStep.sequence)
            )
        )
        .scalars()
        .all()
    )


# --- the pause ------------------------------------------------------------


async def test_a_parked_run_reports_what_it_has_already_spent():
    """Found on a real model: the gate showed "0 tokens" for work that cost 16 000.

    Totals are written when a run finishes, so a parked run read as free at exactly the
    moment a person is deciding whether to spend more on it.
    """
    built: list[ScriptedProvider] = []
    async with (
        stack_lifecycle(provider_factory=factory_for(script(), built)) as stack,
        stack.client() as client,
    ):
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_status(client, started.json()["run"]["id"], "awaiting_approval")

        step_in = sum(step["tokens_in"] for step in run["steps"])
        step_out = sum(step["tokens_out"] for step in run["steps"])
        assert step_in > 0, "the fixture must actually spend tokens for this to mean anything"
        assert run["tokens_in"] == step_in
        assert run["tokens_out"] == step_out


async def test_a_run_parks_at_the_gate_instead_of_finishing():
    """The run stops after review, keeps its draft, and does not write a terminal state."""
    built: list[ScriptedProvider] = []
    async with stack_lifecycle(provider_factory=factory_for(script(), built)) as stack:
        async with stack.client() as client:
            workflow = await create_workflow(client)
            started = await start_run(client, workflow["id"])
            run = await wait_for_status(client, started.json()["run"]["id"], "awaiting_approval")

            assert run["awaiting_approval"] is True
            assert run["approvals"] == []
            assert run["completed_at"] is None
            assert run["final_output"], "the parked draft must be readable"
            # The gate pins the draft: the hash names exactly the text on screen, and the
            # preview carries the size the approval card shows without a second fetch.
            assert run["draft_hash"] == hashlib.sha256(
                run["final_output"].encode("utf-8")
            ).hexdigest()
            preview = run["draft_preview"]
            assert preview["characters"] == len(run["final_output"])
            assert preview["words"] == len(run["final_output"].split())
            assert preview["excerpt"] == run["final_output"][:400]
            # Verification ran before the gate: a person decides with findings in hand.
            assert [review["verdict"] for review in run["reviews"]] == ["approve"]

            events = (await client.get(f"/api/runs/{run['id']}/events/replay")).json()
            assert [event["type"] for event in events][-1] == "approval.requested"
            # Not terminal: the stream must stay open across the wait.
            assert not [
                event
                for event in events
                if event["type"]
                in {"run.completed", "run.completed_with_findings", "run.failed", "run.cancelled"}
            ]

        async with stack.maker() as session:
            row = await session.get(WorkflowRun, uuid.UUID(run["id"]))
            assert row.checkpoint_json is not None
            assert row.checkpoint_json["state"]["draft"] == run["final_output"]
            assert row.checkpoint_json["state"]["plan"]["require_approval"] is True
            assert row.checkpoint_json["steps_run"] == 6


async def test_a_requested_revision_records_what_changed():
    """A human-requested revision leaves a bounded delta on the writer step.

    The gate opens before the first review, so the parked draft is always round zero;
    the useful delta is what the writer changed *after* the person asked for it.
    """
    scripted = script(
        WriterOutput=[DEFAULT_SCRIPT["WriterOutput"], REVISED_WRITER_JSON],
    )
    built: list[ScriptedProvider] = []

    def shared_factory(config: ProviderConfig, _settings: Settings) -> ScriptedProvider:
        # One provider instance across both engines: the resume would otherwise start
        # its reply counters at zero and rewrite the first draft unchanged.
        if not built:
            built.append(
                ScriptedProvider(
                    config_id=config.id,
                    model_name=config.model_name,
                    script=scripted,
                )
            )
        return built[0]

    async with (
        stack_lifecycle(provider_factory=shared_factory) as stack,
        stack.client() as client,
    ):
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run_id = started.json()["run"]["id"]
        parked = await wait_for_status(client, run_id, "awaiting_approval")
        preview = parked["draft_preview"]
        assert preview["round"] == 0
        assert "diff" not in preview

        decided = await client.post(
            f"/api/runs/{run_id}/approval",
            json={
                "decision": "revise",
                "note": "Add the treatment-cost sentence.",
                "revision_draft_hash": parked["draft_hash"],
            },
        )
        assert decided.status_code == 202, decided.text

        detail = await wait_for_terminal(client, run_id)
        assert detail["status"] in {"completed", "completed_with_findings"}
        writer = next(step for step in detail["steps"] if step["step_key"] == "writer.r1")
        diff = writer["output_json"]["revision_diff"]
        assert diff["from_round"] == 0
        assert diff["to_round"] == 1
        assert diff["added"] >= 1
        assert diff["removed"] >= 1
        assert {line["kind"] for line in diff["lines"]} == {"added", "removed", "context"}
        assert any("treatment costs" in line["text"] for line in diff["lines"])

        # The approval record still describes the draft the person saw, not the revision.
        async with stack.maker() as session:
            row = await session.scalar(
                select(WorkflowApproval).where(WorkflowApproval.run_id == uuid.UUID(run_id))
            )
        assert row.draft_preview is not None
        assert "diff" not in row.draft_preview


async def test_approving_delivers_the_draft_that_was_on_screen():
    """Approval must not regenerate anything: the text approved is the text delivered."""
    async with parked_run() as parked:
        approved_text = parked["run"]["final_output"]
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "approve",
                "note": "Reads well; ship it.",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 202, response.text
        # approve and reject are finished before the response is built, so the body is the
        # real final state rather than a guess.
        assert response.json()["run"]["status"] == "completed"
        assert response.json()["recorded"] is True

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "completed"
        assert detail["final_output"] == approved_text
        assert detail["awaiting_approval"] is False
        assert [approval["decision"] for approval in detail["approvals"]] == ["approve"]
        assert detail["approvals"][0]["note"] == "Reads well; ship it."

        async with parked["stack"].maker() as session:
            row = await session.get(WorkflowRun, uuid.UUID(parked["run_id"]))
            # Consumed exactly once: nothing is left that could resume this run again.
            assert row.checkpoint_json is None
            assert row.completed_at is not None
            # No model was called to approve, so no step was added.
            assert [step.step_key for step in await _steps(session, parked["run_id"])] == parked[
                "step_keys"
            ]
            assert parked["providers"][0].used.get("Plan") == 1

        events = (await parked["client"].get(f"/api/runs/{parked['run_id']}/events/replay")).json()
        types = [event["type"] for event in events]
        assert types.count("approval.decided") == 1
        assert types[-1] == "run.completed"
        decided = next(event for event in events if event["type"] == "approval.decided")
        assert decided["data"]["decision"] == "approve"


async def test_requesting_a_revision_resumes_the_writer_with_the_human_note():
    """A human 'revise' is a real revision: new draft, new fact check, new review."""
    async with parked_run(script(WriterOutput=[REVISED_WRITER_JSON])) as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "revise",
                "note": "Say what the evidence does not cover.",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 202, response.text

        detail = await wait_for_terminal(parked["client"], parked["run_id"])
        assert detail["status"] == "completed", detail
        assert [approval["decision"] for approval in detail["approvals"]] == ["revise"]

        async with parked["stack"].maker() as session:
            steps = await _steps(session, parked["run_id"])
            row = await session.get(WorkflowRun, uuid.UUID(parked["run_id"]))

        keys = [step.step_key for step in steps]
        # A resume, not a rerun: the orchestrator and the search call happened once.
        assert keys.count("orchestrator") == 1
        assert keys.count("research") == 1
        assert "writer.r0" in keys and "writer.r1" in keys
        assert "review.r1" in keys
        assert row.checkpoint_json is None

        revised = next(step for step in steps if step.step_key == "writer.r1")
        assert revised.input_json["revision_notes"] == ["Say what the evidence does not cover."]
        # The writer receives the human's note in the same shape as the reviewer's, so it
        # cannot tell — and does not need to — who asked.
        assert revised.input_json["round"] == 1


async def test_rejecting_fails_the_run_with_the_human_reason():
    async with parked_run() as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "reject",
                "note": "This names a source it cannot cite.",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 202, response.text
        assert response.json()["run"]["status"] == "failed"

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "failed"
        assert detail["error_code"] == "human_rejected"
        assert "This names a source it cannot cite." in detail["error_message"]

        events = (await parked["client"].get(f"/api/runs/{parked['run_id']}/events/replay")).json()
        assert [event["type"] for event in events][-1] == "run.failed"


# --- refusals -------------------------------------------------------------


async def test_a_revision_request_without_a_note_is_refused():
    """'Make it better' is not a revision. The note is the whole instruction."""
    async with parked_run() as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "revise",
                "note": "   ",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 422, response.text
        assert response.json()["error_code"] == "validation_error"

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "awaiting_approval"
        assert detail["approvals"] == []


async def test_a_decision_against_a_different_draft_is_refused():
    """A page left open while the draft changed must not approve the new one."""
    async with parked_run() as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={"decision": "approve", "note": "", "revision_draft_hash": "0" * 64},
        )
        assert response.status_code == 409, response.text
        assert response.json()["error_code"] == "conflict"

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "awaiting_approval"
        assert detail["approvals"] == []


async def test_a_decision_without_the_draft_hash_is_refused():
    """A decision must name the bytes it approves; otherwise it approves whatever is stored."""
    async with parked_run() as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={"decision": "approve", "note": ""},
        )
        assert response.status_code == 422, response.text
        assert response.json()["error_code"] == "validation_error"

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "awaiting_approval"
        assert detail["approvals"] == []


async def test_the_decision_records_the_hash_that_was_on_screen():
    """The row is a claim about what the person read, so both hashes are stored."""
    async with parked_run() as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "approve",
                "note": "",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 202, response.text

        async with parked["stack"].maker() as session:
            row = (
                await session.execute(
                    select(WorkflowApproval).where(
                        WorkflowApproval.run_id == uuid.UUID(parked["run_id"])
                    )
                )
            ).scalar_one()

        assert row.draft_hash == parked["run"]["draft_hash"]
        assert row.revision_draft_hash == parked["run"]["draft_hash"]
        assert row.draft_preview["characters"] == len(parked["run"]["final_output"])


async def test_a_second_decision_cannot_land_on_the_same_run():
    """Two decisions race; the database decides which one counts."""
    async with parked_run() as parked:
        first = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "approve",
                "note": "",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert first.status_code == 202, first.text

        second = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={"decision": "reject", "note": "Too late."},
        )
        assert second.status_code == 409, second.text
        assert second.json()["error_code"] == "approval_not_pending"

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert [approval["decision"] for approval in detail["approvals"]] == ["approve"]
        assert detail["status"] == "completed"


async def test_deciding_a_run_that_never_paused_is_refused():
    built: list[ScriptedProvider] = []
    ungated = script(Plan=plan_json(require_approval=False))
    lifecycle = stack_lifecycle(provider_factory=factory_for(ungated, built))
    async with lifecycle as stack, stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])
        assert run["status"] == "completed", run

        response = await client.post(
            f"/api/runs/{run['id']}/approval",
            json={"decision": "approve", "note": ""},
        )
        assert response.status_code == 409, response.text
        assert response.json()["error_code"] == "approval_not_pending"

        # Another account's run is indistinguishable from one that does not exist.
        stranger = await client.post(
            f"/api/runs/{uuid.uuid4()}/approval",
            json={"decision": "approve", "note": ""},
        )
        assert stranger.status_code == 404, stranger.text


async def test_deciding_a_run_without_saved_state_is_refused(stack):
    """A parked status with no checkpoint is corrupt; guessing is worse than refusing."""
    async with stack.client() as client:
        workflow = await create_workflow(client)
        async with stack.maker() as session:
            run = WorkflowRun(
                workflow_id=uuid.UUID(workflow["id"]),
                run_number=1,
                status="awaiting_approval",
                trigger="initial",
                budgets_json={},
            )
            session.add(run)
            await session.commit()
            run_id = run.id

        response = await client.post(
            f"/api/runs/{run_id}/approval",
            json={"decision": "approve", "note": ""},
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "approval_not_pending"
    assert "no saved state" in response.json()["message"]


async def test_recovery_with_no_in_flight_runs_does_nothing(stack):
    async with stack.maker() as session:
        assert await recover_orphaned_runs(session) == []


# --- restart safety -------------------------------------------------------


async def test_recovery_leaves_a_parked_run_alone():
    """The gate exists so a person can answer tomorrow, so a restart must not kill it."""
    async with parked_run() as parked:
        async with parked["stack"].maker() as session:
            touched = await recover_orphaned_runs(session)
        assert uuid.UUID(parked["run_id"]) not in touched

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "awaiting_approval"

        # And it can still be decided after that "restart".
        decided = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "approve",
                "note": "",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert decided.status_code == 202, decided.text
        assert decided.json()["run"]["status"] == "completed"


async def test_recovery_fails_a_run_whose_resume_was_interrupted():
    """Parked *and already decided* is a different thing: no further decision is possible."""
    async with parked_run() as parked:
        async with parked["stack"].maker() as session:
            session.add(
                WorkflowApproval(
                    run_id=uuid.UUID(parked["run_id"]),
                    actor="human",
                    decision="revise",
                    note="Resumed, then the process died.",
                    round=0,
                )
            )
            await session.commit()

            touched = await recover_orphaned_runs(session)
        assert uuid.UUID(parked["run_id"]) in touched

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "failed"
        assert detail["error_code"] == "interrupted"


async def test_cancelling_a_parked_run_ends_it_and_drops_its_state():
    """Nothing is running while a run is parked, so the flag has no node boundary to be
    read at. Cancelling therefore has to end the run here — and drop the checkpoint, or
    the cancellation could be undone by a decision that arrives a minute later."""
    async with parked_run() as parked:
        response = await parked["client"].post(f"/api/runs/{parked['run_id']}/cancel")
        assert response.status_code == 200, response.text
        assert response.json()["run"]["status"] == "cancelled"

        detail = (await parked["client"].get(f"/api/runs/{parked['run_id']}")).json()
        assert detail["status"] == "cancelled"
        assert detail["approvals"] == []
        assert detail["awaiting_approval"] is False

        async with parked["stack"].maker() as session:
            row = await session.get(WorkflowRun, uuid.UUID(parked["run_id"]))
            assert row.checkpoint_json is None

        # And a decision after the cancellation is refused rather than resurrecting it.
        late = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={"decision": "approve", "note": ""},
        )
        assert late.status_code == 409, late.text


# --- the budget the gate cannot exceed ------------------------------------


async def test_a_revision_is_refused_when_the_plan_budgeted_none():
    """The gate cannot buy a round the plan did not pay for, and says so."""
    budgeted_zero = script(
        Plan=plan_json(max_revision_rounds=0), WriterOutput=[REVISED_WRITER_JSON]
    )
    async with parked_run(budgeted_zero) as parked:
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "revise",
                "note": "One more pass, please.",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 202, response.text
        # Still parked at response time: a revision re-enters the graph in the background.
        assert response.json()["run"]["status"] == "awaiting_approval"

        detail = await wait_for_terminal(parked["client"], parked["run_id"])
        assert detail["status"] == "completed"
        assert any("could not be honoured" in warning for warning in detail["warnings"])
        async with parked["stack"].maker() as session:
            keys = [step.step_key for step in await _steps(session, parked["run_id"])]
        assert "writer.r1" not in keys


# --- exports --------------------------------------------------------------


async def test_both_exports_record_the_human_decision():
    async with parked_run() as parked:
        await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "approve",
                "note": "Checked the figures myself.",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )

        markdown = await parked["client"].get(f"/api/runs/{parked['run_id']}/export?format=md")
        assert markdown.status_code == 200
        assert "## Human approval" in markdown.text
        assert "**approve**" in markdown.text
        assert "Checked the figures myself." in markdown.text

        payload = await parked["client"].get(f"/api/runs/{parked['run_id']}/export?format=json")
        body = payload.json()
        assert body["run"]["approvals"][0]["decision"] == "approve"
        assert body["run"]["approvals"][0]["actor"] == "human"


# --- a gate is not a revision loop ---------------------------------------


async def test_the_gate_opens_once_per_run():
    """The reviewer's revise → approve loop after the gate must not pause again.

    Otherwise a run with a revise verdict would ask the same person to approve the same
    draft repeatedly, and the gate would become a click trainer rather than a decision.
    """
    looping = script(
        ReviewOutput=[REVISE_JSON, REVIEW_APPROVE_JSON],
        WriterOutput=[REVISED_WRITER_JSON],
    )
    async with parked_run(looping) as parked:
        # The reviewer asked for a revision before the gate, so the parked draft is r0 and
        # the human is deciding whether that is good enough.
        response = await parked["client"].post(
            f"/api/runs/{parked['run_id']}/approval",
            json={
                "decision": "revise",
                "note": "Add the coverage sentence.",
                "revision_draft_hash": parked["run"]["draft_hash"],
            },
        )
        assert response.status_code == 202, response.text

        detail = await wait_for_terminal(parked["client"], parked["run_id"])
        assert detail["status"] in {"completed", "completed_with_findings"}
        events = (await parked["client"].get(f"/api/runs/{parked['run_id']}/events/replay")).json()
        assert [e["type"] for e in events].count("approval.requested") == 1


# --- rejections from the reviewer still fail immediately ------------------


async def test_a_reviewer_reject_is_not_offered_to_the_human():
    """A model that judged the draft unusable has already answered; the gate is not a veto
    over the reviewer, it is a check on the run."""
    built: list[ScriptedProvider] = []
    rejected = script(ReviewOutput=REJECT_JSON)
    lifecycle = stack_lifecycle(provider_factory=factory_for(rejected, built))
    async with lifecycle as stack, stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run = await wait_for_terminal(client, started.json()["run"]["id"])

        assert run["status"] == "failed"
        assert run["error_code"] == "reviewer_rejected"
        assert run["approvals"] == []
