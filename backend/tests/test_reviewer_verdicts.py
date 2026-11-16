"""The reviewer's three verdicts, and the one rule it cannot overrule (plan 5.6).

The interesting case is not whether the model can say "revise". It is whether a model
that says "approve" can wave through a mechanical citation failure. It cannot: that rule
is code, and these tests hold it there.
"""

from __future__ import annotations

import json
import uuid

from app.agents import reviewer
from app.providers.fake import FakeProvider
from app.providers.resolver import ProviderResolver
from app.schemas.agent import Finding, Plan, default_plan


def approve_reply(**overrides) -> str:
    return json.dumps(
        {
            "verdict": "approve",
            "summary": "Looks good.",
            "revision_notes": [],
            "warnings": [],
            "status": "completed",
            **overrides,
        }
    )


def resolver_with(*replies: str) -> tuple[ProviderResolver, FakeProvider]:
    provider = FakeProvider(config_id=uuid.uuid4(), responses=list(replies))
    return ProviderResolver(primary=provider, max_retries=0), provider


PLAN: Plan = default_plan("Explain nitrate in the water", revision_rounds=2)


def high_finding() -> Finding:
    return Finding(
        kind="citation",
        severity="high",
        detail="the draft cites [S9], which is not one of this run's sources",
        source_ids=["S9"],
    )


async def test_a_high_finding_turns_approval_into_a_revision_request():
    result = await reviewer.review_draft(
        resolver_with(approve_reply())[0],
        objective="Explain nitrate",
        instructions=None,
        plan=PLAN,
        markdown="# Draft\n\nNitrate was 4.1 mg/L [S9].",
        findings=[high_finding()],
        round_number=0,
        max_rounds=2,
        max_tokens=512,
    )

    assert result.review is not None
    assert result.review.verdict == "revise"
    # The model's own notes are kept, and the mechanical reason is added rather than
    # substituted: the writer needs both.
    assert any("S9" in note for note in result.review.revision_notes)
    assert any("changed to revise" in warning for warning in result.warnings)


async def test_a_medium_finding_does_not_block_approval():
    """A model's judgement that a claim is overstated is an opinion, so it informs the
    reviewer's verdict instead of overriding it. Only mechanical failures are binding."""
    result = await reviewer.review_draft(
        resolver_with(approve_reply())[0],
        objective="Explain nitrate",
        instructions=None,
        plan=PLAN,
        markdown="# Draft\n\nNitrate was 4.1 mg/L [S1].",
        findings=[
            Finding(
                kind="support",
                severity="medium",
                claim="Nitrate was 4.1 mg/L",
                detail="the source says 4.0-4.2 mg/L",
            )
        ],
        round_number=0,
        max_rounds=2,
        max_tokens=512,
    )

    assert result.review is not None
    assert result.review.verdict == "approve"
    assert result.warnings == []


async def test_approval_with_no_findings_is_left_alone():
    result = await reviewer.review_draft(
        resolver_with(approve_reply())[0],
        objective="Explain nitrate",
        instructions=None,
        plan=PLAN,
        markdown="# Draft\n\nNitrate was 4.1 mg/L [S1].",
        findings=[],
        round_number=0,
        max_rounds=2,
        max_tokens=512,
    )

    assert result.review is not None
    assert result.review.verdict == "approve"
    assert result.review.revision_notes == []


async def test_the_prompt_states_how_many_rounds_remain():
    """The reviewer is told the ceiling so its notes are proportionate; the engine is
    what enforces it. This checks the reviewer is not being asked to guess."""
    resolver, provider = resolver_with(approve_reply())

    await reviewer.review_draft(
        resolver,
        objective="Explain nitrate",
        instructions=None,
        plan=PLAN,
        markdown="# Draft\n\nNitrate was 4.1 mg/L [S1].",
        findings=[],
        round_number=1,
        max_rounds=2,
        max_tokens=512,
    )

    user_message = provider.calls[-1]["messages"][-1]["content"]
    assert "revision round 1 of at most 2" in user_message
    assert "Revision rounds remaining after this one: 1." in user_message
