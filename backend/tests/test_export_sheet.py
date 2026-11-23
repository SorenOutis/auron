"""Spreadsheet export: the run as a record someone can sort.

The risk with an Excel export is that it looks right in a screenshot and is useless in
Excel — a header row that scrolls away, numbers stored as text, a filter over empty rows.
These tests read the workbook back and check those properties, not the presence of a file.
"""

from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from app.services.export_sheet import _SHEETS, render_xlsx
from tests.test_export_document import RUN, SOURCES, STEPS, WORKFLOW

RUN_WITH_FINDINGS = {
    **RUN,
    "status": "completed_with_findings",
    "warnings": [],
    "findings": [
        {
            "severity": "high",
            "kind": "support",
            "detail": "The cited source gives 2019, not 2015.",
            "claim": "Nitrate doubled after 2015.",
            "source_ids": ["S1", "S2"],
        },
        {
            "severity": "low",
            "kind": "citation",
            "detail": "[S4] is not in the retrieved set.",
            "claim": None,
            "source_ids": [],
        },
    ],
}


def workbook(**overrides):
    payload = {
        "workflow": WORKFLOW,
        "run": RUN_WITH_FINDINGS,
        "steps": STEPS,
        "sources": SOURCES,
        "findings": RUN_WITH_FINDINGS["findings"],
        "reviews": RUN["reviews"],
        "approvals": RUN["approvals"],
    }
    payload.update(overrides)
    return load_workbook(io.BytesIO(render_xlsx(**payload)))


def rows(sheet) -> list[list]:
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def summary_value(book, field: str):
    return {row[0]: row[1] for row in rows(book["Run"])}[field]


def test_every_sheet_a_reader_looks_for_is_there():
    book = workbook()

    assert book.sheetnames == list(_SHEETS)


def test_the_summary_holds_values_not_strings_of_values():
    book = workbook()

    assert summary_value(book, "Status") == "completed_with_findings"
    # A token column that arrives as text cannot be summed, which is the only reason to
    # ship a spreadsheet at all.
    assert summary_value(book, "Tokens in") == 13982
    assert summary_value(book, "Tokens out") == 2708
    assert summary_value(book, "Findings") == 2
    assert summary_value(book, "Findings by severity") == "high: 1, medium: 0, low: 1"
    assert summary_value(book, "Human decision") == "round 0: approved"


def test_steps_are_one_row_per_step_with_numeric_usage():
    book = workbook()
    body = rows(book["Steps"])

    assert body[0] == [
        "Step key",
        "Agent",
        "Agent version",
        "Status",
        "Attempt",
        "Provider",
        "Model",
        "Tokens in",
        "Tokens out",
        "Latency (ms)",
        "Fallback used",
        "Fallback reason",
        "Error code",
        "Started",
        "Completed",
    ]
    step = dict(zip(body[0], body[1], strict=True))
    assert step["Step key"] == "research.r0"
    assert step["Tokens out"] == 292
    assert step["Latency (ms)"] == 18101
    assert step["Fallback used"] is False


def test_sources_keep_the_citation_label_and_the_domain():
    body = rows(workbook()["Sources"])

    assert body[1][:4] == [
        "S1",
        "Riverdale water quality report",
        "https://example.gov/riverdale/nitrate",
        "example.gov",
    ]


def test_findings_keep_severity_kind_and_the_claims_they_are_about():
    body = rows(workbook()["Findings"])

    assert body[0] == ["Severity", "Kind", "Detail", "Claim", "Source labels"]
    assert body[1] == [
        "high",
        "support",
        "The cited source gives 2019, not 2015.",
        "Nitrate doubled after 2015.",
        "S1, S2",
    ]
    assert body[2][4] is None


def test_a_record_with_no_findings_produces_a_header_and_nothing_else():
    book = workbook(run=RUN, findings=[], reviews=[], approvals=[])

    assert rows(book["Findings"]) == [["Severity", "Kind", "Detail", "Claim", "Source labels"]]
    assert rows(book["Reviews"])[0] == ["Round", "Verdict", "Reviewer", "Feedback", "Recorded"]
    assert len(rows(book["Approvals"])) == 1


def test_the_deliverable_is_readable_rather_than_one_wall_of_text():
    body = rows(workbook()["Deliverable"])

    assert body[0] == ["Block", "Text"]
    # One row per block: a single cell of the whole draft is truncated by some readers and
    # cannot be compared between runs.
    assert body[1][0] == 1
    assert "Nitrate in Riverdale" in body[1][1]
    assert len(body) > 2


def test_the_header_row_stays_put_and_the_rows_can_be_filtered():
    for name in ("Steps", "Sources", "Findings", "Reviews", "Approvals"):
        sheet = workbook()[name]
        assert sheet.freeze_panes == "A2", name
        last = sheet.cell(row=sheet.max_row, column=sheet.max_column).column_letter
        assert sheet.auto_filter.ref == f"A1:{last}{sheet.max_row}", name


@pytest.mark.parametrize("field", ["Started", "Finished"])
def test_timestamps_are_iso_so_a_reader_can_parse_them(field: str):
    value = summary_value(workbook(), field)

    assert value.startswith("2025-11-23T12:") and value.endswith("Z")
