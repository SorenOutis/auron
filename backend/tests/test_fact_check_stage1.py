"""Stage 1 of the fact check: does every citation resolve? (plan 5.5)

This is the only quality signal in the pipeline that does not involve a model, so it is
tested directly and without any provider at all.
"""

from __future__ import annotations

import pytest

from app.agents import fact_checker
from app.schemas.agent import CitationReport

SOURCES = ["S1", "S2", "S3"]


def test_an_unknown_label_is_a_high_severity_finding():
    """The plan calls these hard failures, not warnings, and that is the difference
    between a draft that mentions a citation and one that has one."""
    findings = fact_checker.mechanical_findings("Nitrate was 4.1 mg/L [S7].", SOURCES)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.kind == "citation"
    assert finding.severity == "high"
    assert "S7" in finding.detail
    assert finding.source_ids == ["S7"]


def test_a_draft_with_no_citations_is_reported_when_sources_existed():
    findings = fact_checker.mechanical_findings("Nitrate was 4.1 mg/L.", SOURCES)

    assert [finding.kind for finding in findings] == ["coverage"]
    assert findings[0].severity == "medium"


def test_a_clean_draft_produces_no_findings():
    assert fact_checker.mechanical_findings("Nitrate was 4.1 mg/L [S1].", SOURCES) == []


def test_a_run_without_sources_is_not_accused_of_missing_citations():
    """No sources means nothing to cite: that is a research problem, already reported by
    the research step, and a coverage finding here would double-count it."""
    assert fact_checker.mechanical_findings("Nitrate was 4.1 mg/L.", []) == []


def test_every_unknown_label_is_reported_not_just_the_first():
    findings = fact_checker.mechanical_findings("A [S1] B [S9] C [S12].", SOURCES)

    assert [finding.source_ids for finding in findings] == [["S9"], ["S12"]]


def test_the_marker_audit_and_the_findings_agree():
    """Two code paths derive "is this label known": the citation report the writer step
    stores and the findings the fact check raises. If they ever disagree, one of the two
    surfaces lies to the reader, so they are pinned to each other here."""
    markdown = "A [S1] B [S9]."

    report = CitationReport.model_validate(
        fact_checker.audit_citations(markdown, SOURCES).model_dump()
    )
    findings = fact_checker.mechanical_findings(markdown, SOURCES)

    assert report.unknown == ["S9"]
    assert {label for finding in findings for label in finding.source_ids} == set(report.unknown)
    assert report.coverage == pytest.approx(0.5)


def test_the_warning_reads_as_a_sentence():
    """A record a person has to read should not say "1 finding(s)"."""
    assert fact_checker.claims_summary(
        fact_checker.FactCheckOutput(summary="nothing checkable", claims=[])
    ) == "the fact checker found no checkable claims"
