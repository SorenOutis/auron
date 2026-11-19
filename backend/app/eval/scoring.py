"""Turning a finished run into a score, and five scores into a report.

Scoring is deliberately blunt: every rubric item is worth two points per unit of weight,
mechanical items score 2 or 0, judged items score 0, 1 or 2 from the model. The weight
carries the opinion about importance; nothing else does. That way a score that drops can
be traced to a named item rather than to a change in a formula.

A report also records what *did not* count. A run that failed has no deliverable to grade,
so it scores zero rather than being dropped from the average — dropping it would make the
suite's number improve exactly when the product got worse.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.eval.checks import CheckContext, CheckOutcome, run_check
from app.eval.tasks import GoldenTask


class RubricVerdict(BaseModel):
    """The only thing the judge is allowed to say."""

    score: int = Field(ge=0, le=2)
    reason: str = Field(min_length=1, max_length=600)


@dataclass
class ItemResult:
    id: str
    kind: str
    weight: int
    description: str
    points: float
    max_points: int
    detail: str

    @property
    def passed(self) -> bool:
        return self.points >= self.max_points

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "weight": self.weight,
            "description": self.description,
            "points": self.points,
            "max_points": self.max_points,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass
class TaskResult:
    task_id: str
    title: str
    status: str
    score: float
    passed_expectations: bool
    items: list[ItemResult] = field(default_factory=list)
    run_id: str | None = None
    model_name: str | None = None
    provider_type: str | None = None
    #: True when the resolver switched vendors mid-run. A run measured on the fallback is
    #: not the same measurement as one on the primary, so it cannot be silently dropped.
    fallback_used: bool = False
    error_code: str | None = None
    duration_s: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    steps: int = 0
    sources: int = 0
    findings: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def failed_items(self) -> list[ItemResult]:
        return [item for item in self.items if not item.passed]

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "title": self.title,
            "status": self.status,
            "score": round(self.score, 1),
            "passed_expectations": self.passed_expectations,
            "run_id": self.run_id,
            "model_name": self.model_name,
            "provider_type": self.provider_type,
            "fallback_used": self.fallback_used,
            "error_code": self.error_code,
            "duration_s": round(self.duration_s, 1),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "steps": self.steps,
            "sources": self.sources,
            "findings": self.findings,
            "notes": self.notes,
            "items": [item.as_dict() for item in self.items],
        }


def score_task(
    task: GoldenTask,
    *,
    context: CheckContext,
    judged: dict[str, RubricVerdict] | None = None,
) -> tuple[float, list[ItemResult]]:
    """Score one task from a finished run.

    A judged item with no verdict scores zero and says so, rather than being skipped.
    Skipping would silently raise the score whenever the judge failed to answer.
    """
    judged = judged or {}
    items: list[ItemResult] = []

    for item in task.rubric:
        if item.kind == "mechanical":
            outcome: CheckOutcome = run_check(item.check or "", context, item.argument)
            items.append(
                ItemResult(
                    id=item.id,
                    kind=item.kind,
                    weight=item.weight,
                    description=item.description,
                    points=float(item.max_points if outcome.passed else 0),
                    max_points=item.max_points,
                    detail=outcome.detail,
                )
            )
            continue

        verdict = judged.get(item.id)
        detail = "not judged" if verdict is None else verdict.reason
        items.append(
            ItemResult(
                id=item.id,
                kind=item.kind,
                weight=item.weight,
                description=item.description,
                points=float((verdict.score if verdict else 0) * item.weight),
                max_points=item.max_points,
                detail=detail,
            )
        )

    return score_items(items), items


def score_items(items: list[ItemResult]) -> float:
    earned = sum(item.points for item in items)
    possible = sum(item.max_points for item in items)
    return 100.0 * earned / possible if possible else 0.0


def meets_expectations(task: GoldenTask, result: TaskResult) -> bool:
    if result.status not in task.expectations.allowed_statuses:
        return False
    if result.score < task.expectations.min_score:
        return False
    return result.findings.get("high", 0) <= task.expectations.max_high_findings


@dataclass
class EvalReport:
    label: str
    suite: str
    results: list[TaskResult]
    model_name: str | None = None
    provider_type: str | None = None
    created_at: str | None = None
    notes: list[str] = field(default_factory=list)

    def aggregate(self) -> dict[str, Any]:
        return aggregate(self.results)

    def as_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "suite": self.suite,
            "model_name": self.model_name,
            "provider_type": self.provider_type,
            "created_at": self.created_at,
            "notes": self.notes,
            "aggregate": self.aggregate(),
            "results": [result.as_dict() for result in self.results],
        }


def aggregate(results: list[TaskResult]) -> dict[str, Any]:
    """Suite-level numbers, including the unflattering ones."""
    if not results:
        return {"tasks": 0}

    scores = [result.score for result in results]
    items = [item for result in results for item in result.items]
    mechanical = [item for item in items if item.kind == "mechanical"]
    judged = [item for item in items if item.kind == "judged"]
    latencies = [result.duration_s for result in results if result.duration_s > 0]

    return {
        "tasks": len(results),
        "mean_score": round(statistics.fmean(scores), 1),
        "min_score": round(min(scores), 1),
        "max_score": round(max(scores), 1),
        "tasks_meeting_expectations": sum(1 for r in results if r.passed_expectations),
        "mechanical_pass_rate": round(
            100.0 * sum(1 for item in mechanical if item.passed) / len(mechanical), 1
        )
        if mechanical
        else None,
        "judged_mean": round(statistics.fmean([item.points / item.weight for item in judged]), 2)
        if judged
        else None,
        "judged_items": len(judged),
        "failed_tasks": [r.task_id for r in results if not r.passed_expectations],
        "error_codes": sorted({r.error_code for r in results if r.error_code}),
        "total_tokens_in": sum(r.tokens_in for r in results),
        "total_tokens_out": sum(r.tokens_out for r in results),
        "median_duration_s": round(statistics.median(latencies), 1) if latencies else None,
        "findings": {
            severity: sum(r.findings.get(severity, 0) for r in results)
            for severity in ("high", "medium", "low")
        },
        "fallback_tasks": [r.task_id for r in results if r.fallback_used],
        "judge": "same model as the run; not an independent measurement",
    }


def render_markdown(report: EvalReport) -> str:
    """A report a person can read in a pull request."""
    agg = report.aggregate()
    lines = [
        f"# Eval — {report.label}",
        "",
        f"- Suite: `{report.suite}`",
        f"- Model: `{report.model_name or 'unknown'}` ({report.provider_type or 'unknown'})",
        f"- Mean score: **{agg.get('mean_score')}** of 100 across {agg.get('tasks')} tasks",
        f"- Tasks meeting expectations: {agg.get('tasks_meeting_expectations')}"
        f"/{agg.get('tasks')}",
        f"- Mechanical items passed: {agg.get('mechanical_pass_rate')}%",
        f"- Tokens: {agg.get('total_tokens_in')} in / {agg.get('total_tokens_out')} out",
        "",
        "| Task | Status | Score | Findings (h/m/l) | Meets |",
        "|---|---|---|---|---|",
    ]
    for result in report.results:
        findings = result.findings
        lines.append(
            f"| {result.task_id} | {result.status} | {result.score:.0f} | "
            f"{findings.get('high', 0)}/{findings.get('medium', 0)}/{findings.get('low', 0)} | "
            f"{'yes' if result.passed_expectations else 'no'} |"
        )

    failures = [item for result in report.results for item in result.failed_items]
    if failures:
        lines += ["", "## Failed rubric items", ""]
        for result in report.results:
            for item in result.failed_items:
                lines.append(f"- **{result.task_id}** / `{item.id}` ({item.kind}): {item.detail}")

    lines += ["", f"_{agg.get('judge')}_", ""]
    return "\n".join(lines)


__all__ = [
    "EvalReport",
    "ItemResult",
    "RubricVerdict",
    "TaskResult",
    "aggregate",
    "meets_expectations",
    "render_markdown",
    "score_items",
    "score_task",
]