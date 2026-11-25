"""PowerPoint export: a deck from the same outline as Word and PDF."""

from __future__ import annotations

import io

from pptx import Presentation
from pptx.util import Inches

from app.services.export_presentation import render_pptx

WORKFLOW = {
    "title": "Explain Riverdale nitrate",
    "objective": "Explain the nitrate problem in Riverdale.",
    "instructions": None,
}

RUN = {
    "status": "completed",
    "run_number": 1,
    "tokens_in": 13982,
    "tokens_out": 2708,
    "fallback_used": False,
    "started_at": "2025-11-23T12:11:33Z",
    "completed_at": "2025-11-23T12:14:58Z",
    "final_output": (
        "# Nitrate in Riverdale\n\n"
        "Levels rose after 2015 [S1].\n\n"
        "## What the data shows\n\n"
        "- Shallow wells are worst\n"
        "- **Two** municipal supplies exceed the limit\n\n"
        "| Year | mg/L |\n|---|---|\n| 2019 | 11.4 |\n"
    ),
    "warnings": ["the planner's plan could not be validated"],
    "citation_report": {
        "total_markers": 3,
        "resolved": 2,
        "unresolved": 1,
        "never_cited": 1,
        "unresolved_labels": ["S4"],
    },
    "awaiting_approval": False,
    "budgets_json": {"max_tokens": 40000},
}

STEPS = [
    {
        "step_key": "research.r0",
        "agent_name": "researcher",
        "agent_version": 1,
        "provider_type": "openai_compatible",
        "model_name": "gpt-6-luna",
        "status": "completed",
        "attempt": 1,
        "tokens_in": 400,
        "tokens_out": 292,
        "latency_ms": 18101,
        "fallback_triggered": False,
        "started_at": "2025-11-23T12:11:33Z",
        "completed_at": "2025-11-23T12:11:51Z",
    }
]

SOURCES = [
    {
        "source_id": "S1",
        "title": "Riverdale water quality report",
        "url": "https://example.gov/riverdale/nitrate",
    }
]

FINDINGS = [
    {
        "severity": "medium",
        "kind": "support",
        "detail": "The source gives a 2019 figure, not a 2015 one.",
        "claim": "Nitrate doubled.",
        "source_ids": ["S1"],
    }
]


def deck() -> Presentation:
    data = render_pptx(
        workflow=WORKFLOW,
        run=RUN,
        steps=STEPS,
        sources=SOURCES,
        findings=FINDINGS,
    )
    return Presentation(io.BytesIO(data))


def text_of(presentation: Presentation) -> str:
    return "\n".join(
        shape.text_frame.text
        for slide in presentation.slides
        for shape in slide.shapes
        if shape.has_text_frame
    )


def test_pptx_is_a_widescreen_presentation_with_a_title_slide():
    presentation = deck()

    assert len(presentation.slides) >= 3
    assert presentation.slide_width == Inches(13.333)
    assert presentation.slide_height == Inches(7.5)
    body = text_of(presentation)
    assert "Explain Riverdale nitrate" in body
    assert "AURON" in body
    assert "RUN 1" in body


def test_pptx_keeps_the_deliverable_and_the_evidence():
    body = text_of(deck())

    # The deck is a summary, but it may not drop the answer or its sources.
    assert "Nitrate in Riverdale" in body
    assert "Shallow wells are worst" in body
    assert "Riverdale water quality report" in body
    assert "Verification findings" in body


def test_pptx_survives_a_run_with_no_sources():
    data = render_pptx(
        workflow=WORKFLOW,
        run={**RUN, "final_output": "A short answer."},
        steps=[],
        sources=[],
    )
    body = text_of(Presentation(io.BytesIO(data)))

    assert "A short answer." in body
    assert "No sources were retrieved." in body
