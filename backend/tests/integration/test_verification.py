"""Review and verification end to end (plan 5.3-5.6).

These drive real runs through the real graph against PostgreSQL, with a provider that
answers per schema rather than per call, because the interesting behaviour here is the
*graph revisiting a node* — a fixed reply queue cannot describe that.
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select
from workflow_stack import (
    DEFAULT_SCRIPT,
    FACT_CHECK_JSON,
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
from app.db.models import ProviderConfig, WorkflowReview, WorkflowRun, WorkflowStep

pytestmark = pytest.mark.integration


#: A draft that cites a source label this run never retrieved. No model opinion can make
#: this resolve, which is why it is the fixture for "mechanical beats probabilistic".
UNRESOLVED_CITATION_JSON = json.dumps(
    {
        "title": "Nitrate in Riverdale's water",
        "markdown": "# Nitrate in Riverdale's water\n\nAverage nitrate was 4.1 mg/L [S1]. "
        "Independent sampling found the same level [S7].\n",
        "warnings": [],
        "status": "completed",
    }
)

#: A fact checker that says everything is fine even though [S7] does not exist. The
#: engine must not take its word for it.
FACT_CHECK_ALL_CLEAR_JSON = json.dumps(
    {
        "summary": "Every claim is supported.",
        "claims": [
            {
                "claim": "Average nitrate was 4.1 mg/L",
                "verdict": "supported",
                "source_ids": ["S1"],
                "rationale": "The report states it.",
            }
        ],
        "warnings": [],
    }
)


def plan_json(**overrides) -> str:
    body = {
        "objective_restated": "Explain nitrate levels in Riverdale's water supply.",
        "include_analysis": True,
        "include_fact_check": True,
        "include_review": True,
        "output_format": "markdown",
        "max_revision_rounds": 2,
        "notes": "",
    }
    body.update(overrides)
    return json.dumps(body)


def script(**overrides) -> dict[str, str | list[str]]:
    merged = dict(DEFAULT_SCRIPT)
    merged.update(overrides)
    return merged


def factory_for(scripted: dict[str, str | list[str]], built: list[ScriptedProvider]):
    """A factory that records what it built, so a test can read the prompts it got.

    `stack.providers` only collects the stack's own default factory, and these tests
    need a specific script per run.
    """

    def factory(config: ProviderConfig, _settings: Settings) -> ScriptedProvider:
        provider = ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
            script=scripted,
        )
        built.append(provider)
        return provider

    return factory


async def run_workflow(scripted: dict[str, str | list[str]], **plan_overrides) -> dict:
    """Start one run and return its terminal detail, plus the provider that answered."""
    built: list[ScriptedProvider] = []
    async with stack_lifecycle(provider_factory=factory_for(scripted, built)) as stack:
        async with stack.client() as client:
            workflow = await create_workflow(client)
            started = await start_run(client, workflow["id"])
            assert started.status_code == 202, started.text
            run = await wait_for_terminal(client, started.json()["run"]["id"])

            events = await client.get(f"/api/runs/{run['id']}/events/replay")

        async with stack.maker() as session:
            reviews = (
                (
                    await session.execute(
                        select(WorkflowReview)
                        .where(WorkflowReview.run_id == uuid.UUID(run["id"]))
                        .order_by(WorkflowReview.round)
                    )
                )
                .scalars()
                .all()
            )
            run_row = await session.get(WorkflowRun, uuid.UUID(run["id"]))
            steps = (
                (
                    await session.execute(
                        select(WorkflowStep)
                        .where(WorkflowStep.run_id == uuid.UUID(run["id"]))
                        .order_by(WorkflowStep.started_at)
                    )
                )
                .scalars()
                .all()
            )

        return {
            "run": run,
            "events": events.json(),
            "reviews": [
                {
                    "round": review.round,
                    "verdict": review.status,
                    "feedback": list(review.feedback),
                }
                for review in reviews
            ],
            "step_keys": [step.step_key for step in steps],
            "run_findings": list(run_row.findings_json),
            "providers": built,
        }


# --- the revision loop ----------------------------------------------------


async def test_a_revision_round_runs_and_the_next_draft_is_approved():
    result = await run_workflow(
        script(
            WriterOutput=[UNRESOLVED_CITATION_JSON, REVISED_WRITER_JSON],
            FactCheckOutput=[FACT_CHECK_ALL_CLEAR_JSON, FACT_CHECK_JSON],
            ReviewOutput=[REVISE_JSON, REVIEW_APPROVE_JSON],
            Plan=plan_json(),
        )
    )

    run = result["run"]
    assert run["status"] == "completed", run
    # The second draft is the one that ships.
    assert "below the regulatory limit" in (run["final_output"] or "")

    # Both drafts are on the record, keyed by round: the first one is not overwritten.
    assert result["step_keys"] == [
        "orchestrator",
        "research",
        "analysis",
        "writer.r0",
        "fact_check.r0",
        "review.r0",
        "writer.r1",
        "fact_check.r1",
        "review.r1",
    ]
    assert [review["verdict"] for review in result["reviews"]] == ["revise", "approve"]

    types = [event["type"] for event in result["events"]]
    assert "findings.recorded" in types
    assert "review.completed" in types
    assert "revision.requested" in types

    revision = next(event for event in result["events"] if event["type"] == "revision.requested")
    assert revision["data"]["round"] == 1
    assert revision["data"]["of"] == 2

    # The finding that forced the revision was about the label, and it is gone from the
    # final record because the draft that shipped does not contain it.
    assert result["run_findings"] == []


async def test_revision_notes_are_handed_to_the_writer_as_a_list():
    result = await run_workflow(
        script(
            WriterOutput=[UNRESOLVED_CITATION_JSON, REVISED_WRITER_JSON],
            ReviewOutput=[REVISE_JSON, REVIEW_APPROVE_JSON],
            Plan=plan_json(),
        )
    )

    writer_calls = [
        call
        for provider in result["providers"]
        for call in provider.calls
        if call["schema"] == "WriterOutput"
    ]
    assert len(writer_calls) == 2
    second_prompt = writer_calls[1]["messages"][-1]["content"]
    assert "State explicitly that treatment costs are not covered." in second_prompt
    assert "This is a revision" in second_prompt


async def test_the_loop_stops_at_the_round_limit_and_says_so():
    """Non-convergence must not loop, and must not look like success (plan 5.6)."""
    result = await run_workflow(
        script(
            ReviewOutput=[REVISE_JSON, REVISE_JSON, REVISE_JSON],
            Plan=plan_json(max_revision_rounds=2),
        )
    )

    run = result["run"]
    assert run["status"] == "completed_with_findings", run
    assert [key for key in result["step_keys"] if key.startswith("writer")] == [
        "writer.r0",
        "writer.r1",
        "writer.r2",
    ]
    assert [review["verdict"] for review in result["reviews"]] == ["revise"] * 3
    # The deliverable is still delivered: three drafts of unusable work is not the case
    # here, the reviewer simply kept asking for more.
    assert run["final_output"]
    assert run["completed_at"]
    # And the last round's notes are what the reader is told about.
    last = result["reviews"][-1]["feedback"]
    assert last == ["State explicitly that treatment costs are not covered."]

    terminal = [event["type"] for event in result["events"]][-1]
    assert terminal == "run.completed_with_findings"


async def test_a_rejection_fails_the_run_with_its_own_error_code():
    result = await run_workflow(script(ReviewOutput=REJECT_JSON))

    run = result["run"]
    assert run["status"] == "failed"
    assert run["error_code"] == "reviewer_rejected"
    assert "reject" in (run["error_message"] or "").lower()
    assert [review["verdict"] for review in result["reviews"]] == ["reject"]
    # The draft that was rejected is still retrievable: the failure is the reviewer's
    # verdict, not a lost document.
    assert run["final_output"]


# --- stage 1 outranks stage 2 --------------------------------------------


async def test_a_model_cannot_approve_past_an_unresolvable_citation():
    """The reviewer says approve and the fact checker says everything is supported. The
    label [S7] still does not exist, so the run completes with findings and the verdict
    is recorded as revise (plan 5.5)."""
    result = await run_workflow(
        script(
            WriterOutput=UNRESOLVED_CITATION_JSON,
            FactCheckOutput=FACT_CHECK_ALL_CLEAR_JSON,
            ReviewOutput=REVIEW_APPROVE_JSON,
            Plan=plan_json(max_revision_rounds=0),
        )
    )

    run = result["run"]
    assert run["status"] == "completed_with_findings", run
    assert [finding["kind"] for finding in run["findings"]] == ["citation"]
    assert run["findings"][0]["severity"] == "high"
    assert "S7" in run["findings"][0]["detail"]
    assert [review["verdict"] for review in result["reviews"]] == ["revise"]
    assert result["reviews"][0]["feedback"], result["reviews"]

    recorded = next(
        event for event in result["events"] if event["type"] == "findings.recorded"
    )
    assert recorded["data"] == {
        "round": 0,
        "count": 1,
        "high": 1,
        "medium": 0,
        "low": 0,
        "mechanical": 1,
        "kinds": ["citation"],
    }


async def test_a_fact_check_without_a_review_still_completes_with_findings():
    """With review switched off by the plan, the fact check is the last node — so the
    fact_checking state needs a way to end on a finding (plan 12.1 transitions)."""
    result = await run_workflow(
        script(
            WriterOutput=UNRESOLVED_CITATION_JSON,
            FactCheckOutput=FACT_CHECK_ALL_CLEAR_JSON,
            Plan=plan_json(include_review=False, include_analysis=False),
        )
    )

    run = result["run"]
    assert run["status"] == "completed_with_findings", run
    assert result["reviews"] == []
    assert "review" not in result["step_keys"]
    assert run["findings"][0]["kind"] == "citation"


async def test_a_clean_run_is_plain_completed():
    result = await run_workflow(script())

    run = result["run"]
    assert run["status"] == "completed", run
    assert run["findings"] == []
    assert [review["verdict"] for review in result["reviews"]] == ["approve"]
    assert result["step_keys"] == [
        "orchestrator",
        "research",
        "analysis",
        "writer.r0",
        "fact_check.r0",
        "review.r0",
    ]


# --- the finding reaches the exported record ------------------------------


async def test_findings_and_verdicts_travel_with_the_export():
    async with stack_lifecycle(
        provider_factory=factory_for(
            script(
                WriterOutput=UNRESOLVED_CITATION_JSON,
                FactCheckOutput=FACT_CHECK_ALL_CLEAR_JSON,
                Plan=plan_json(max_revision_rounds=0),
            ),
            [],
        )
    ) as stack, stack.client() as client:
        workflow = await create_workflow(client)
        run = await wait_for_terminal(
            client,
            (await start_run(client, workflow["id"])).json()["run"]["id"],
        )

        markdown = await client.get(f"/api/runs/{run['id']}/export?format=md")
        record = await client.get(f"/api/runs/{run['id']}/export?format=json")

    assert markdown.status_code == 200
    text = markdown.text
    assert "## Verification findings" in text
    assert "not one of this run's sources" in text
    assert "## Review history" in text
    assert "Round 0: **revise**" in text

    body = record.json()
    assert body["run"]["status"] == "completed_with_findings"
    assert body["findings"][0]["severity"] == "high"
    assert [review["verdict"] for review in body["reviews"]] == ["revise"]
