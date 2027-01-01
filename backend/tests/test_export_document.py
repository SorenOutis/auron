"""Word and PDF export: one outline, two renderers.

The point of the outline is that both formats print the same document, so the tests check
the outline for content and each renderer for the thing only it can get wrong — Word's
styles and tables, and the PDF's font encoding, which cannot represent whatever a model
decided to emit.
"""

from __future__ import annotations

import io

from docx import Document
from pypdf import PdfReader

from app.services.export_document import (
    Block,
    build_outline,
    draft_blocks,
    inline_segments,
    pdf_safe,
    plain,
    render_docx,
    render_pdf,
)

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
    "findings": [
        {
            "severity": "medium",
            "kind": "support",
            "detail": "The source gives a 2019 figure, not a 2015 one.",
            "claim": "Nitrate doubled.",
            "source_ids": ["S1"],
        }
    ],
    "reviews": [{"round": 0, "verdict": "revise", "feedback": ["cite the 2019 figure"]}],
    "approvals": [
        {"round": 0, "actor": "human", "decision": "approve", "note": "", "created_at": None}
    ],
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


def outline(**overrides):
    payload = {
        "workflow": WORKFLOW,
        "run": RUN,
        "steps": STEPS,
        "sources": SOURCES,
        "findings": RUN["findings"],
        "reviews": RUN["reviews"],
        "approvals": RUN["approvals"],
    }
    payload.update(overrides)
    return build_outline(**payload)


def text_of(blocks: list[Block]) -> str:
    parts = [block.text for block in blocks]
    parts.extend(item for block in blocks for item in block.items)
    parts.extend(cell for block in blocks for cell in block.headers)
    parts.extend(cell for block in blocks for row in block.rows for cell in row)
    return "\n".join(parts)


# --- inline markdown ------------------------------------------------------


def test_inline_markup_is_split_not_printed():
    assert inline_segments("a **b** and `c`") == [
        ("a ", "", None),
        ("b", "strong", None),
        (" and ", "", None),
        ("c", "code", None),
    ]


def test_link_text_is_kept_and_the_target_carried():
    assert inline_segments("see [the report](https://example.gov/x)") == [
        ("see ", "", None),
        ("the report", "link", "https://example.gov/x"),
    ]


def test_a_lone_asterisk_survives_untouched():
    # A half-parser that mangles "2 * 3" is worse than one that leaves emphasis alone.
    assert plain("2 * 3 * 4") == "2 * 3 * 4"


# --- the draft as blocks --------------------------------------------------


def test_draft_headings_bullets_and_tables_become_real_ones():
    blocks = draft_blocks(RUN["final_output"])
    kinds = [block.kind for block in blocks]

    # The draft's `#` is one level under the workflow title, its `##` one under that.
    assert kinds == ["h2", "para", "h3", "bullets", "table"]
    assert blocks[0].text == "Nitrate in Riverdale"
    assert blocks[3].items == [
        "Shallow wells are worst",
        "**Two** municipal supplies exceed the limit",
    ]
    # The `|---|` row is punctuation: the header must not arrive as data.
    assert blocks[4].headers == ["Year", "mg/L"]
    assert blocks[4].rows == [["2019", "11.4"]]


def test_wrapped_lines_join_into_one_paragraph():
    blocks = draft_blocks("First line\nsecond line\n\nSecond paragraph\n")

    assert [block.text for block in blocks] == ["First line second line", "Second paragraph"]


def test_a_quoted_line_reads_as_a_quote():
    blocks = draft_blocks("> taken from the report\n> across two lines\n")

    assert blocks == [Block("quote", "taken from the report across two lines")]


# --- the outline ----------------------------------------------------------


def test_outline_carries_the_task_the_result_and_the_evidence():
    body = text_of(outline())

    assert "Explain Riverdale nitrate" in body
    assert "Explain the nitrate problem in Riverdale." in body
    assert "Deliverable" in body
    assert "Nitrate in Riverdale" in body
    assert "Riverdale water quality report" in body
    assert "https://example.gov/riverdale/nitrate" in body
    assert "The source gives a 2019 figure, not a 2015 one." in body
    assert "research.r0" in body
    assert "max_tokens: 40000" in body


def test_outline_records_the_human_decision_as_a_record():
    body = text_of(outline())

    # "approved" is what happened; "approve" is what the button says.
    assert "Round 0: approved" in body
    assert "Round 0: approve\n" not in body


def test_outline_calls_a_parked_draft_a_draft():
    parked = outline(run={**RUN, "status": "awaiting_approval", "awaiting_approval": True})

    assert "Draft awaiting approval" in text_of(parked)
    assert "Deliverable" not in text_of(parked)


