"""Validation and repair policy (plan 12.3) and planner fallback (plan 5.1).

The rule being pinned here: a malformed payload gets exactly one repair attempt, then
the step fails with `schema_validation` and the raw reply is kept. It must not switch
providers — a different model does not fix a bad prompt, it just hides it.
"""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel

from app.agents.common import AgentError, complete_structured, parse_json_object
from app.agents.orchestrator import plan_workflow
from app.core.errors import ErrorCode
from app.providers.base import ErrorClass
from app.providers.fake import FakeProvider
from app.providers.resolver import ProviderResolver
from app.schemas.agent import DEFAULT_ALLOWED_ACTIONS, Plan
from app.workflows.engine import mask_plan


class Verdict(BaseModel):
    supported: bool
    note: str


def resolver(*responses: str, **fake_kwargs) -> tuple[ProviderResolver, FakeProvider]:
    provider = FakeProvider(responses=list(responses), **fake_kwargs)
    return ProviderResolver(primary=provider, max_retries=0), provider


async def test_valid_reply_is_used_on_the_first_attempt():
    resolver_obj, provider = resolver(json.dumps({"supported": True, "note": "ok"}))

    result = await complete_structured(
        resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
    )

    assert isinstance(result.output, Verdict)
    assert result.output.supported is True
    assert result.attempts == 1
    assert len(provider.calls) == 1


async def test_one_invalid_reply_gets_exactly_one_repair():
    resolver_obj, provider = resolver(
        json.dumps({"supported": "maybe"}),  # wrong type
        json.dumps({"supported": True, "note": "fixed"}),
    )

    result = await complete_structured(
        resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
    )

    assert result.output.supported is True
    assert result.attempts == 2
    assert len(provider.calls) == 2
    # The repair turn carries the validation error, not a vague "try again".
    repair_messages = provider.calls[1]["messages"]
    assert repair_messages[-2]["role"] == "assistant"
    assert "did not match the required JSON schema" in repair_messages[-1]["content"]


async def test_two_invalid_replies_fail_with_schema_validation():
    resolver_obj, provider = resolver(
        json.dumps({"supported": "maybe", "note": "no"}),
        json.dumps({"supported": "still wrong", "note": "no"}),
    )

    with pytest.raises(AgentError) as caught:
        await complete_structured(
            resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
        )

    assert caught.value.error_code is ErrorCode.SCHEMA_VALIDATION
    # The raw reply is the only way to debug this later (plan 12.3 step 5).
    assert caught.value.raw_output is not None
    assert "still wrong" in caught.value.raw_output
    assert len(provider.calls) == 2  # exactly one repair, never a third attempt


async def test_schema_failure_does_not_trigger_fallback():
    primary = FakeProvider(responses=["not json at all", "still not json"])
    fallback = FakeProvider(responses=[json.dumps({"supported": True, "note": "fallback"})])
    resolver_obj = ProviderResolver(
        primary=primary, fallback=fallback, policy="retryable", max_retries=0
    )

    with pytest.raises(AgentError) as caught:
        await complete_structured(
            resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
        )

    assert caught.value.error_code is ErrorCode.SCHEMA_VALIDATION
    assert fallback.calls == [], "a schema failure must not be routed to another model"


async def test_provider_failures_pass_through_untouched():
    resolver_obj, _ = resolver(fail_with=ErrorClass.AUTH, fail_times=5)

    with pytest.raises(Exception) as caught:
        await complete_structured(
            resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
        )

    from app.providers.base import ProviderError

    assert isinstance(caught.value, ProviderError)
    assert caught.value.error_class is ErrorClass.AUTH


async def test_fallback_switch_is_recorded_on_the_result():
    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=1)
    fallback = FakeProvider(
        responses=[json.dumps({"supported": True, "note": "from fallback"})],
        model_name="backup-model",
    )
    # max_retries=0 mirrors how the engine builds a resolver: the step loop owns the
    # retry budget, so a single primary failure falls through to the fallback here.
    resolver_obj = ProviderResolver(
        primary=primary, fallback=fallback, policy="connection_only", max_retries=0
    )

    result = await complete_structured(
        resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
    )

    assert result.fallback_triggered is True
    assert result.fallback_reason is not None
    assert "connection" in result.fallback_reason
    assert "backup-model" in result.fallback_reason
    assert result.model_name == "backup-model"


async def test_fenced_json_is_parsed_not_rejected():
    resolver_obj, _ = resolver('```json\n{"supported": true, "note": "ok"}\n```')

    result = await complete_structured(
        resolver_obj, [{"role": "user", "content": "judge"}], Verdict, max_tokens=100
    )

    assert result.output.supported is True
    assert result.attempts == 1


def test_preamble_before_json_is_tolerated():
    assert parse_json_object('Sure! Here it is:\n{"a": 1}') == {"a": 1}


def test_genuinely_broken_json_still_raises():
    with pytest.raises(ValueError):
        parse_json_object("no braces here at all")


# --- planner fallback -----------------------------------------------------


