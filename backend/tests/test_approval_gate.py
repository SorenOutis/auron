"""Approval intent must not be decided by substring accidents."""

from __future__ import annotations

import json

from app.agents.common import IDENTITY_BLOCK, write_detector
from app.agents.orchestrator import ORCHESTRATOR_SYSTEM, plan_workflow
from app.providers.fake import FakeProvider
from app.providers.resolver import ProviderResolver


def test_research_vocabulary_does_not_trigger_approval():
    for prompt in (
        "Compare postal service performance in 2024.",
        "Review the editorial guidelines for the report.",
        "How many senders used the service?",
        "Summarise the latest research on consent.",
    ):
        assert write_detector(prompt)["is_write"] is False, prompt


def test_external_actions_do_trigger_approval():
    for prompt in (
        "Send the final report to the client.",
        "Publish this on the public site.",
        "Please e-mail the summary to the board.",
        "Update the customer record after the call.",
        "We need to submit the filing today.",
    ):
        assert write_detector(prompt)["is_write"] is True, prompt


def test_orchestrator_prompt_asks_for_the_approval_field():
    assert "require_approval" in ORCHESTRATOR_SYSTEM
    assert "acted on rather than only read" in ORCHESTRATOR_SYSTEM


def test_platform_identity_does_not_claim_a_hard_coded_model():
    assert "DeepSeek" not in IDENTITY_BLOCK
    assert "Auron" in IDENTITY_BLOCK


async def test_detector_forces_approval_even_when_the_planner_declines():
    plan = {
        "objective_restated": "Publish the report to the client.",
        "include_analysis": False,
        "include_fact_check": False,
        "include_review": False,
        "require_approval": False,
        "output_format": "markdown",
        "max_revision_rounds": 0,
        "notes": "The planner missed the external action.",
    }
    resolver = ProviderResolver(
        primary=FakeProvider(responses=[json.dumps(plan)]), max_retries=0
    )

    result = await plan_workflow(
        resolver,
        objective="Publish the report to the client.",
        instructions=None,
        revision_round_limit=2,
        max_tokens=100,
    )

    assert result.output.require_approval is True
    assert any("write-intent detector" in warning for warning in result.warnings)
