"""Structured agent inputs and outputs (plan 5, 12.2).

Every agent output is a Pydantic model. Nothing downstream parses prose: the engine
persists exactly what validated, and the UI renders fields rather than scraping text.

Two schemas here carry deliberate omissions:

- `ResearchOutput` does not contain sources. The researcher may only *reference* the
  source ids it was given; the source list itself is written by Auron from what the
  search tool actually returned. A model that could report its own sources could
  invent a URL, and an invented URL is indistinguishable from a real one until someone
  clicks it.
- `WriterOutput` does not declare which citations it used. Citations are extracted from
  the markdown in code, because a self-report of citations is not evidence of them.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_serializer
from pydantic.json_schema import SkipJsonSchema

OutputFormat = Literal["markdown"]

#: Node selectors a plan may authorise. Anything not in this tuple is masked by the
#: engine before the graph routes on it (plan 5.1: blast radius is one boolean branch).
PLANNABLE_NODES: tuple[str, ...] = ("analysis", "fact_check", "review")

#: The closed vocabulary of actions a plan may name. It includes the mandatory research
#: step so a policy reads as a complete answer to "what may this run do", not as a list of
#: optional extras whose absence is ambiguous.
ActionName = Literal["research", "analysis", "fact_check", "review"]

#: The policy every run starts with. Shrinking it is the server's decision — there is no
#: per-workflow source for that yet — and never the planner's, which is why the field is
#: hidden from the schema the model fills and overwritten after parsing.
DEFAULT_ALLOWED_ACTIONS: frozenset[ActionName] = frozenset(
    {"research", "analysis", "fact_check", "review"}
)


class Plan(BaseModel):
    """The Orchestrator's only real output (plan 5.1).

    It cannot add nodes, reorder them, or change budgets — the graph is compiled and the
    limits come from `workflow_runs.budgets_json`. It can only switch optional branches
    on or off, which is why a bad plan degrades the run instead of endangering it.
    """

    #: Cheap to be strict about and expensive to be strict about, in the wrong direction.
    #: This field is decoration — the researcher already falls back to the objective — and
    #: requiring it threw away otherwise valid plans whenever a model answered with the
    #: booleans only. Observed twice on a real provider before it was made optional.
    objective_restated: str = Field(
        default="", description="The objective in one sentence, as understood"
    )
    include_research: bool = Field(
        default=True,
        description=(
            "Whether web search is needed to answer this task. False for greetings, "
            "general conversation, coding help, brainstorming, or rewriting prior text."
        ),
    )
    include_analysis: bool = Field(
        default=False, description="Whether an analysis step between research and writing helps"
    )
    include_fact_check: bool = Field(
        default=False, description="Whether claims should be checked against sources"
    )
    include_review: bool = Field(
        default=False, description="Whether the draft should be reviewed before completion"
    )
    #: Which branches this run may execute. Server-owned and deliberately absent from the
    #: planner's JSON schema: a model that could widen its own permissions would not be
    #: constrained by a policy. The engine masks any branch outside this set and records
    #: why, so a plan can be accepted and still run less than it asked for.
    allowed_actions: SkipJsonSchema[frozenset[ActionName]] = Field(
        default_factory=lambda: DEFAULT_ALLOWED_ACTIONS,
        description="Optional branches this run is permitted to execute.",
    )
    require_approval: bool = Field(
        default=False,
        description=(
            "Whether a person must approve the draft before it is delivered. Set this when "
            "the output will be acted on rather than read: a paid bill, a public statement, "
            "a decision that is expensive to reverse."
        ),
    )
    output_format: OutputFormat = "markdown"
    max_revision_rounds: int = Field(default=2, ge=0, le=5)
    search_queries: list[str] = Field(
        default_factory=list,
        description=(
            "1 to 3 concise, keyword-rich web search queries when include_research is true."
        ),
    )
    notes: str = Field(default="", description="Why these choices were made")

    @field_serializer("allowed_actions")
    def _allowed_actions_as_list(self, value: frozenset[ActionName]) -> list[str]:
        """JSON has no sets, and the plan is stored in one. Sorted for a stable record."""
        return sorted(value)


#: Used when planning fails validation. Plan 5.1 calls for the *default full plan*: if
#: the planner is unavailable the run should do the complete process rather than the
#: cheapest one, because a thinner pipeline is a cost saving nobody asked for.
def default_plan(objective: str, *, revision_rounds: int) -> Plan:
    return Plan(
        objective_restated=objective.strip()[:400] or "Untitled task",
        include_research=True,
        include_analysis=True,
        include_fact_check=True,
        include_review=True,
        output_format="markdown",
        max_revision_rounds=revision_rounds,
        notes="Default plan: the orchestrator's plan could not be validated.",
    )


def chat_plan(objective: str) -> Plan:
    """Direct conversational plan: no web search, no analysis, no review loop."""
    return Plan(
        objective_restated=objective.strip()[:400] or "Conversation",
        include_research=False,
        include_analysis=False,
        include_fact_check=False,
        include_review=False,
        require_approval=False,
        output_format="markdown",
        max_revision_rounds=0,
        notes="Direct chat mode: answered from model knowledge without web search.",
    )


class ResearchFinding(BaseModel):
    claim: str = Field(description="One factual statement supported by the listed sources")
    source_ids: list[str] = Field(
        default_factory=list, description="Source labels such as ['S1', 'S3'] that support it"
    )
    confidence: Literal["high", "medium", "low"] = "medium"


class ResearchOutput(BaseModel):
    agent: Literal["researcher"] = "researcher"
    status: Literal["completed", "partial"] = "completed"
    summary: str = Field(description="Two or three sentences summarising what the sources say")
    findings: list[ResearchFinding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class WriterOutput(BaseModel):
    agent: Literal["writer"] = "writer"
    status: Literal["completed"] = "completed"
    title: str = Field(description="A short title for the deliverable")
    markdown: str = Field(
        description="The deliverable as markdown, citing sources inline as [S1]"
    )
    warnings: list[str] = Field(default_factory=list)


class AnalysisTheme(BaseModel):
    title: str = Field(description="A short name for the theme")
    detail: str = Field(description="What the sources say about it, in two or three sentences")
    source_ids: list[str] = Field(default_factory=list, description="Labels such as ['S1']")


class Contradiction(BaseModel):
    claim_a: str = Field(description="One side of the disagreement")
    claim_b: str = Field(description="The other side")
    source_ids: list[str] = Field(default_factory=list)
    resolution: str = Field(
        default="", description="Which is better supported, or why it cannot be settled"
    )


class Gap(BaseModel):
    description: str = Field(description="What the sources do not establish")
    why_it_matters: str = Field(default="", description="What a reader cannot conclude without it")


class AnalysisOutput(BaseModel):
    """The Analyst's structured interpretation of the research (plan 5.3).

    Deliberately has no `findings` field: restating the research is the researcher's job,
    and a second unstructured claim list would be a second place for unsupported claims
    to enter the pipeline.
    """

    agent: Literal["analyst"] = "analyst"
    status: Literal["completed"] = "completed"
    summary: str = Field(description="What the evidence means overall, in a few sentences")
    themes: list[AnalysisTheme] = Field(default_factory=list)
    contradictions: list[Contradiction] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


ClaimVerdict = Literal["supported", "partially_supported", "unsupported", "unverifiable"]

Severity = Literal["high", "medium", "low"]


class ClaimCheck(BaseModel):
    """Stage 2 of the fact check: does the cited source support the claim? (plan 5.5)

    Probabilistic, and labelled as such wherever it is shown. Stage 1 — whether the
    marker resolves at all — is computed in code and does not depend on this.
    """

    claim: str = Field(description="A verifiable statement taken from the draft")
    verdict: ClaimVerdict
    source_ids: list[str] = Field(default_factory=list, description="What supports or fails it")
    rationale: str = Field(default="", description="One sentence of justification")


class Finding(BaseModel):
    """A problem a check raised about the draft.

    Findings are constructed in code from what the checks actually observed, never
    accepted from a model. A model that could file its own findings could also file
    none, and the run would show a clean check.
    """

    kind: Literal["citation", "support", "coverage"]
    severity: Severity
    detail: str
    claim: str = ""
    source_ids: list[str] = Field(default_factory=list)


class FactCheckOutput(BaseModel):
    agent: Literal["fact_checker"] = "fact_checker"
    summary: str = Field(description="What the check found, in a few sentences")
    claims: list[ClaimCheck] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


ReviewVerdict = Literal["approve", "revise", "reject"]


class ReviewOutput(BaseModel):
    """The Reviewer's convergence decision (plan 5.6).

    Three verdicts, and only three: `approve` completes the run, `revise` sends the draft
    back to the Writer once more, `reject` fails the run with `reviewer_rejected`. A
    fourth option is how these loops stop converging.
    """

    agent: Literal["reviewer"] = "reviewer"
    verdict: ReviewVerdict = "approve"
    summary: str = Field(description="An overall judgement of the deliverable")
    revision_notes: list[str] = Field(
        default_factory=list, description="Actionable notes, one per item, for the Writer"
    )
    warnings: list[str] = Field(default_factory=list)


class CitationReport(BaseModel):
    """Mechanical citation check (plan 5.5 stage 1, 14.5).

    Computed in code, never asked of a model. This is the one quality number that can be
    trusted without judgement.
    """

    markers: list[str] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)
    unused_source_ids: list[str] = Field(default_factory=list)

    @property
    def coverage(self) -> float:
        if not self.markers:
            return 0.0
        known = len(self.markers) - len(self.unknown)
        return known / len(self.markers)
