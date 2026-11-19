"""The golden set (plan Phase 6).

Five tasks, each chosen because it breaks a different thing. A set of five easy questions
would produce a score of 100% and teach nothing, so these lean on the failures Auron is
most likely to have: a number that must be exact, a disagreement that must not be
resolved by fiat, a gap that must be admitted, a regime that changed recently, and three
quantities that must be made comparable.

Rubric items are data, not code: `kind: mechanical` names a function in `checks.py` and
carries its argument, `kind: judged` carries a criterion for the model to grade.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GOLDEN_DIR = Path(__file__).parent / "golden"

#: Every golden task must be graded on at least this much determinism, or the suite
#: drifts into "the model says it is fine", which is the thing being measured.
MIN_MECHANICAL_ITEMS = 1


@dataclass(frozen=True)
class RubricItem:
    id: str
    kind: str
    weight: int
    description: str
    check: str | None = None
    argument: Any = None

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RubricItem:
        return cls(
            id=payload["id"],
            kind=payload["kind"],
            weight=int(payload["weight"]),
            description=payload["description"],
            check=payload.get("check"),
            argument=payload.get("argument"),
        )

    @property
    def max_points(self) -> int:
        return 2 * self.weight


@dataclass(frozen=True)
class Expectations:
    allowed_statuses: tuple[str, ...] = ("completed", "completed_with_findings")
    min_score: float = 60.0
    max_high_findings: int = 0

    @classmethod
    def from_dict(cls, payload: dict[str, Any] | None) -> Expectations:
        payload = payload or {}
        return cls(
            allowed_statuses=tuple(payload.get("allowed_statuses", cls.allowed_statuses)),
            min_score=float(payload.get("min_score", cls.min_score)),
            max_high_findings=int(payload.get("max_high_findings", cls.max_high_findings)),
        )


@dataclass(frozen=True)
class GoldenTask:
    id: str
    title: str
    objective: str
    stresses: str
    rubric: tuple[RubricItem, ...] = field(default_factory=tuple)
    expectations: Expectations = field(default_factory=Expectations)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GoldenTask:
        return cls(
            id=payload["id"],
            title=payload["title"],
            objective=payload["objective"],
            stresses=payload.get("stresses", ""),
            rubric=tuple(RubricItem.from_dict(item) for item in payload["rubric"]),
            expectations=Expectations.from_dict(payload.get("expectations")),
        )

    @property
    def mechanical_items(self) -> tuple[RubricItem, ...]:
        return tuple(item for item in self.rubric if item.kind == "mechanical")

    @property
    def judged_items(self) -> tuple[RubricItem, ...]:
        return tuple(item for item in self.rubric if item.kind == "judged")


def load_tasks(directory: Path | None = None) -> list[GoldenTask]:
    """Load the golden set in id order, validating what a score depends on.

    Failing loudly here is deliberate: a typo in `check` would otherwise score a task as
    passing because nothing ran, which is the one error an eval suite must never make.
    """
    from app.eval.checks import CHECKS

    root = directory or GOLDEN_DIR
    tasks: list[GoldenTask] = []
    for path in sorted(root.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        task = GoldenTask.from_dict(payload)
        if len(task.mechanical_items) < MIN_MECHANICAL_ITEMS:
            raise ValueError(f"golden task {task.id!r} has no mechanical rubric items")
        for item in task.mechanical_items:
            if item.check not in CHECKS:
                raise ValueError(
                    f"golden task {task.id!r} names unknown check {item.check!r}; "
                    f"known checks: {', '.join(sorted(CHECKS))}"
                )
        tasks.append(task)

    ids = [task.id for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("golden task ids must be unique")
    if not tasks:
        raise ValueError(f"no golden tasks found under {root}")
    return tasks
