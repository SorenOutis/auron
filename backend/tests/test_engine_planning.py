"""Pure planning and budget helpers, without a database or a model call."""

from __future__ import annotations

from app.core.settings import Settings
from app.schemas.agent import Plan, chat_plan
from app.workflows.engine import Budgets, WorkflowEngine, planned_nodes
from app.workflows.planning import apply_run_mode


def test_planned_nodes_follows_only_the_branches_the_plan_enabled():
    assert planned_nodes(Plan()) == ["orchestrator", "research", "writer"]
    assert planned_nodes(
        Plan(include_analysis=True, include_fact_check=True, include_review=True)
    ) == ["orchestrator", "research", "analysis", "writer", "fact_check", "review"]


def test_budget_overrides_accept_only_known_positive_integers():
    settings = Settings(_env_file=None)

    budgets = Budgets.from_settings(
        settings,
        {
            "max_steps": 3,
            "max_tokens_per_workflow": 0,
            "max_sources_per_run": -1,
            "max_wallclock_seconds": "600",
            "not_a_budget": 99,
        },
    )

    assert budgets.max_steps == 3
    # Rejected overrides keep the configured default instead of disabling the limit.
    assert budgets.max_tokens_per_workflow == settings.max_tokens_per_workflow
    assert budgets.max_sources_per_run == settings.max_sources_per_run
    assert budgets.max_wallclock_seconds == settings.max_wallclock_seconds
    assert "not_a_budget" not in budgets.as_dict()


def test_budget_dict_carries_every_limit_the_engine_reads():
    assert set(Budgets().as_dict()) == {
        "max_steps",
        "max_revision_rounds",
        "max_step_retries",
        "max_tokens_per_workflow",
        "max_wallclock_seconds",
        "max_sources_per_run",
        "max_tokens_per_call",
    }


def test_restore_empty_checkpoint_returns_empty_state():
    engine = WorkflowEngine.__new__(WorkflowEngine)
    assert engine._restore({"state": {}}) == {}


def test_planned_nodes_skips_research_when_disabled():
    assert planned_nodes(chat_plan("hello")) == ["orchestrator", "writer"]


def test_apply_run_mode_enforces_each_mode():
    base = Plan(include_research=True, include_analysis=True, include_review=True)

    chat = apply_run_mode(base, "chat", revision_limit=2)
    assert chat.include_research is False
    assert chat.include_analysis is False
    assert chat.include_fact_check is False
    assert chat.include_review is False
    assert chat.max_revision_rounds == 0

    research = apply_run_mode(base, "research", revision_limit=2)
    assert research.include_research is True
    assert research.include_analysis is False
    assert research.include_fact_check is True
    assert research.include_review is False

    deep = apply_run_mode(Plan(), "deep", revision_limit=3)
    assert deep.include_research is True
    assert deep.include_analysis is True
    assert deep.include_fact_check is True
    assert deep.include_review is True
    assert deep.max_revision_rounds == 3

    auto_no_search = apply_run_mode(
        Plan(include_research=False, include_analysis=True, include_fact_check=True),
        "auto",
        revision_limit=2,
    )
    assert auto_no_search.include_analysis is False
    assert auto_no_search.include_fact_check is False


def test_next_after_orchestrator_routes_chat_straight_to_writer():
    engine = WorkflowEngine.__new__(WorkflowEngine)
    engine.plan = None
    assert engine._next_after_orchestrator({"plan": chat_plan("hi")}) == "writer"
    assert engine._next_after_orchestrator({"plan": Plan()}) == "research"


async def test_writer_direct_chat_skips_research_and_returns_markdown():
    from app.agents import writer
    from app.providers.fake import FakeProvider
    from app.providers.resolver import ProviderResolver
    from app.schemas.agent import ResearchOutput

    resolver = ProviderResolver(
        primary=FakeProvider(responses=["<think>brief</think>\nHi there! How can I help?"]),
        max_retries=0,
    )
    result = await writer.write_draft(
        resolver,
        objective="hi",
        instructions="Be concise.",
        plan=chat_plan("hi"),
        research_output=ResearchOutput(summary="", findings=[]),
        sources=[],
        max_tokens=512,
        direct_chat=True,
    )
    assert result.output.markdown == "Hi there! How can I help?"
    assert result.warnings == []


def test_extract_json_object_handles_trailing_brace_and_single_quotes():
    from app.providers.base import extract_json_object

    assert extract_json_object('{"ok": true} {') == {"ok": True}
    assert extract_json_object(
        "{'include_research': false, 'notes': 'chat only'}{"
    ) == {"include_research": False, "notes": "chat only"}