def valid_plan_json(**overrides) -> str:
    payload = {
        "objective_restated": "Compare nitrate treatment options for Riverdale.",
        "include_analysis": True,
        "include_fact_check": True,
        "include_review": True,
        "output_format": "markdown",
        "max_revision_rounds": 2,
        "notes": "The task compares options, so analysis helps.",
    }
    payload.update(overrides)
    return json.dumps(payload)


async def test_planner_returns_a_validated_plan():
    resolver_obj, _ = resolver(valid_plan_json(include_review=False))

    result = await plan_workflow(
        resolver_obj,
        objective="Compare nitrate treatment options for Riverdale.",
        instructions=None,
        revision_round_limit=2,
        max_tokens=500,
    )

    plan = result.output
    assert isinstance(plan, Plan)
    assert plan.include_review is False
    assert plan.objective_restated.startswith("Compare nitrate")


async def test_planner_failure_falls_back_to_the_default_plan():
    # Plan 5.1: a planner failure must not block the task.
    resolver_obj, _ = resolver("this is not json", "nor is this")

    result = await plan_workflow(
        resolver_obj,
        objective="Summarise the Riverdale water report.",
        instructions=None,
        revision_round_limit=2,
        max_tokens=500,
    )

    plan = result.output
    assert isinstance(plan, Plan)
    assert plan.include_fact_check is True  # default full plan
    assert any("could not be validated" in warning for warning in result.warnings)
    assert result.raw_output is not None


async def test_a_plan_without_a_restated_objective_is_still_a_plan():
    """Found on a real provider: the model answered with the booleans and nothing else.

    `objective_restated` is decoration — the researcher already falls back to the objective
    — so requiring it discarded a perfectly good decision about which branches to run and
    silently ran the full pipeline instead. Observed twice against a real gateway.
    """
    payload = json.loads(valid_plan_json())
    del payload["objective_restated"]
    resolver_obj, _ = resolver(json.dumps(payload))

    result = await plan_workflow(
        resolver_obj,
        objective="Summarise the Riverdale water report.",
        instructions=None,
        revision_round_limit=2,
        max_tokens=500,
    )

    plan = result.output
    assert isinstance(plan, Plan)
    # The plan the model actually sent is used, not the default full plan.
    assert plan.include_analysis is True
    assert plan.include_fact_check is True
    assert plan.max_revision_rounds == 2
    # And the restatement is filled in so the stored plan reads sensibly.
    assert plan.objective_restated == "Summarise the Riverdale water report."
    assert not any("could not be validated" in warning for warning in result.warnings)


async def test_plan_revision_rounds_are_clamped_to_the_budget():
    resolver_obj, _ = resolver(valid_plan_json(max_revision_rounds=5))

    result = await plan_workflow(
        resolver_obj,
        objective="Summarise the Riverdale water report.",
        instructions="Keep it short.",
        revision_round_limit=1,
        max_tokens=500,
    )

    assert result.output.max_revision_rounds == 1
    assert any("revision rounds" in warning for warning in result.warnings)


async def test_the_planner_cannot_widen_its_own_action_policy():
    """A plan may ask for branches; it may not decide which ones it is allowed to take."""
    payload = json.loads(valid_plan_json())
    # The field is not in the schema the model is shown, but a reply can still carry it.
    payload["allowed_actions"] = []
    resolver_obj, provider = resolver(json.dumps(payload))

    result = await plan_workflow(
        resolver_obj,
        objective="Compare nitrate treatment options for Riverdale.",
        instructions=None,
        revision_round_limit=2,
        max_tokens=500,
    )

    assert result.output.allowed_actions == DEFAULT_ALLOWED_ACTIONS
    # The boundary is stated in the prompt as well as enforced after parsing.
    system = provider.calls[0]["messages"][0]["content"]
    assert (
        "Actions permitted for this run: analysis, fact_check, research, review." in system
    )


def test_a_branch_outside_the_action_policy_is_masked_with_a_warning():
    """The plan keeps its request; the run drops it and says the policy refused it."""
    plan = Plan(
        include_analysis=True,
        include_fact_check=True,
        include_review=True,
        allowed_actions=frozenset({"research", "analysis"}),
    )

    masked, warnings = mask_plan(plan)

    assert masked.include_analysis is True
    assert masked.include_fact_check is False
    assert masked.include_review is False
    # The policy is not rewritten by masking: the record still shows what was permitted.
    assert masked.allowed_actions == frozenset({"research", "analysis"})
    assert warnings == [
        "the plan selected fact_check, review, which the run's action policy does not "
        "allow; skipped"
    ]


def test_the_action_policy_is_server_owned_and_json_safe():
    """The planner never sees the field, and the stored plan carries a list, not a set."""
    assert "allowed_actions" not in Plan.model_json_schema()["properties"]
    assert Plan().allowed_actions == DEFAULT_ALLOWED_ACTIONS
    assert Plan().model_dump()["allowed_actions"] == [
        "analysis",
        "fact_check",
        "research",
        "review",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"max_revision_rounds": 9},
        {"output_format": "pdf"},
        {"objective_restated": None},
    ],
)
def test_plan_schema_rejects_out_of_range_values(payload):
    from pydantic import ValidationError

    base = json.loads(valid_plan_json())
    base.update(payload)
    with pytest.raises(ValidationError):
        Plan.model_validate(base)
