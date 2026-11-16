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

from pydantic import BaseModel, Field

OutputFormat = Literal["markdown"]

#: Node selectors a plan may authorise. Anything not in this tuple is masked by the
#: engine before the graph routes on it (plan 5.1: blast radius is one boolean branch).
PLANNABLE_NODES: tuple[str, ...] = ("analysis", "fact_check", "review")


class Plan(BaseModel):
    """The Orchestrator's only real output (plan 5.1).

    It cannot add nodes, reorder them, or change budgets — the graph is compiled and the
    limits come from `workflow_runs.budgets_json`. It can only switch optional branches
    on or off, which is why a bad plan degrades the run instead of endangering it.
    """

    objective_restated: str = Field(description="The objective in one sentence, as understood")
    include_analysis: bool = Field(
        default=False, description="Whether an analysis step between research and writing helps"
    )
    include_fact_check: bool = Field(
        default=False, description="Whether claims should be checked against sources"
    )
    include_review: bool = Field(
        default=False, description="Whether the draft should be reviewed before completion"
    )
    output_format: OutputFormat = "markdown"
    max_revision_rounds: int = Field(default=2, ge=0, le=5)
    notes: str = Field(default="", description="Why these choices were made")


#: Used when planning fails validation. Plan 5.1 calls for the *default full plan*: if
#: the planner is unavailable the run should do the complete process rather than the
#: cheapest one, because a thinner pipeline is a cost saving nobody asked for.
def default_plan(objective: str, *, revision_rounds: int) -> Plan:
    return Plan(
        objective_restated=objective.strip()[:400] or "Untitled task",
        include_analysis=True,
        include_fact_check=True,
        include_review=True,
        output_format="markdown",
        max_revision_rounds=revision_rounds,
        notes="Default plan: the orchestrator's plan could not be validated.",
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
