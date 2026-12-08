"""The workflow engine (plan 5.1, 5.7, 11.3, 12).

A run is a compiled LangGraph over a fixed topology: orchestrator → research → writer,
with conditional edges reserved for the optional nodes that arrive in Phase 5. The plan
chooses which optional branches run; it cannot add nodes, reorder them, or change
budgets, because those live in `budgets_json` and in this module.

Three rules the engine enforces so prompts do not have to be trusted:

- **Budgets are checked before work, not after it.** Step count, token ceiling, and
  wallclock are gates at node boundaries.
- **Cancellation is cooperative.** The flag is re-read from the database at every node
  boundary, because a node in the middle of a provider call cannot be interrupted safely.
- **One retry budget.** The resolver is built with zero internal retries inside a run, so
  `max_step_retries` is the total number of attempts, not a multiplier of two retry
  layers.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypedDict
from urllib.parse import urlparse

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import analyst, fact_checker, orchestrator, researcher, reviewer, writer
from app.agents.common import AgentError, AgentResult
from app.core.errors import ErrorCode
from app.core.redaction import redact
from app.core.settings import Settings
from app.db.models import (
    Workflow,
    WorkflowReview,
    WorkflowRun,
    WorkflowSource,
    WorkflowStep,
)
from app.providers.base import ErrorClass, ProviderError
from app.providers.resolver import ProviderResolver
from app.schemas.agent import (
    PLANNABLE_NODES,
    AnalysisOutput,
    FactCheckOutput,
    Finding,
    Plan,
    ResearchOutput,
    ReviewOutput,
    WriterOutput,
)
from app.search.base import SearchProvider, SearchResult
from app.workflows.draft_diff import DraftDiff, build_draft_diff
from app.workflows.events import EventRecorder
from app.workflows.states import (
    TERMINAL_STATUSES,
    EventType,
    RunStatus,
    assert_transition,
    can_transition,
)

logger = logging.getLogger(__name__)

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
    nodes = ["orchestrator", "research"]
    if plan.include_analysis:
        nodes.append("analysis")
    nodes.append("writer")
    if plan.include_fact_check:
        nodes.append("fact_check")
    if plan.include_review:
        nodes.append("review")
    return nodes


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


_AGENT_VERSIONS: dict[str, str] = {
    "orchestrator": orchestrator.VERSION,
    "researcher": researcher.VERSION,
    "analyst": analyst.VERSION,
    "writer": writer.VERSION,
    "fact_checker": fact_checker.VERSION,
    "reviewer": reviewer.VERSION,
}

_PROVIDER_ERROR_CODES: dict[ErrorClass, ErrorCode] = {
    ErrorClass.CONNECTION: ErrorCode.PROVIDER_CONNECTION,
    ErrorClass.AUTH: ErrorCode.PROVIDER_AUTH,
    ErrorClass.INVALID_CONFIG: ErrorCode.PROVIDER_INVALID_CONFIG,
    ErrorClass.RATE_LIMIT: ErrorCode.PROVIDER_RATE_LIMIT,
    ErrorClass.QUOTA: ErrorCode.PROVIDER_QUOTA,
    ErrorClass.PROMPT_TOO_LONG: ErrorCode.PROVIDER_PROMPT_TOO_LONG,
    ErrorClass.SCHEMA_VALIDATION: ErrorCode.SCHEMA_VALIDATION,
    ErrorClass.CONTENT_FILTER: ErrorCode.CONTENT_FILTER,
    ErrorClass.UNKNOWN: ErrorCode.PROVIDER_CONNECTION,
}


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
    #: What changed in this draft since the previous round, when there was one. Kept in
    #: the state so the approval preview can show the delta without a second query.
    revision_diff: DraftDiff
    #: Everything the fact check said about the current draft.
    findings: list[Finding]
    review: ReviewOutput


class WorkflowEngine:
    """Executes one run. Construction is cheap; `execute()` does the work."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        run: WorkflowRun,
        workflow: Workflow,
        objective: str | None = None,
        budgets: Budgets,
        resolver: ProviderResolver,
        search: SearchProvider | None,
        settings: Settings,
        search_unavailable_reason: str | None = None,
    ) -> None:
        self.session = session
        self.run = run
        self.workflow = workflow
        #: The prompt for this run. Equal to the workflow objective on a first run; on a
        #: follow-up it includes the previous turn so the agents are not handed an
        #: orphaned sentence.
        self.objective = (objective or workflow.objective).strip() or workflow.objective
        self.budgets = budgets
        self.resolver = resolver
        self.search = search
        #: Kept so the run record can say *why* there is no search backend (a missing
        #: TAVILY_API_KEY is actionable; "no search provider" is not).
        self.search_unavailable_reason = search_unavailable_reason
        self.settings = settings

        #: The run's audit trail. Every emit commits before it publishes, so a client
        #: that reconnects can always replay the event it just saw (plan 11.2).
        self.events = EventRecorder(session, run.id)

        self.plan: Plan | None = None
        #: Findings still open at the end of the run. Non-empty means the result is
        #: deliverable but not clean, which is `completed_with_findings` (plan 5.6).
        self.findings: list[Finding] = []
        self.review_verdict: str | None = None
        self.revision_rounds = 0
        self.steps_run = 0
        #: Written into `workflow_steps.sequence`. Lazily initialised from the rows that
        #: already exist so a resumed run continues the same ordering.
        self._step_sequence = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.fallback_used = False
        self.warnings: list[str] = []
        self._clock_start = 0.0
        #: True once a human has decided at the gate. A run pauses at most once: the
        #: point of the gate is that somebody looked, and asking the same person twice
        #: per revision round turns a safety feature into a rubber stamp.
        self.approval_decided = False

    # --- public ---------------------------------------------------------------

    async def execute(self) -> None:
        self._clock_start = time.monotonic()
        self.run.started_at = datetime.now(UTC)
        await self.session.commit()
        await self.events.emit(
            EventType.RUN_STARTED,
            message="run started",
            metadata={
                "trigger": self.run.trigger,
                "run_number": self.run.run_number,
                "budgets": self.budgets.as_dict(),
            },
        )

        try:
            graph = self._build_graph()
            await graph.ainvoke({"warnings": []})
        except AwaitingApproval:
            # Parked at the human gate. No terminal status and no terminal event: the run
            # is neither finished nor failed, and the stream stays open so a decision made
            # in another tab appears here without a reload.
            return
        except RunCancelled as exc:
            await self._finish(RunStatus.CANCELLED, exc.error_code, exc.message)
        except AgentError as exc:
            await self._finish(RunStatus.FAILED, exc.error_code, exc.message)
        except ProviderError as exc:
            await self._finish(
                RunStatus.FAILED, _PROVIDER_ERROR_CODES[exc.error_class], str(exc)
            )
        except EngineError as exc:
            await self._finish(RunStatus.FAILED, exc.error_code, exc.message)
        except asyncio.CancelledError:
            # The process is going down mid-run. Record it honestly; startup recovery
            # will catch anything that never made it to a terminal state.
            await self._finish(RunStatus.CANCELLED, ErrorCode.CANCELLED, "run interrupted")
            raise
        except Exception as exc:  # noqa: BLE001 - a run must always reach a terminal state
            logger.exception("run %s failed unexpectedly", self.run.id)
            await self._finish(
                RunStatus.FAILED, ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}"
            )
        else:
            await self._finish(self._final_status(), None, None)

    # --- human gate (plan 5.8) ------------------------------------------------

    def _checkpoint(self, state: GraphState) -> dict[str, Any]:
        """Freeze the graph state so a decision can resume it in another process.

        LangGraph can also do this with a checkpointer, and `MemorySaver` would have been
        less code. It keeps the graph in RAM, though, and this gate exists so a person can
        look at a draft *tomorrow* — a checkpoint that dies when the server restarts turns
        "waiting for a review" into "waiting for a review before the next deploy". So the
        state is written to the run row and rebuilt on resume instead.
        """

        def dumped(value: Any) -> Any:
            if isinstance(value, BaseModel):
                return value.model_dump(mode="json")
            if isinstance(value, list):
                return [dumped(item) for item in value]
            return value

        return {
            "state": {key: dumped(value) for key, value in state.items() if value is not None},
            "warnings": list(self.warnings),
            "findings": [finding.model_dump(mode="json") for finding in self.findings],
            "review_verdict": self.review_verdict,
            "revision_rounds": self.revision_rounds,
            "steps_run": self.steps_run,
            # Wallclock already spent, so the pause itself is not charged to the run's
            # budget. A reviewer reading a draft over lunch must not consume the time the
            # graph was allowed for its own work.
            "elapsed_seconds": round(time.monotonic() - self._clock_start, 3),
            "paused_at": datetime.now(UTC).isoformat(),
        }

    def _restore(self, checkpoint: dict[str, Any]) -> GraphState:
        raw = checkpoint.get("state") or {}
        state: GraphState = {}
        if raw.get("plan") is not None:
            state["plan"] = Plan.model_validate(raw["plan"])
        if raw.get("research") is not None:
            state["research"] = ResearchOutput.model_validate(raw["research"])
        if raw.get("analysis") is not None:
            state["analysis"] = AnalysisOutput.model_validate(raw["analysis"])
        if raw.get("review") is not None:
            state["review"] = ReviewOutput.model_validate(raw["review"])
        if raw.get("sources") is not None:
            state["sources"] = [SearchResult.model_validate(item) for item in raw["sources"]]
        if raw.get("findings") is not None:
            state["findings"] = [Finding.model_validate(item) for item in raw["findings"]]
        for key in ("draft", "round", "reviewed_round", "revision_notes", "revision_diff"):
            if raw.get(key) is not None:
                state[key] = raw[key]  # type: ignore[literal-required]
        return state

    async def _pause_for_approval(self, state: GraphState, **updates: Any) -> None:
        """Park the run, then leave the graph without finishing it."""
        merged: GraphState = {**state}
        merged.update(updates)  # type: ignore[typeddict-item]

        # Pin the draft the person is being asked to sign off on. The hash is the
        # artifact: it names the exact bytes a decision applies to, while the preview is
        # only there to show those bytes on the page without a second request.
        draft_markdown: str = merged.get("draft", "")
        draft_hash = hashlib.sha256(draft_markdown.encode("utf-8")).hexdigest()

        self.run.checkpoint_json = self._checkpoint(merged)
        self.run.checkpoint_json["draft_hash"] = draft_hash
        preview: dict[str, Any] = {
            "characters": len(draft_markdown),
            "words": len(draft_markdown.split()),
            "excerpt": draft_markdown[:400],
            "round": merged.get("round", 0),
        }
        if merged.get("revision_diff"):
            preview["diff"] = merged["revision_diff"]
        self.run.checkpoint_json["draft_preview"] = preview

        # The status and the event that explains it are committed together. Written as two
        # transactions, a client polling the run could see `awaiting_approval` and find no
        # `approval.requested` in the log — a gate with no stated reason, which is precisely
        # the defect the gate exists to avoid. That window failed a test in CI and passed
        # locally, which is what a race looks like from the outside.
        event = await self.events.stage(
            EventType.APPROVAL_REQUESTED,
            message="the run is waiting for a human decision",
            metadata={
                "round": merged.get("round", 0),
                "verdict": self.review_verdict,
                "findings": len(self.findings),
                "high": len(
                    [finding for finding in self.findings if finding.severity == "high"]
                ),
            },
        )
        # A parked run has already spent most of its budget, and the person deciding
        # whether to spend more is looking at this number. Leaving it at 0/0 until the
        # decision lands told them the work was free.
        await self._persist_totals()
        self.run.status = RunStatus.AWAITING_APPROVAL.value
        self.workflow.status = RunStatus.AWAITING_APPROVAL.value
        await self.session.commit()
        self.events.publish(event)
        raise AwaitingApproval()

    def _build_resume_graph(self):
        """The nodes a decision can still reach, entered at the writer.

        Resuming at START would re-run the orchestrator and the search call, which would
        spend real money and produce a different source set than the draft the person
        approved. The gate is a resume, not a rerun.
        """
        builder = StateGraph(GraphState)
        builder.add_node("writer", self._writer_node)
        builder.add_node("fact_check", self._fact_check_node)
        builder.add_node("review", self._review_node)
        builder.add_edge(START, "writer")
        builder.add_conditional_edges(
            "writer",
            self._next_after_writer,
            {"fact_check": "fact_check", "review": "review", END: END},
        )
        builder.add_conditional_edges(
            "fact_check", self._next_after_fact_check, {"review": "review", END: END}
        )
        builder.add_conditional_edges(
            "review", self._next_after_review, {"writer": "writer", END: END}
        )
        return builder.compile()

    async def resume(self, decision: str, note: str) -> None:
        """Apply a human decision to a parked run, then finish it.

        The checkpoint is consumed exactly once, before any work starts: a crash halfway
        through a resume must leave a run that failed rather than a run that can be resumed
        twice with two different answers.
        """
        checkpoint = self.run.checkpoint_json
        if not checkpoint:
            raise EngineError(
                ErrorCode.APPROVAL_NOT_PENDING,
                "this run is no longer waiting for a decision",
            )

        state = self._restore(checkpoint)
        self.plan = state.get("plan")
        self.findings = list(state.get("findings") or [])
        self.review_verdict = checkpoint.get("review_verdict")
        self.warnings = list(checkpoint.get("warnings") or [])
        self.steps_run = int(checkpoint.get("steps_run") or 0)
        self.revision_rounds = int(checkpoint.get("revision_rounds") or 0)
        self._clock_start = time.monotonic() - float(checkpoint.get("elapsed_seconds") or 0.0)
        self.approval_decided = True
        self.run.checkpoint_json = None
        await self.session.commit()

        if decision == "reject":
            await self._finish(
                RunStatus.FAILED,
                ErrorCode.HUMAN_REJECTED,
                "a person rejected the draft" + (f": {note}" if note else ""),
            )
            return

        if decision == "approve":
            # The draft that was approved is the one already stored on the run. Nothing
            # regenerates it: approving a draft and shipping a different one is the failure
            # mode this whole feature exists to prevent.
            await self._finish(self._final_status(), None, None)
            return

        # revise: the writer gets the human's note in the same shape it gets the
        # reviewer's, so it does not need to know who asked.
        plan = self.plan
        assert plan is not None
        state["revision_notes"] = [note] if note else ["a person asked for another draft"]
        state["round"] = int(state.get("round") or 0) + 1
        state.pop("review", None)
        limit = min(plan.max_revision_rounds, self.budgets.max_revision_rounds)
        if state["round"] > limit:
            # The gate cannot buy a revision the plan did not budget for. Saying so and
            # delivering is better than silently ignoring the instruction.
            self.warnings = [
                *self.warnings,
                "the plan allowed "
                f"{limit} revision round{'s' if limit != 1 else ''}; "
                "the request for another draft could not be honoured",
            ]
            await self._finish(self._final_status(), None, None)
            return

        try:
            await self._build_resume_graph().ainvoke(state)
        except RunCancelled as exc:
            await self._finish(RunStatus.CANCELLED, exc.error_code, exc.message)
        except AgentError as exc:
            await self._finish(RunStatus.FAILED, exc.error_code, exc.message)
        except ProviderError as exc:
            await self._finish(
                RunStatus.FAILED, _PROVIDER_ERROR_CODES[exc.error_class], str(exc)
            )
        except EngineError as exc:
            await self._finish(RunStatus.FAILED, exc.error_code, exc.message)
        except Exception as exc:  # noqa: BLE001 - a resumed run must reach a terminal state
            logger.exception("resumed run %s failed unexpectedly", self.run.id)
            await self._finish(
                RunStatus.FAILED, ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}"
            )
        else:
            await self._finish(self._final_status(), None, None)

    # --- graph ----------------------------------------------------------------

    def _build_graph(self):
        builder = StateGraph(GraphState)
        builder.add_node("orchestrator", self._orchestrator_node)
        builder.add_node("research", self._research_node)
        builder.add_node("analysis", self._analysis_node)
        builder.add_node("writer", self._writer_node)
        builder.add_node("fact_check", self._fact_check_node)
        builder.add_node("review", self._review_node)

        builder.add_edge(START, "orchestrator")
        # Planning precedes research, so the plan is settled before any node routes on
        # it: a plan cannot be edited halfway through the graph.
        builder.add_edge("orchestrator", "research")
        # Analysis sits between research and writing: it interprets findings that have
        # already been validated, so it has nothing to do before research exists.
        builder.add_conditional_edges(
            "research", self._next_after_research, {"analysis": "analysis", "writer": "writer"}
        )
        builder.add_edge("analysis", "writer")
        builder.add_conditional_edges(
            "writer",
            self._next_after_writer,
            {"fact_check": "fact_check", "review": "review", END: END},
        )
        builder.add_conditional_edges(
            "fact_check",
            self._next_after_fact_check,
            {"review": "review", END: END},
        )
        # The only back edge in the graph, and it is bounded by the round counter
        # rather than by anything the model says.
        builder.add_conditional_edges(
            "review", self._next_after_review, {"writer": "writer", END: END}
        )
        return builder.compile()

    def _next_after_research(self, state: GraphState) -> str:
        plan = state.get("plan") or self.plan
        if plan is not None and plan.include_analysis:
            return "analysis"
        return "writer"

    def _next_after_writer(self, state: GraphState) -> str:
        plan = state.get("plan") or self.plan
        assert plan is not None
        if plan.include_fact_check:
            return "fact_check"
        if plan.include_review:
            return "review"
        return END

    def _next_after_fact_check(self, state: GraphState) -> str:
        plan = state.get("plan") or self.plan
        assert plan is not None
        return "review" if plan.include_review else END

    def _next_after_review(self, state: GraphState) -> str:
        review = state.get("review")
        plan = state.get("plan") or self.plan
        assert plan is not None
        if review is None or review.verdict != "revise":
            return END
        # The ceiling lives here, not in the prompt: a reviewer that wants a fourth pass
        # cannot have one, and the run ends as `completed_with_findings` instead of
        # looping until the budget gate kills it.
        current_round = state.get("reviewed_round", 0)
        if current_round >= min(plan.max_revision_rounds, self.budgets.max_revision_rounds):
            return END
        return "writer"

    # --- nodes ----------------------------------------------------------------

    async def _orchestrator_node(self, state: GraphState) -> GraphState:
        await self._gate("orchestrator")
        await self._enter(RunStatus.PLANNING)

        step = await self._begin_step(
            "orchestrator",
            "orchestrator",
            {
                "objective": self.objective,
                "instructions": self.workflow.instructions,
                "max_revision_rounds": self.budgets.max_revision_rounds,
            },
        )
        try:
            result = await self._with_retries(
                step,
                lambda: orchestrator.plan_workflow(
                    self.resolver,
                    objective=self.objective,
                    instructions=self.workflow.instructions,
                    revision_round_limit=self.budgets.max_revision_rounds,
                    max_tokens=self.budgets.max_tokens_per_call,
                ),
            )
        except Exception as exc:
            await self._fail_step(step, exc)
            raise

        plan = result.output
        assert isinstance(plan, Plan)
        plan, masking_warnings = mask_plan(plan)
        self.plan = plan
        self.run.plan_json = plan.model_dump()
        self.warnings = [*self.warnings, *masking_warnings]
        await self.events.emit(
            EventType.PLAN_CREATED,
            message="the orchestrator planned the task",
            metadata={
                "steps": planned_nodes(plan),
                "revision_rounds": plan.max_revision_rounds,
                "implemented": sorted(IMPLEMENTED_NODES),
            },
            step_id=step.id,
        )

        await self._complete_step(
            step,
            result,
            {
                "plan": plan.model_dump(),
                "warnings": [*result.warnings, *masking_warnings],
                "implemented_nodes": sorted(IMPLEMENTED_NODES),
            },
        )
        await self.session.commit()
        return {"plan": plan}

    async def _research_node(self, state: GraphState) -> GraphState:
        await self._gate("research")
        await self._enter(RunStatus.RESEARCHING)

        plan = state.get("plan") or self.plan
        assert plan is not None

        step = await self._begin_step(
            "research",
            "researcher",
            {"objective": self.objective, "plan": plan.model_dump()},
        )
        try:
            if self.search is None:
                # Raised inside the step block on purpose: a missing search backend is a
                # failed research step, and the run record should point at the step that
                # failed rather than showing a run that died with no explanation.
                raise EngineError(
                    ErrorCode.SEARCH_UNAVAILABLE,
                    "this run cannot retrieve sources: "
                    + (self.search_unavailable_reason or "no search provider is configured"),
                )
            result = await self._with_retries(
                step,
                lambda: researcher.research(
                    self.resolver,
                    self.search,
                    objective=self.objective,
                    plan=plan,
                    max_sources=self.budgets.max_sources_per_run,
                    max_tokens=self.budgets.max_tokens_per_call,
                ),
            )
        except Exception as exc:
            await self._fail_step(step, exc)
            raise

        for call in result.tool_calls:
            # Per query, including the ones that came back empty: a search that returned
            # nothing is exactly what a reader of the monitor needs to see.
            await self.events.emit(
                EventType.TOOL_CALLED,
                message=f"searched: {call.query}",
                metadata={"query": call.query, "results": call.result_count},
                step_id=step.id,
            )

        await self._persist_sources(step, result.sources)

        output = result.output
        assert isinstance(output, ResearchOutput)
        self.warnings = [*self.warnings, *result.warnings]
        await self._complete_step(
            step,
            result,
            {
                "research": output.model_dump(),
                "queries": result.queries,
                "source_ids": [source.source_id for source in result.sources],
                "warnings": result.warnings,
            },
        )
        await self.session.commit()
        return {"research": output, "sources": result.sources}

    async def _analysis_node(self, state: GraphState) -> GraphState:
        await self._gate("analysis")
        await self._enter(RunStatus.ANALYZING)

        plan = state.get("plan") or self.plan
        research_output = state.get("research")
        sources = state.get("sources") or []
        assert plan is not None and research_output is not None

        step = await self._begin_step(
            "analysis",
            "analyst",
            {
                "objective": self.objective,
                "plan": plan.model_dump(),
                "source_ids": [source.source_id for source in sources],
            },
        )
        try:
            result = await self._with_retries(
                step,
                lambda: analyst.analyze(
                    self.resolver,
                    objective=self.objective,
                    instructions=self.workflow.instructions,
                    plan=plan,
                    research_output=research_output,
                    sources=sources,
                    max_tokens=self.budgets.max_tokens_per_call,
                ),
            )
        except Exception as exc:
            await self._fail_step(step, exc)
            raise

        output = result.output
        assert isinstance(output, AnalysisOutput)
        self.warnings = [*self.warnings, *result.warnings]
        await self._complete_step(
            step,
            result,
            {
                "analysis": output.model_dump(),
                "themes": len(output.themes),
                "contradictions": len(output.contradictions),
                "gaps": len(output.gaps),
                "warnings": result.warnings,
            },
        )
        await self.session.commit()
        return {"analysis": output}

    async def _writer_node(self, state: GraphState) -> GraphState:
        await self._gate("writer")
        await self._enter(RunStatus.WRITING)

        plan = state.get("plan") or self.plan
        research_output = state.get("research")
        analysis_output = state.get("analysis")
        sources = state.get("sources") or []
        round_number = state.get("round", 0)
        revision_notes = state.get("revision_notes") or []
        previous_draft = state.get("draft") or ""
        assert plan is not None and research_output is not None

        step_key = f"writer.r{round_number}"
        step = await self._begin_step(
            step_key,
            "writer",
            {
                "objective": self.objective,
                "plan": plan.model_dump(),
                "source_ids": [source.source_id for source in sources],
                "round": round_number,
                "revision_notes": revision_notes,
            },
        )
        try:
            result = await self._with_retries(
                step,
                lambda: writer.write_draft(
                    self.resolver,
                    objective=self.objective,
                    instructions=self.workflow.instructions,
                    plan=plan,
                    research_output=research_output,
                    sources=sources,
                    max_tokens=self.budgets.max_tokens_per_call,
                    revision_notes=revision_notes,
                    analysis_output=analysis_output,
                ),
            )
        except Exception as exc:
            await self._fail_step(step, exc)
            raise

        output = result.output
        assert isinstance(output, WriterOutput)
        markdown = output.markdown
        self.run.final_output = markdown
        self.warnings = [*self.warnings, *result.warnings]

        citation_report = result.citation_report
        await self._complete_step(
            step,
            result,
            {
                "title": output.title,
                "markdown": markdown,
                "round": round_number,
                "warnings": result.warnings,
                "citations": (
                    citation_report.model_dump() if citation_report is not None else None
                ),
            },
        )
        await self.session.commit()
        result_state: GraphState = {"draft": markdown}
        if round_number > 0:
            diff = build_draft_diff(
                previous_draft,
                markdown,
                from_round=round_number - 1,
                to_round=round_number,
            )
            if diff is not None:
                result_state["revision_diff"] = diff
        return result_state

    async def _fact_check_node(self, state: GraphState) -> GraphState:
        await self._gate("fact_check")
        await self._enter(RunStatus.FACT_CHECKING)

        plan = state.get("plan") or self.plan
        sources = state.get("sources") or []
        markdown = state.get("draft") or self.run.final_output or ""
        round_number = state.get("round", 0)
        assert plan is not None

        step = await self._begin_step(
            f"fact_check.r{round_number}",
            "fact_checker",
            {
                "objective": self.objective,
                "round": round_number,
                "source_ids": [source.source_id for source in sources],
            },
        )
        try:
            result = await self._with_retries(
                step,
                lambda: fact_checker.check_draft(
                    self.resolver,
                    objective=self.objective,
                    markdown=markdown,
                    sources=sources,
                    max_tokens=self.budgets.max_tokens_per_call,
                ),
            )
        except Exception as exc:
            await self._fail_step(step, exc)
            raise

        output = result.output
        assert isinstance(output, FactCheckOutput)
        findings = result.findings
        self.findings = findings
        self.run.findings_json = [finding.model_dump() for finding in findings]
        self.warnings = [*self.warnings, *result.warnings]

        mechanical = [finding for finding in findings if finding.kind == "citation"]
        await self._complete_step(
            step,
            result,
            {
                "fact_check": output.model_dump(),
                "claims": [claim.model_dump() for claim in output.claims],
                "findings": [finding.model_dump() for finding in findings],
                "findings_high": len([f for f in findings if f.severity == "high"]),
                # Labelled in the record the same way it is labelled in the UI: the
                # citation count is mechanical, the claim verdicts are a model's opinion.
                "mechanical_findings": len(mechanical),
                "summary": fact_checker.claims_summary(output),
                "warnings": result.warnings,
                "round": round_number,
            },
        )
        await self.session.commit()

        if findings:
            await self.events.emit(
                EventType.FINDINGS_RECORDED,
                message=(
                    f"the fact check raised {len(findings)} "
                    f"finding{'s' if len(findings) != 1 else ''}"
                ),
                metadata={
                    "round": round_number,
                    "count": len(findings),
                    "high": len([f for f in findings if f.severity == "high"]),
                    "medium": len([f for f in findings if f.severity == "medium"]),
                    "low": len([f for f in findings if f.severity == "low"]),
                    "mechanical": len(mechanical),
                    "kinds": sorted({finding.kind for finding in findings}),
                },
                step_id=step.id,
            )

        # With review switched off there is no later node to pause at, so the gate moves
        # forward to meet the run: a plan can ask for a fact check and a human, and get
        # both (plan 5.8).
        if not plan.include_review and plan.require_approval and not self.approval_decided:
            await self._pause_for_approval(state, findings=findings)

        return {"findings": findings}

    async def _review_node(self, state: GraphState) -> GraphState:
        await self._gate("review")
        await self._enter(RunStatus.REVIEWING)

        plan = state.get("plan") or self.plan
        markdown = state.get("draft") or self.run.final_output or ""
        findings = state.get("findings") or []
        round_number = state.get("round", 0)
        assert plan is not None

        step = await self._begin_step(
            f"review.r{round_number}",
            "reviewer",
            {
                "objective": self.objective,
                "round": round_number,
                "findings": [finding.model_dump() for finding in findings],
                "max_revision_rounds": self.budgets.max_revision_rounds,
            },
        )
        try:
            result = await self._with_retries(
                step,
                lambda: reviewer.review_draft(
                    self.resolver,
                    objective=self.objective,
                    instructions=self.workflow.instructions,
                    plan=plan,
                    markdown=markdown,
                    findings=findings,
                    round_number=round_number,
                    max_rounds=min(plan.max_revision_rounds, self.budgets.max_revision_rounds),
                    max_tokens=self.budgets.max_tokens_per_call,
                ),
            )
        except Exception as exc:
            await self._fail_step(step, exc)
            raise

        output = result.output
        assert isinstance(output, ReviewOutput)

        # One row per round, append-only: a rejected draft is not erased by the round
        # that replaced it, because the revision history is part of the result (plan 5.6).
        self.session.add(
            WorkflowReview(
                run_id=self.run.id,
                reviewer_agent="reviewer",
                status=output.verdict,
                feedback=list(output.revision_notes),
                round=round_number,
            )
        )
        self.review_verdict = output.verdict
        self.warnings = [*self.warnings, *result.warnings]

        await self._complete_step(
            step,
            result,
            {
                "verdict": output.verdict,
                "summary": output.summary,
                "revision_notes": output.revision_notes,
                "warnings": result.warnings,
                "round": round_number,
            },
        )
        await self.session.commit()

        await self.events.emit(
            EventType.REVIEW_COMPLETED,
            message=f"the reviewer returned {output.verdict}",
            metadata={
                "round": round_number,
                "verdict": output.verdict,
                "notes": len(output.revision_notes),
            },
            step_id=step.id,
        )

        if output.verdict == "reject":
            # Plan 5.6: reject fails the run rather than delivering something the
            # reviewer judged unusable. The reason is carried, not swallowed.
            raise EngineError(
                ErrorCode.REVIEWER_REJECTED,
                "the reviewer rejected the draft: " + (output.summary or "no reason given"),
            )

        # The gate sits here, after verification, on purpose: a person deciding whether a
        # draft is fit to deliver needs the findings and the verdict in front of them, and
        # asking before the run starts would only ask whether to spend the money.
        if plan.require_approval and not self.approval_decided:
            await self._pause_for_approval(state, review=output)

        if output.verdict == "revise":
            self.revision_rounds = round_number + 1
            await self.events.emit(
                EventType.REVISION_REQUESTED,
                message=f"revision round {round_number + 1} requested",
                metadata={
                    "round": round_number + 1,
                    "of": min(plan.max_revision_rounds, self.budgets.max_revision_rounds),
                    "notes": output.revision_notes,
                },
                step_id=step.id,
            )
            return {
                "review": output,
                "reviewed_round": round_number,
                "round": round_number + 1,
                "revision_notes": output.revision_notes,
            }

        return {"review": output, "reviewed_round": round_number}

    # --- budget, cancellation, state -----------------------------------------

    async def _gate(self, step_key: str) -> None:
        """Everything that can stop a run before a node starts doing work."""
        await self._check_cancelled()

        self.steps_run += 1
        if self.steps_run > self.budgets.max_steps:
            await self._refuse(
                ErrorCode.STEP_BUDGET_EXCEEDED,
                f"run exceeded its budget of {self.budgets.max_steps} steps "
                f"before starting {step_key!r}",
                step_key=step_key,
            )

        tokens_used = self.tokens_in + self.tokens_out
        if tokens_used >= self.budgets.max_tokens_per_workflow:
            await self._refuse(
                ErrorCode.BUDGET_EXCEEDED,
                f"run reached its ceiling of {self.budgets.max_tokens_per_workflow} "
                f"tokens ({tokens_used} used)",
                step_key=step_key,
            )

        elapsed = time.monotonic() - self._clock_start
        if elapsed > self.budgets.max_wallclock_seconds:
            await self._refuse(
                ErrorCode.TIMEOUT,
                f"run exceeded its wallclock budget of "
                f"{self.budgets.max_wallclock_seconds}s before starting {step_key!r}",
                step_key=step_key,
            )

    async def _refuse(
        self, code: ErrorCode, message: str, *, step_key: str
    ) -> None:
        """Record why the run stopped, then raise.

        The event matters as much as the exception: a run that dies on a budget gate with
        no line in its log is indistinguishable from one that crashed.
        """
        await self.events.emit(
            EventType.BUDGET_EXCEEDED,
            message=message,
            metadata={
                "step_key": step_key,
                "error_code": code.value,
                "steps_run": self.steps_run,
                "tokens_out": self.tokens_out,
            },
        )
        raise EngineError(code, message)

    async def _check_cancelled(self) -> None:
        await self.session.refresh(self.run)
        if self.run.cancel_requested_at is not None:
            raise RunCancelled()

    async def _enter(self, target: RunStatus) -> None:
        current = RunStatus(self.run.status)
        assert_transition(current, target)
        self.run.status = target.value
        self.workflow.status = target.value
        await self.session.commit()

    # --- step persistence -----------------------------------------------------

    async def _begin_step(
        self, step_key: str, agent_name: str, input_json: dict[str, Any]
    ) -> WorkflowStep:
        if self._step_sequence == 0:
            self._step_sequence = await self._last_sequence()
        self._step_sequence += 1
        step = WorkflowStep(
            run_id=self.run.id,
            sequence=self._step_sequence,
            step_key=step_key,
            agent_name=agent_name,
            agent_version=_AGENT_VERSIONS[agent_name],
            status="running",
            attempt=1,
            input_json=redact(input_json),
            started_at=datetime.now(UTC),
        )
        self.session.add(step)
        await self.session.commit()
        await self.session.refresh(step)
        await self.events.emit(
            EventType.STEP_STARTED,
            message=f"{agent_name} started",
            metadata={"step_key": step_key, "agent": agent_name, "attempt": 1},
            step_id=step.id,
        )
        return step

    async def _last_sequence(self) -> int:
        highest = await self.session.execute(
            select(func.max(WorkflowStep.sequence)).where(WorkflowStep.run_id == self.run.id)
        )
        return int(highest.scalar() or 0)

    async def _complete_step(
        self, step: WorkflowStep, result: AgentResult, output_json: dict[str, Any]
    ) -> None:
        step.status = "completed"
        step.completed_at = datetime.now(UTC)
        step.output_json = redact(output_json)
        step.provider_config_id = result.provider_config_id
        step.provider_type = result.provider_type
        step.model_name = result.model_name
        step.tokens_in = result.tokens_in
        step.tokens_out = result.tokens_out
        step.latency_ms = result.latency_ms
        step.fallback_triggered = result.fallback_triggered
        step.fallback_reason = result.fallback_reason
        step.error_code = None
        step.error_message = None

        self.tokens_in += result.tokens_in
        self.tokens_out += result.tokens_out
        self.fallback_used = self.fallback_used or result.fallback_triggered

        await self.session.commit()

        await self.events.emit(
            EventType.STEP_COMPLETED,
            message=f"{step.agent_name} finished",
            metadata={
                "step_key": step.step_key,
                "provider": step.provider_type,
                "model": step.model_name,
                "tokens_in": step.tokens_in,
                "tokens_out": step.tokens_out,
                "latency_ms": step.latency_ms,
                **{
                    key: value
                    for key, value in (
                        ("source_count", len(output_json.get("source_ids") or ())),
                        ("queries", output_json.get("queries")),
                        ("citations", output_json.get("citations")),
                    )
                    if value
                },
            },
            step_id=step.id,
        )
        if result.fallback_triggered:
            # Fallback is never silent: the reason goes on the record and into the
            # stream, where the monitor shows it next to the step it affected.
            await self.events.emit(
                EventType.PROVIDER_SWITCHED,
                message="the fallback provider answered this step",
                metadata={
                    "step_key": step.step_key,
                    "reason": result.fallback_reason,
                    "provider": result.provider_type,
                    "model": result.model_name,
                },
                step_id=step.id,
            )

        tokens_used = self.tokens_in + self.tokens_out
        if tokens_used > self.budgets.max_tokens_per_workflow:
            # Raised after the step is persisted, so the ceiling is visible in the run
            # record rather than only in a log line.
            await self.events.emit(
                EventType.BUDGET_EXCEEDED,
                message=(
                    f"run passed its ceiling of {self.budgets.max_tokens_per_workflow} "
                    f"tokens ({tokens_used} used) during {step.step_key!r}"
                ),
                metadata={"tokens_in": self.tokens_in, "tokens_out": self.tokens_out},
                step_id=step.id,
            )
            raise EngineError(
                ErrorCode.BUDGET_EXCEEDED,
                f"run passed its ceiling of {self.budgets.max_tokens_per_workflow} "
                f"tokens ({tokens_used} used) during {step.step_key!r}",
            )

    async def _fail_step(self, step: WorkflowStep, exc: Exception) -> None:
        step.status = "failed"
        step.completed_at = datetime.now(UTC)
        if isinstance(exc, AgentError):
            step.error_code = exc.error_code.value
            step.error_message = exc.message
            if exc.raw_output is not None:
                # The raw reply is the only way to debug a schema failure afterwards
                # (plan 12.3 step 5).
                step.output_json = redact({"raw": exc.raw_output, "detail": exc.detail})
        elif isinstance(exc, ProviderError):
            step.error_code = _PROVIDER_ERROR_CODES[exc.error_class].value
            step.error_message = str(exc)
            if exc.fallback_attempted:
                # The switch happened before the failure, so it is recorded before it —
                # a failed run that quietly reached for the backup and found it down too
                # must not read like a run that never tried.
                step.fallback_triggered = True
                step.fallback_reason = f"{exc.fallback_reason}: the fallback failed too"
        elif isinstance(exc, EngineError):
            step.error_code = exc.error_code.value
            step.error_message = exc.message
        else:
            step.error_code = ErrorCode.INTERNAL.value
            step.error_message = f"{type(exc).__name__}: {exc}"
        await self.session.commit()
        if step.fallback_triggered:
            await self.events.emit(
                EventType.PROVIDER_SWITCHED,
                message="the fallback provider was tried and failed too",
                metadata={"step_key": step.step_key, "reason": step.fallback_reason},
                step_id=step.id,
            )
        await self.events.emit(
            EventType.STEP_FAILED,
            message=step.error_message,
            metadata={
                "step_key": step.step_key,
                "error_code": step.error_code,
                "attempt": step.attempt,
            },
            step_id=step.id,
        )

    async def _with_retries(self, step: WorkflowStep, call):
        """Retry transient failures on the same step row, never a new one.

        `max_step_retries` is the total attempt budget because the resolver is built
        with zero internal retries for runs. Two retry layers multiplied together is how
        a "3 attempts" guarantee becomes 9 calls and an unexpected bill.
        """
        attempts = self.budgets.max_step_retries + 1
        for attempt in range(1, attempts + 1):
            step.attempt = attempt
            try:
                return await call()
            except ProviderError as exc:
                if not exc.retryable or attempt == attempts:
                    raise
                step.attempt = attempt + 1
                await self.session.commit()
                await self.events.emit(
                    EventType.STEP_RETRYING,
                    message=f"retrying {step.step_key} after {exc.error_class.value}",
                    metadata={
                        "step_key": step.step_key,
                        "attempt": attempt + 1,
                        "of": attempts,
                        "error_class": exc.error_class.value,
                    },
                    step_id=step.id,
                )
                logger.info(
                    "retrying step %s after %s (attempt %s/%s)",
                    step.step_key,
                    exc.error_class.value,
                    attempt + 1,
                    attempts,
                )
                await asyncio.sleep(0.25 * (2 ** (attempt - 1)))
        raise EngineError(ErrorCode.INTERNAL, "retry loop produced no result")

    async def _persist_sources(self, step: WorkflowStep, sources: list[SearchResult]) -> None:
        for source in sources:
            if source.source_id is None:  # pragma: no cover - assigned in researcher
                continue
            self.session.add(
                WorkflowSource(
                    run_id=self.run.id,
                    workflow_step_id=step.id,
                    source_id=source.source_id,
                    title=source.title,
                    url=source.url,
                    content_hash=hashlib.sha256(source.content.encode("utf-8")).hexdigest(),
                    source_metadata_json={
                        "host": urlparse(source.url).netloc,
                        "characters": len(source.content),
                        "truncated": source.content_truncated,
                        # A preview, not the whole page: enough for a human to see what
                        # was read, without retaining third-party text indefinitely.
                        "preview": source.content[:280],
                        "retrieved_at": source.retrieved_at.isoformat(),
                    },
                    retrieved_at=source.retrieved_at,
                )
            )
        await self.session.commit()

    # --- completion -----------------------------------------------------------

    def _final_status(self) -> RunStatus:
        """Complete, or complete with findings.

        The distinction is the whole point of Phase 5: a run that delivered something
        usable but did not survive verification must not look like a clean success, and
        it must not look like a failure either. `completed_with_findings` is the honest
        third answer (plan 5.6).
        """
        blocking = [finding for finding in self.findings if finding.severity in ("high", "medium")]
        if blocking or self.review_verdict == "revise":
            return RunStatus.COMPLETED_WITH_FINDINGS
        return RunStatus.COMPLETED

    async def _persist_totals(self) -> None:
        """Write token totals from the step rows onto the run.

        Recomputed rather than trusted from the in-memory counters, so a crash mid-step
        cannot leave a run claiming tokens it never spent.
        """
        totals = await self.session.execute(
            select(
                func.coalesce(func.sum(WorkflowStep.tokens_in), 0),
                func.coalesce(func.sum(WorkflowStep.tokens_out), 0),
            ).where(WorkflowStep.run_id == self.run.id)
        )
        tokens_in, tokens_out = totals.one()
        self.run.tokens_in = int(tokens_in or 0)
        self.run.tokens_out = int(tokens_out or 0)

    async def _finish(
        self, status: RunStatus, error_code: ErrorCode | None, message: str | None
    ) -> None:
        await self._persist_totals()

        # Unique and in order: masking and resume warnings repeat across rounds otherwise.
        self.run.warnings_json = list(dict.fromkeys(self.warnings))
        self.run.fallback_used = bool(self.run.fallback_used or self.fallback_used)
        self.run.completed_at = datetime.now(UTC)

        current = RunStatus(self.run.status)
        if current in TERMINAL_STATUSES:
            logger.warning(
                "run %s was already %s; terminal state left untouched", self.run.id, current
            )
            await self.session.commit()
            return

        if not can_transition(current, status):
            # Every non-terminal state can reach `failed`, so this keeps the promise
            # that a run never stays "running" forever without persisting an edge the
            # state machine does not allow.
            logger.warning(
                "run %s could not move from %s to %s; recording failure",
                self.run.id,
                current,
                status,
            )
            status = RunStatus.FAILED
        assert_transition(current, status)

        # Same reason as the approval gate: a run that reads as finished but has no terminal
        # event in its log is a record with a hole in it, and the hole is only visible to a
        # client that asks in the wrong millisecond.
        terminal_event = {
            RunStatus.COMPLETED: EventType.RUN_COMPLETED,
            RunStatus.COMPLETED_WITH_FINDINGS: EventType.RUN_COMPLETED_WITH_FINDINGS,
            RunStatus.FAILED: EventType.RUN_FAILED,
            RunStatus.CANCELLED: EventType.RUN_CANCELLED,
        }.get(status)
        staged = None
        if terminal_event is not None:
            staged = await self.events.stage(
                terminal_event,
                message=message or f"run {status.value}",
                metadata={
                    "status": status.value,
                    "error_code": error_code.value if error_code is not None else None,
                    "tokens_in": self.run.tokens_in,
                    "tokens_out": self.run.tokens_out,
                    "fallback_used": self.run.fallback_used,
                    "duration_ms": int((time.monotonic() - self._clock_start) * 1000),
                    "warnings": self.warnings,
                    "findings": len(self.findings),
                    "review_verdict": self.review_verdict,
                    "revision_rounds": self.revision_rounds,
                },
            )

        self.run.status = status.value
        self.workflow.status = status.value
        if error_code is not None:
            self.run.error_code = error_code.value
            self.run.error_message = message

        await self.session.commit()
        if staged is not None:
            self.events.publish(staged)

        logger.info(
            "run %s finished as %s (%s in / %s out tokens)",
            self.run.id,
            status.value,
            self.run.tokens_in,
            self.run.tokens_out,
        )
