"""The golden set, run against the fake provider, stored, and read back (plan Phase 6).

The suite itself is run by a person against a real model, but everything around it — the
five runs, the mechanical checks reading real run records, the scoring, the persistence, and
the API — is exercised here offline. A scoring bug would otherwise only ever show up in a
manual run, which is the run nobody repeats often enough to notice.

The judge is stubbed: this test is about the pipeline, not about what a model thinks of a
draft. The stub also lets the test assert that a judged item's score reaches the report,
which a real judge could not do deterministically.
"""

from __future__ import annotations

import uuid

import pytest
from workflow_stack import stack_lifecycle

from app.eval.runner import run_suite
from app.eval.scoring import RubricVerdict
from app.eval.tasks import load_tasks
from app.services.evals import store_report

pytestmark = pytest.mark.integration


class StubJudge:
    """Scores every judged item 2, except one, so the report has a visible difference."""

    def __init__(self) -> None:
        self.calls = 0

    async def verdict(self, task, item, deliverable, source_titles=None) -> RubricVerdict:
        self.calls += 1
        if item.id == "admits-the-gap":
            return RubricVerdict(score=0, reason="stub: the draft does not admit a gap")
        return RubricVerdict(score=2, reason="stub: criterion met")


async def test_the_suite_runs_five_real_runs_and_stores_one_report():
    judge = StubJudge()
    async with stack_lifecycle() as stack:
        tasks = load_tasks()
        report = await run_suite(
            label="ci-baseline",
            maker=stack.maker,
            user=stack.user,
            settings=stack.settings,
            tasks=tasks,
            judge=judge,
        )

        assert len(report.results) == 5
        assert judge.calls == sum(len(task.judged_items) for task in tasks)
        # The fake provider returns a well-formed plan and writers, so the runs complete;
        # what the checks catch is the fixture's content, which is short and cites S1/S2.
        for result in report.results:
            assert result.run_id is not None
            assert result.steps >= 3
            assert 0.0 <= result.score <= 100.0

        async with stack.maker() as session:
            row = await store_report(session, stack.user.id, report)
            report_id = row.id

        async with stack.client() as client:
            listing = await client.get("/api/evals")
            assert listing.status_code == 200, listing.text
            body = listing.json()
            assert body["total"] == 1
            summary = body["items"][0]
            assert summary["label"] == "ci-baseline"
            assert summary["suite"] == "golden-v1"
            assert summary["aggregate"]["tasks"] == 5

            detail = await client.get(f"/api/evals/{report_id}")
            assert detail.status_code == 200, detail.text
            payload = detail.json()

    assert len(payload["results"]) == 5
    gap = next(item for item in payload["results"] if item["task_id"] == "evidence-gap")
    judged = next(item for item in gap["items"] if item["id"] == "admits-the-gap")
    assert judged["points"] == 0
    assert "does not admit a gap" in judged["detail"]
    # The stub scored the other judged item 2, and that reaches the stored report.
    other = next(
        item
        for item in gap["items"]
        if item["kind"] == "judged" and item["id"] != "admits-the-gap"
    )
    assert other["points"] == other["max_points"]


async def test_the_report_records_which_model_actually_answered():
    async with stack_lifecycle() as stack:
        report = await run_suite(
            label="attribution",
            maker=stack.maker,
            user=stack.user,
            settings=stack.settings,
            tasks=load_tasks()[:1],
            judge=StubJudge(),
        )

    assert report.results[0].model_name == stack.primary.model_name


async def test_a_report_belonging_to_another_account_is_not_found():
    async with stack_lifecycle() as stack:
        report = await run_suite(
            label="private",
            maker=stack.maker,
            user=stack.user,
            settings=stack.settings,
            tasks=load_tasks()[:1],
            judge=StubJudge(),
        )
        async with stack.maker() as session:
            row = await store_report(session, stack.user.id, report)

        # Same 404-not-403 rule as providers: existence is not the caller's business.
        from app.core.errors import NotFoundError
        from app.services.evals import get_report

        async with stack.maker() as session:
            with pytest.raises(NotFoundError):
                await get_report(session, uuid.uuid4(), row.id)


async def test_a_task_measured_on_the_fallback_provider_is_labelled_as_such():
    """Found by mutation testing: nothing checked that the fallback is recorded.

    An eval run that quietly switched vendors measured a different model, and comparing
    that report to one that did not switch is comparing two different things.
    """
    from workflow_stack import ScriptedProvider

    from app.providers.base import ErrorClass

    def split_factory(config, _settings):
        if config.provider_type != "openai":  # the fallback in the stack fixture
            return ScriptedProvider(
                config_id=config.id, model_name=config.model_name, provider_type="ollama"
            )
        return ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
            fail_with=ErrorClass.CONNECTION,
            fail_times=99,
        )

    async with stack_lifecycle(provider_factory=split_factory) as stack:
        report = await run_suite(
            label="fell-back",
            maker=stack.maker,
            user=stack.user,
            settings=stack.settings,
            tasks=load_tasks()[:1],
            judge=StubJudge(),
        )

    result = report.results[0]
    assert result.status in {"completed", "completed_with_findings"}
    assert result.fallback_used is True
    assert any("fell back" in note for note in result.notes)
    assert report.aggregate()["fallback_tasks"] == [result.task_id]


async def test_a_task_whose_run_fails_is_scored_zero_and_says_why():
    from workflow_stack import ScriptedProvider

    from app.providers.base import ErrorClass

    def broken(config, _settings):
        return ScriptedProvider(
            config_id=config.id,
            model_name=config.model_name,
            fail_with=ErrorClass.CONNECTION,
            fail_times=99,
        )

    async with stack_lifecycle(provider_factory=broken) as stack:
        report = await run_suite(
            label="failing",
            maker=stack.maker,
            user=stack.user,
            settings=stack.settings,
            tasks=load_tasks()[:1],
            judge=StubJudge(),
        )

    result = report.results[0]
    assert result.status == "failed"
    assert result.error_code == "provider_connection"
    assert result.passed_expectations is False
    assert any("does not accept" in note for note in result.notes)
