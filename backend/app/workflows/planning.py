"""Planning, budgets, control-flow exceptions, and LangGraph state for the workflow engine."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, TypedDict

from app.core.errors import ErrorCode
from app.core.settings import Settings
from app.schemas.agent import (
    PLANNABLE_NODES,
    AnalysisOutput,
    Finding,
    Plan,
    ResearchOutput,
    ReviewOutput,
)
from app.search.base import SearchResult

#: Nodes this build can actually execute. A plan that selects an optional node outside
#: this set is masked rather than allowed to route into a node that does not exist.
#: Phase 5 filled it in; Phase 6+ nodes would be added here, one at a time.
IMPLEMENTED_NODES: frozenset[str] = frozenset({"analysis", "fact_check", "review"})


def planned_nodes(plan: Plan) -> list[str]:
    """The nodes this run intends to execute, in graph order.

    This is what a progress indicator counts against. It is derived from the post-masking
    plan, so a branch this build cannot run is neither planned nor counted — a monitor
    that shows "2 of 5" forever on a three-node run is worse than showing nothing.
    """
    nodes = ["orchestrator"]
    if plan.include_research:
        nodes.append("research")
    if plan.include_analysis:
        nodes.append("analysis")
    nodes.append("writer")
    if plan.include_fact_check:
        nodes.append("fact_check")
    if plan.include_review:
        nodes.append("review")
    return nodes


_TRIVIAL_GREETING_RE = re.compile(
    r"^(?:hi+|hello+|hey+|yo|hola|sup|good\s+(?:morning|afternoon|evening)|"
    r"thanks|thank\s+you|thx|ok|okay|bye|goodbye)"
    r"(?:\s+(?:there|auron|friend|team))?[!.,\s]*$",
    re.I,
)


def is_trivial_greeting(text: str) -> bool:
    """True for pure short greetings/pleasantries that never need planning or search."""
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 40 or "?" in cleaned or "http" in cleaned.lower():
        return False
    return bool(_TRIVIAL_GREETING_RE.match(cleaned))


def apply_run_mode(plan: Plan, mode: str, *, revision_limit: int) -> Plan:
    """Apply an explicit user-selected mode over the planner's proposal."""
    if mode == "chat":
        return plan.model_copy(
            update={
                "include_research": False,
                "include_analysis": False,
                "include_fact_check": False,
                "include_review": False,
                "require_approval": False,
                "max_revision_rounds": 0,
            }
        )
    if mode == "research":
        return plan.model_copy(
            update={
                "include_research": True,
                "include_analysis": False,
                "include_fact_check": True,
                "include_review": False,
            }
        )
    if mode == "deep":
        return plan.model_copy(
            update={
                "include_research": True,
                "include_analysis": True,
                "include_fact_check": True,
                "include_review": True,
                "max_revision_rounds": revision_limit,
            }
        )
    # In auto mode, skipping research also skips nodes that depend on retrieved sources.
    if not plan.include_research:
        return plan.model_copy(
            update={
                "include_analysis": False,
                "include_fact_check": False,
            }
        )
    return plan


def mask_plan(plan: Plan) -> tuple[Plan, list[str]]:
    """Turn off branches this run may not execute, and say which and why.

    Two different refusals share this shape: a branch outside the run's action policy is a
    policy decision, while one this build cannot execute is a version limit. Both are
    flattened before the graph routes on them (plan 5.1) — a boolean branch is the only
    influence a plan has, so a masked branch must not be able to route anyway.
    """
    updates: dict[str, bool] = {}
    unpermitted: list[str] = []
    unimplemented: list[str] = []
    for node in PLANNABLE_NODES:
        flag = f"include_{node}"
        if not getattr(plan, flag):
            continue
        if node not in plan.allowed_actions:
            updates[flag] = False
            unpermitted.append(node)
        elif node not in IMPLEMENTED_NODES:
            updates[flag] = False
            unimplemented.append(node)

    warnings: list[str] = []
    if unpermitted:
        warnings.append(
            "the plan selected "
            + ", ".join(unpermitted)
            + ", which the run's action policy does not allow; skipped"
        )
    if unimplemented:
        warnings.append(
            "the plan selected "
            + ", ".join(unimplemented)
            + ", which this build does not implement yet; skipped"
        )

    if not updates:
        return plan, []
    return plan.model_copy(update=updates), warnings


class EngineError(Exception):
    def __init__(self, error_code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


class RunCancelled(EngineError):
    def __init__(self, message: str = "run cancelled at a node boundary") -> None:
        super().__init__(ErrorCode.CANCELLED, message)


class AwaitingApproval(Exception):
    """Control flow, not a failure: the run is parked, not over.

    Deliberately not an `EngineError`, because every branch that handles `EngineError`
    turns it into a terminal status, and a run waiting for a person must not be written
    down as finished.
    """


@dataclass(frozen=True)
class Budgets:
    """Effective limits, captured in `workflow_runs.budgets_json` at start (plan 5.7)."""

    max_steps: int = 12
    max_revision_rounds: int = 2
    max_step_retries: int = 2
    max_tokens_per_workflow: int = 200_000
    max_wallclock_seconds: int = 900
    max_sources_per_run: int = 10
    max_tokens_per_call: int = 2048

    @classmethod
    def from_settings(cls, settings: Settings, overrides: dict[str, Any] | None = None) -> Budgets:
        defaults = cls(
            max_steps=settings.max_steps,
            max_revision_rounds=settings.max_revision_rounds,
            max_step_retries=settings.max_step_retries,
            max_tokens_per_workflow=settings.max_tokens_per_workflow,
            max_wallclock_seconds=settings.max_wallclock_seconds,
            max_sources_per_run=settings.max_sources_per_run,
            max_tokens_per_call=settings.model_max_tokens,
        )
        if not overrides:
            return defaults
        allowed = {field: getattr(defaults, field) for field in defaults.__dataclass_fields__}
        merged = {**allowed}
        for key, value in overrides.items():
            if key in merged and isinstance(value, int) and value > 0:
                merged[key] = value
        return cls(**merged)

    def as_dict(self) -> dict[str, int]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}


class GraphState(TypedDict, total=False):
    plan: Plan
    research: ResearchOutput
    analysis: AnalysisOutput
    sources: list[SearchResult]
    warnings: list[str]
    #: Which draft this is. 0 is the first draft; each revision increments it, and it
    #: keys the step rows (`writer.r1`) so a revision never overwrites its predecessor.
    round: int
    #: The round the last review judged. Kept separately from `round` because the review
    #: node has already incremented `round` by the time the router reads the state, and
    #: comparing the incremented value ended the loop one revision early.
    reviewed_round: int
    #: The Reviewer's notes from the previous round, passed to the Writer as a list.
    revision_notes: list[str]
    #: The current draft. Declared because LangGraph only carries channels the schema
    #: knows about: an undeclared key is dropped when a node's return is merged into the
    #: state, so the fact check and the review were silently reading the draft from the run
    #: row instead. That worked until a checkpoint had to come back out of the database.
    draft: str
    #: Everything the fact check said about the current draft.
    findings: list[Finding]
    review: ReviewOutput
