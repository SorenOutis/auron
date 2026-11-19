"""Evaluation: a golden set, deterministic checks, and a place to write the score.

The point of this package is to replace *"it looked good when I ran it"* with a number
that can go down. Two rules keep that honest:

- **Mechanical checks come first and are code.** Citation resolution, source count, and
  length are facts about the run. A model grading them would be inventing precision.
- **Judged items are quarantine, not authority.** Each judged item costs one model call
  and returns 0, 1, or 2 with a reason, so a regression shows up as a lower score with a
  readable complaint attached. The judge is the same model the run used, so it is not an
  independent measurement and the report says so.

Nothing here runs in CI against a real endpoint: the unit tests cover the scoring maths
with fixtures, and the suite itself is run deliberately by a person.
"""

from app.eval.checks import CHECKS, CheckOutcome
from app.eval.scoring import (
    EvalReport,
    RubricVerdict,
    TaskResult,
    aggregate,
    score_task,
)
from app.eval.tasks import GoldenTask, RubricItem, load_tasks

__all__ = [
    "CHECKS",
    "CheckOutcome",
    "EvalReport",
    "GoldenTask",
    "RubricItem",
    "RubricVerdict",
    "TaskResult",
    "aggregate",
    "load_tasks",
    "score_task",
]
