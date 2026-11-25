"""Word, PDF and Excel export over the real route and a real database.

The renderers are unit-tested elsewhere; what can only be proved here is the wiring — the
media type a browser acts on, the filename it saves under, and that the bytes the route
sends are the format the extension claims.
"""

from __future__ import annotations

import io

import pytest
from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader
from workflow_stack import Stack, create_workflow, start_run, wait_for_terminal

pytestmark = pytest.mark.integration


async def finished_run(stack: Stack) -> str:
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)
    return run_id


@pytest.mark.parametrize(
    ("format", "media_type", "extension"),
    [
        (
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".docx",
        ),
        ("pdf", "application/pdf", ".pdf"),
        (
            "pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            ".pptx",
        ),
        (
            "xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xlsx",
        ),
    ],
)
async def test_each_format_is_delivered_with_the_type_a_browser_needs(
    stack: Stack, format: str, media_type: str, extension: str
):
    run_id = await finished_run(stack)
    async with stack.client() as client:
        response = await client.get(f"/api/runs/{run_id}/export?format={format}")

    assert response.status_code == 200
    assert response.headers["content-type"] == media_type
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition
    # The extension is part of the contract: a .pdf that is really a text file opens in a
    # text editor and the reader blames the app.
    assert f"explain-riverdale-nitrate-run1{extension}" in disposition
    assert len(response.content) > 500


async def test_word_export_contains_the_run_a_reader_was_looking_at(stack: Stack):
    run_id = await finished_run(stack)
    async with stack.client() as client:
        response = await client.get(f"/api/runs/{run_id}/export?format=docx")

    document = Document(io.BytesIO(response.content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    tables = [
        [[cell.text for cell in row.cells] for row in table.rows] for table in document.tables
    ]

    assert "Explain Riverdale nitrate" in text
    assert "Deliverable" in text
    assert any(table[0][:3] == ["Label", "Source", "URL"] for table in tables)
    assert any(table[0][0] == "Step" and table[1][0] == "orchestrator" for table in tables)


async def test_pdf_export_is_a_pdf_with_the_deliverable_in_it(stack: Stack):
    run_id = await finished_run(stack)
    async with stack.client() as client:
        response = await client.get(f"/api/runs/{run_id}/export?format=pdf")

    assert response.content[:5] == b"%PDF-"
    body = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)
    assert "Explain Riverdale nitrate" in body
    assert "Deliverable" in body


async def test_excel_export_has_a_sheet_per_question(stack: Stack):
    run_id = await finished_run(stack)
    async with stack.client() as client:
        response = await client.get(f"/api/runs/{run_id}/export?format=xlsx")

    book = load_workbook(io.BytesIO(response.content))
    assert book.sheetnames == [
        "Run",
        "Deliverable",
        "Steps",
        "Sources",
        "Findings",
        "Reviews",
        "Approvals",
    ]
    steps = [[cell.value for cell in row] for row in book["Steps"].iter_rows()]
    assert [row[0] for row in steps[1:]] == [
        "orchestrator",
        "research",
        "analysis",
        "writer.r0",
        "fact_check.r0",
        "review.r0",
    ]
    summary = {row[0].value: row[1].value for row in book["Run"].iter_rows()}
    assert summary["Status"] == "completed"