# --- Word -----------------------------------------------------------------


def render(blocks=None):
    return render_docx(blocks or outline(), title=WORKFLOW["title"])


def test_docx_is_a_word_document_a_reader_can_open():
    data = render()

    assert data[:2] == b"PK"
    document = Document(io.BytesIO(data))
    paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    assert paragraphs[0] == "Explain Riverdale nitrate"
    assert "Deliverable" in paragraphs
    assert document.core_properties.title == "Explain Riverdale nitrate"


def test_docx_keeps_the_draft_headings_as_headings():
    document = Document(io.BytesIO(render()))
    heading_styles = {
        paragraph.text: paragraph.style.name
        for paragraph in document.paragraphs
        if paragraph.style.name.startswith("Heading")
    }

    assert heading_styles["Explain Riverdale nitrate"] == "Heading 1"
    assert heading_styles["Nitrate in Riverdale"] == "Heading 2"
    # The draft's own subheadings nest under it rather than sitting beside "Deliverable".
    assert heading_styles["What the data shows"] == "Heading 3"


def test_docx_tables_carry_the_data_not_just_a_shape():
    document = Document(io.BytesIO(render()))
    tables = [
        [[cell.text for cell in row.cells] for row in table.rows] for table in document.tables
    ]

    assert ["Label", "Source", "URL"] in [table[0] for table in tables]
    sources = next(table for table in tables if table[0][0] == "Label")
    assert sources[1] == [
        "S1",
        "Riverdale water quality report",
        "https://example.gov/riverdale/nitrate",
    ]
    findings = next(table for table in tables if table[0][0] == "Severity")
    assert findings[1][-1] == "The source gives a 2019 figure, not a 2015 one."


def test_docx_footer_names_the_source_of_the_document():
    document = Document(io.BytesIO(render()))

    assert "Auron" in document.sections[0].footer.paragraphs[0].text


def test_docx_survives_a_title_word_cannot_render_alone():
    blocks = outline(workflow={**WORKFLOW, "title": "Riverdale \u2014 nitrate \u2713"})

    document = Document(io.BytesIO(render_docx(blocks, title="Riverdale")))

    assert document.paragraphs[0].text == "Riverdale \u2014 nitrate \u2713"


# --- PDF ------------------------------------------------------------------


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


def test_pdf_is_a_pdf_and_says_what_happened():
    data = render_pdf(outline(), title=WORKFLOW["title"])
    body = pdf_text(data)

    assert data[:5] == b"%PDF-"
    assert b"%%EOF" in data[-1024:]
    assert "Explain Riverdale nitrate" in body
    assert "Deliverable" in body
    assert "The source gives a 2019 figure, not a 2015 one." in body
    assert "S1" in body
    assert "Round 0: approved" in body


def test_pdf_pages_are_numbered_and_attributed():
    body = pdf_text(render_pdf(outline(), title=WORKFLOW["title"]))

    assert "Auron" in body
    assert "page 1" in body


def test_pdf_tables_fit_inside_the_page():
    # A table without declared widths is clipped at the right margin, silently.
    blocks = [
        Block(
            "table",
            headers=["Step", "Agent", "Provider", "Model", "Status", "Tokens out", "Latency"],
            rows=[["x" * 60] * 7],
            widths=[0.17, 0.13, 0.13, 0.17, 0.13, 0.13, 0.14],
        )
    ]

    body = pdf_text(render_pdf(blocks, title="t"))

    # Every column's text is present in the extracted layer (wrapped across lines inside
    # each column): nothing fell off the page.
    assert body.replace("\n", "").count("x" * 60) == 7


def test_pdf_encodes_characters_the_standard_fonts_cannot_draw():
    assert pdf_safe("a \u2192 b \u00b7 c \u2014 d") == "a -> b \u00b7 c \u2014 d"
    # Unknown glyphs become a visible placeholder rather than raising mid-export.
    assert pdf_safe("\U0001f600") == "?"
    assert pdf_safe("ok \u00e9") == "ok \u00e9"


def test_pdf_renders_a_draft_full_of_unsupported_characters():
    body = pdf_text(
        render_pdf(
            build_outline(
                workflow={**WORKFLOW, "title": "Nitrate \U0001f600 levels"},
                run={**RUN, "final_output": "Quote \u201craised\u201d \u2192 see \u2713 table."},
                steps=STEPS,
                sources=SOURCES,
            ),
            title="Nitrate",
        )
    )

    assert "Nitrate ? levels" in body
    assert "Quote" in body and "->" in body
