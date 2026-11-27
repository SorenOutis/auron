"""Citation extraction and audit — plan 5.5 stage 1.

This is the deterministic half of fact checking: whether a marker resolves to a source
the run actually retrieved. It is unit-tested because it is the only quality signal in
the product that does not depend on a model's opinion.
"""

from __future__ import annotations

import json

from app.agents.common import audit_citations, extract_citations, normalise_citation_markers
from app.agents.writer import write_draft
from app.providers.fake import FakeProvider
from app.providers.resolver import ProviderResolver
from app.schemas.agent import ResearchOutput, default_plan
from app.search.base import SearchResult


def test_extracts_markers_in_first_appearance_order():
    markdown = "Nitrate rose [S2]. It fell later [S1], then rose again [S2]."
    assert extract_citations(markdown) == ["S2", "S1"]


def test_no_markers_means_no_citations():
    assert extract_citations("A draft with no sources at all.") == []


def test_markers_must_be_well_formed():
    # [S] and [s1] are not citation markers; treating them as such would let a typo
    # masquerade as a resolvable citation.
    assert extract_citations("Bad markers [S], [s1], [S1a] and a real one [S3].") == ["S3"]


def test_audit_reports_unknown_markers():
    report = audit_citations("Claim [S1] and invented [S9].", ["S1", "S2"])

    assert report.markers == ["S1", "S9"]
    assert report.unknown == ["S9"]
    assert report.coverage == 0.5


def test_audit_reports_sources_never_cited():
    report = audit_citations("Only [S1] is used.", ["S1", "S2", "S3"])

    assert report.unused_source_ids == ["S2", "S3"]


def test_coverage_is_zero_when_nothing_is_cited():
    # Zero, not one: an uncited draft has not been verified, and defaulting to a passing
    # score would make the metric lie in the most common failure case.
    assert audit_citations("No markers here.", ["S1"]).coverage == 0.0


def test_fully_resolved_citations_score_one():
    report = audit_citations("A [S1], B [S2].", ["S1", "S2", "S3"])
    assert report.unknown == []
    assert report.coverage == 1.0


# --- full-width markers ---------------------------------------------------


def test_full_width_brackets_are_normalised_to_the_ascii_marker():
    # A reader sees a citation either way; the audit and the UI only read `[S1]`.
    markdown = normalise_citation_markers("Nitrate rose 【S1】 and fell ［S2］.")

    assert markdown == "Nitrate rose [S1] and fell [S2]."
    assert audit_citations(markdown, ["S1", "S2"]).coverage == 1.0


def test_a_full_width_bracket_that_is_not_a_marker_is_left_alone():
    assert normalise_citation_markers("【note】 text") == "【note】 text"


async def test_the_writer_delivers_ascii_markers_even_when_the_model_replies_wide():
    reply = json.dumps(
        {"title": "T", "markdown": "Claim 【S1】.", "warnings": [], "status": "completed"}
    )
    provider = FakeProvider(responses=[reply])
    resolver = ProviderResolver(primary=provider, max_retries=0)

    result = await write_draft(
        resolver,
        objective="what drives nitrate",
        instructions=None,
        plan=default_plan("what drives nitrate", revision_rounds=0),
        research_output=ResearchOutput(summary="Nitrate tracks runoff."),
        sources=[SearchResult(title="t", url="https://e.test", content="c", source_id="S1")],
        max_tokens=100,
    )

    assert result.output.markdown == "Claim [S1]."
    assert "the draft contains no citations" not in result.warnings
    assert result.citation_report.markers == ["S1"]
