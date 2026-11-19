"""The eval suite's own tests (plan Phase 6).

An eval suite that is wrong is worse than no eval suite: it produces a number that people
trust. So every rule the report depends on is pinned here, offline and without a model:
the golden set loads and is well-formed, each mechanical check decides the case it names,
and the arithmetic that turns rubric items into a score behaves the same way twice.
"""

from __future__ import annotations

import json

import pytest

from app.eval.checks import CheckContext, SourceSummary, run_check
from app.eval.scoring import (
    EvalReport,
    RubricVerdict,
    TaskResult,
    aggregate,
    meets_expectations,
    render_markdown,
    score_task,
)
from app.eval.tasks import GoldenTask, RubricItem, load_tasks

SRC = [
    SourceSummary(source_id="S1", title="A", url="https://a.example/x"),
    SourceSummary(source_id="S2", title="B", url="https://b.example/y"),
]
CTX = CheckContext(
    deliverable="# Title\n\nA claim [S1]. Another claim [S2].\n",
    sources=SRC,
    findings=[],
    status="completed",
)


# --- the golden set -------------------------------------------------------


def test_the_golden_set_has_five_tasks_with_unique_ids():
    tasks = load_tasks()

    assert len(tasks) == 5
    assert len({task.id for task in tasks}) == 5


def test_every_golden_task_is_graded_mechanically_as_well_as_by_a_model():
    # A task with no mechanical item scores purely on the judge's opinion, which is the
    # thing the suite exists to check.
    for task in load_tasks():
        assert task.mechanical_items, f"{task.id} has no mechanical rubric item"
        assert task.judged_items, f"{task.id} has no judged rubric item"


def test_a_misspelled_check_is_refused_rather_than_scoring_zero(tmp_path):
    payload = json.loads(_first_task_json())
    payload["rubric"] = [
        {"id": "typo", "kind": "mechanical", "check": "citationz_resolve", "weight": 1,
         "description": "d"}
    ]
    (tmp_path / "01-broken.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="unknown check"):
        load_tasks(tmp_path)


def test_a_task_with_no_mechanical_item_is_refused(tmp_path):
    payload = json.loads(_first_task_json())
    payload["rubric"] = [
        {"id": "opinion", "kind": "judged", "weight": 1, "description": "d"}
    ]
    (tmp_path / "01-broken.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="no mechanical"):
        load_tasks(tmp_path)


def _first_task_json() -> str:
    from app.eval.tasks import GOLDEN_DIR

    return (GOLDEN_DIR / "01-regulatory-threshold.json").read_text(encoding="utf-8")


# --- mechanical checks ----------------------------------------------------


def test_citations_resolve_when_every_marker_names_a_retrieved_source():
    outcome = run_check("citations_resolve", CTX)

    assert outcome.passed is True
    assert "2 citations" in outcome.detail


def test_citations_fail_when_a_marker_names_a_source_that_was_never_retrieved():
    context = CheckContext(deliverable="A claim [S7].", sources=SRC)

    outcome = run_check("citations_resolve", context)

    assert outcome.passed is False
    assert "S7" in outcome.detail


def test_a_draft_with_no_citations_fails_even_though_nothing_is_unresolved():
    # Passed vacuously before: no unknown markers, because there were no markers at all.
    context = CheckContext(deliverable="A claim with no marker.", sources=SRC)

    outcome = run_check("citations_resolve", context)

    assert outcome.passed is False
    assert "cites nothing" in outcome.detail


def test_a_run_with_no_sources_is_not_failed_for_missing_citations():
    context = CheckContext(deliverable="Prose only.", sources=[])

    assert run_check("citations_resolve", context).passed is True


def test_min_sources_compares_the_count_against_the_rubric():
    assert run_check("min_sources", CTX, 2).passed is True
    assert run_check("min_sources", CTX, 3).passed is False


def test_distinct_hosts_counts_publishers_not_results():
    context = CheckContext(
        deliverable="x",
        sources=[
            SourceSummary("S1", "a", "https://www.example.com/1"),
            SourceSummary("S2", "b", "https://example.com/2"),
            SourceSummary("S3", "c", "https://other.example/3"),
        ],
    )

    outcome = run_check("distinct_source_hosts", context, 2)

    assert outcome.passed is True
    assert "2 distinct publishers" in outcome.detail


def test_word_count_bounds_are_inclusive_and_an_empty_draft_always_fails():
    assert run_check("word_count", CTX, [1, 10]).passed is True
    assert run_check("word_count", CTX, [1, 2]).passed is False
    empty = run_check("word_count", CheckContext("   ", []), [1, 10])
    assert empty.passed is False
    assert "no deliverable" in empty.detail


def test_high_findings_are_counted_from_the_run_record():
    context = CheckContext(
        deliverable="x",
        findings=[{"kind": "citation", "severity": "high", "detail": "cites [S9]"}],
    )

    outcome = run_check("no_high_findings", context, 0)

    assert outcome.passed is False
    assert "cites [S9]" in outcome.detail


def test_required_sections_match_a_markdown_heading_case_insensitively():
    context = CheckContext(deliverable="# Title\n\n## Bottom Line\n\nbody\n")

    assert run_check("required_sections", context, ["bottom line"]).passed is True
    missing = run_check("required_sections", context, ["limitations"])
    assert missing.passed is False
    assert "limitations" in missing.detail


# --- scoring --------------------------------------------------------------


def _task(*items: RubricItem) -> GoldenTask:
    return GoldenTask(
        id="t",
        title="T",
        objective="O",
        stresses="S",
        rubric=tuple(items),
    )


def test_a_task_that_meets_every_item_scores_one_hundred():
    task = _task(
        RubricItem("c", "mechanical", 2, "citations", check="citations_resolve"),
        RubricItem("j", "judged", 1, "judgement"),
    )

    score, items = score_task(
        task, context=CTX, judged={"j": RubricVerdict(score=2, reason="fine")}
    )

    assert score == 100.0
    assert [item.points for item in items] == [4.0, 2.0]


def test_weights_decide_the_score_not_the_item_count():
    task = _task(
        RubricItem("c", "mechanical", 2, "citations", check="citations_resolve"),
        RubricItem("j", "judged", 1, "judgement"),
    )

    # Mechanical passes (4/4), judgement is absent (0/2): 4/6, not "one of two items".
    score, _items = score_task(task, context=CTX, judged={})

    assert round(score, 1) == 66.7


def test_an_unjudged_item_scores_zero_and_says_so_rather_than_being_skipped():
    task = _task(RubricItem("j", "judged", 1, "judgement"))

    score, items = score_task(task, context=CTX, judged={})

    assert score == 0.0
    assert items[0].detail == "not judged"


def test_a_failed_mechanical_item_scores_zero_points_and_keeps_the_reason():
    task = _task(RubricItem("c", "mechanical", 1, "citations", check="min_sources", argument=5))

    score, items = score_task(task, context=CTX, judged={})

    assert score == 0.0
    assert items[0].passed is False
    assert "2 sources retrieved, 5 required" in items[0].detail


# --- aggregation and expectations ----------------------------------------


def _result(task_id: str, score: float, **kwargs) -> TaskResult:
    base = TaskResult(
        task_id=task_id,
        title=task_id,
        status=kwargs.pop("status", "completed"),
        score=score,
        passed_expectations=kwargs.pop("passed_expectations", True),
        **kwargs,
    )
    return base


def test_aggregate_reports_the_worst_task_as_well_as_the_mean():
    results = [_result("a", 100.0), _result("b", 40.0)]

    agg = aggregate(results)

    assert agg["mean_score"] == 70.0
    assert agg["min_score"] == 40.0
    assert agg["tasks"] == 2


def test_a_failed_run_stays_in_the_average_instead_of_disappearing_from_it():
    # Dropping failures would make the suite improve exactly when the product got worse.
    results = [
        _result("a", 100.0),
        _result(
            "b",
            0.0,
            status="failed",
            passed_expectations=False,
            error_code="provider_connection",
        ),
    ]

    agg = aggregate(results)

    assert agg["mean_score"] == 50.0
    assert agg["failed_tasks"] == ["b"]
    assert agg["error_codes"] == ["provider_connection"]


def test_empty_suite_aggregates_to_nothing_rather_than_dividing_by_zero():
    assert aggregate([]) == {"tasks": 0}


def test_expectations_reject_a_failed_status_even_with_a_high_score():
    task = GoldenTask(id="t", title="T", objective="O", stresses="S")
    result = _result("t", 95.0, status="failed", passed_expectations=True)

    assert meets_expectations(task, result) is False


def test_expectations_reject_a_low_score_even_on_a_completed_run():
    task = GoldenTask(id="t", title="T", objective="O", stresses="S")
    result = _result("t", 10.0)

    assert meets_expectations(task, result) is False


def test_expectations_allow_findings_up_to_the_task_ceiling():
    task = GoldenTask(
        id="t",
        title="T",
        objective="O",
        stresses="S",
        expectations=__import__(
            "app.eval.tasks", fromlist=["Expectations"]
        ).Expectations(max_high_findings=1),
    )

    assert meets_expectations(task, _result("t", 90.0, findings={"high": 1})) is True
    assert meets_expectations(task, _result("t", 90.0, findings={"high": 2})) is False


def test_markdown_report_lists_failed_items_with_their_reason():
    task = _task(RubricItem("c", "mechanical", 1, "citations", check="min_sources", argument=4))
    score, items = score_task(task, context=CTX, judged={})
    report = EvalReport(
        label="baseline",
        suite="golden-v1",
        results=[
            TaskResult(
                task_id="regulatory-threshold",
                title="T",
                status="completed",
                score=score,
                passed_expectations=False,
                items=items,
                findings={"high": 0, "medium": 1, "low": 0},
            )
        ],
    )

    markdown = render_markdown(report)

    assert "baseline" in markdown
    assert "regulatory-threshold" in markdown
    assert "`c` (mechanical)" in markdown
    assert "2 sources retrieved, 4 required" in markdown
    assert "not an independent measurement" in markdown


# --- the judge's contract -------------------------------------------------


def test_the_verdict_schema_refuses_a_score_outside_zero_to_two():
    with pytest.raises(ValueError):
        RubricVerdict(score=3, reason="too generous")
    with pytest.raises(ValueError):
        RubricVerdict(score=1, reason="")
