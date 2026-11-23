"""Spreadsheet export of a finished run.

A workflow run is mostly a small relational record — steps, sources, findings, reviews,
approvals — and that is exactly what a spreadsheet is for. Sheer prose would be better
served by the Word or PDF export; this one exists so the numbers can be sorted, filtered,
and compared across runs, so every table is a real Excel table: header in row 1, frozen,
filterable, with column widths chosen to be read rather than to fit.

Values are written as values (numbers as numbers, timestamps as text in ISO-8601) so a
reader can `SUM` a token column without parsing it first.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

from app.services.export import _DECISION_WORDS, _as_datetime, _fmt_duration


def _iso_time(value: Any) -> str:
    """ISO-8601, not the human form the document uses.

    Excel, pandas and every scheduler expect `T` between the date and the time; the space
    that reads better on a page makes the cell a string that only looks like a date.
    """
    parsed = _as_datetime(value)
    if parsed is None:
        return ""
    return parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


_SHEETS = (
    "Run",
    "Deliverable",
    "Steps",
    "Sources",
    "Findings",
    "Reviews",
    "Approvals",
)


def _sheet(workbook, title: str, headers: list[str], widths: list[int]):
    sheet = workbook.create_sheet(title)
    sheet.append(headers)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = width
    sheet.freeze_panes = "A2"
    return sheet


def _finish(sheet, rows: int) -> None:
    """Bold the header rule and turn the block into a filterable table.

    `auto_filter` is set over the used range only: Excel chokes on a filter that includes
    empty rows, and an empty sheet (a run with no findings, say) has none to offer.
    """
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    hairline = Side(style="thin", color="D6D1C7")
    for cell in sheet[1]:
        cell.font = Font(bold=True, name="Consolas", size=9, color="6B655C")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.fill = PatternFill(fill_type=None)
        cell.border = Border(bottom=hairline)
    sheet.row_dimensions[1].height = 22
    if rows > 0:
        last_column = sheet.cell(row=rows + 1, column=sheet.max_column).column_letter
        sheet.auto_filter.ref = f"A1:{last_column}{rows + 1}"


def render_xlsx(
    *,
    workflow: dict[str, Any],
    run: dict[str, Any],
    steps: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    findings: list[dict[str, Any]] | None = None,
    reviews: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    findings = findings or []
    reviews = reviews or []
    approvals = approvals or []

    workbook = Workbook()
    workbook.remove(workbook.active)

    # --- Run: the facts a reader would otherwise hunt for across the other sheets.
    summary = _sheet(workbook, "Run", ["Field", "Value"], [30, 90])
    citation = run.get("citation_report") or {}
    facts: list[tuple[str, Any]] = [
        ("Workflow", workflow.get("title")),
        ("Objective", workflow.get("objective")),
        ("Instructions", workflow.get("instructions")),
        ("Status", run.get("status")),
        ("Run number", run.get("run_number")),
        ("Trigger", run.get("trigger")),
        ("Started", _iso_time(run.get("started_at"))),
        ("Finished", _iso_time(run.get("completed_at"))),
        ("Duration", _fmt_duration(run.get("started_at"), run.get("completed_at"))),
        ("Tokens in", int(run.get("tokens_in") or 0)),
        ("Tokens out", int(run.get("tokens_out") or 0)),
        ("Provider fallback used", bool(run.get("fallback_used"))),
        ("Awaiting approval", bool(run.get("awaiting_approval"))),
        (
            "Human decision",
            ", ".join(
                f"round {item.get('round')}: "
                f"{_DECISION_WORDS.get(str(item.get('decision')), str(item.get('decision')))}"
                for item in approvals
            )
            or "none",
        ),
        ("Steps recorded", len(steps)),
        ("Sources retrieved", len(sources)),
        ("Findings", len(findings)),
        # The counts the summary table cannot show, kept next to the total so a reader can
        # see at a glance whether a run was clean or merely finished.
        (
            "Findings by severity",
            ", ".join(
                f"{severity}: {sum(1 for f in findings if f.get('severity') == severity)}"
                for severity in ("high", "medium", "low")
            ),
        ),
        ("Citation markers", citation.get("total_markers", "")),
        ("Citations resolved", citation.get("resolved", "")),
        ("Citations unresolved", citation.get("unresolved", "")),
        ("Deliverable characters", len(str(run.get("final_output") or ""))),
        ("Exported", _iso_time(datetime.now(UTC))),
    ]
    if run.get("error_code"):
        facts.append(("Error", f"{run['error_code']} — {run.get('error_message') or ''}".strip()))
    for field_name, value in facts:
        summary.append([field_name, value])
    _finish(summary, len(facts))
    for row in summary.iter_rows(min_row=2, max_col=1):
        row[0].font = Font(bold=True, size=9.5)
    for row in summary.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].alignment = Alignment(vertical="top", wrap_text=True)

    # --- Deliverable: the draft as text, one block per row, so it survives being sorted
    # and does not vanish into a single 5,000-character cell that Excel truncates on read.
    draft = _sheet(workbook, "Deliverable", ["Block", "Text"], [8, 120])
    body = str(run.get("final_output") or "").strip()
    blocks = [block.strip() for block in body.split("\n\n") if block.strip()]
    for index, block in enumerate(blocks, start=1):
        draft.append([index, block])
    _finish(draft, len(blocks))
    for row in draft.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].alignment = Alignment(vertical="top", wrap_text=True)

    # --- Steps
    step_headers = [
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
    step_sheet = _sheet(
        workbook,
        "Steps",
        step_headers,
        [16, 14, 9, 14, 8, 11, 22, 10, 11, 12, 12, 30, 14, 20, 20],
    )
    for step in steps:
        step_sheet.append(
            [
                step.get("step_key"),
                step.get("agent_name"),
                step.get("agent_version"),
                step.get("status"),
                step.get("attempt"),
                step.get("provider_type"),
                step.get("model_name"),
                step.get("tokens_in"),
                step.get("tokens_out"),
                step.get("latency_ms"),
                bool(step.get("fallback_triggered")),
                step.get("fallback_reason"),
                step.get("error_code"),
                _iso_time(step.get("started_at")),
                _iso_time(step.get("completed_at")),
            ]
        )
    _finish(step_sheet, len(steps))
    for row in step_sheet.iter_rows(min_row=2, min_col=7, max_col=7):
        row[0].font = Font(name="Consolas", size=9)

    # --- Sources
    source_headers = ["Label", "Title", "URL", "Domain", "Content hash", "Retrieved"]
    source_sheet = _sheet(workbook, "Sources", source_headers, [8, 52, 52, 22, 20, 20])
    for source in sources:
        url = str(source.get("url") or "")
        metadata = source.get("metadata") or {}
        domain = metadata.get("domain") if isinstance(metadata, dict) else None
        source_sheet.append(
            [
                source.get("source_id"),
                source.get("title"),
                url,
                domain or (url.split("/")[2] if "//" in url else ""),
                source.get("content_hash"),
                _iso_time(source.get("retrieved_at")),
            ]
        )
    _finish(source_sheet, len(sources))

    # --- Findings
    finding_headers = ["Severity", "Kind", "Detail", "Claim", "Source labels"]
    finding_sheet = _sheet(workbook, "Findings", finding_headers, [11, 18, 80, 60, 16])
    for finding in findings:
        finding_sheet.append(
            [
                finding.get("severity"),
                finding.get("kind"),
                finding.get("detail"),
                finding.get("claim"),
                ", ".join(finding.get("source_ids") or []),
            ]
        )
    _finish(finding_sheet, len(findings))

    # --- Reviews
    review_headers = ["Round", "Verdict", "Reviewer", "Feedback", "Recorded"]
    review_sheet = _sheet(workbook, "Reviews", review_headers, [8, 14, 18, 90, 20])
    for review in reviews:
        review_sheet.append(
            [
                review.get("round"),
                review.get("verdict"),
                review.get("reviewer_agent"),
                "\n".join(review.get("feedback") or []),
                _iso_time(review.get("created_at")),
            ]
        )
    _finish(review_sheet, len(reviews))
    for row in review_sheet.iter_rows(min_row=2, min_col=4, max_col=4):
        row[0].alignment = Alignment(vertical="top", wrap_text=True)

    # --- Approvals
    approval_headers = ["Round", "Actor", "Decision", "Note", "Recorded"]
    approval_sheet = _sheet(workbook, "Approvals", approval_headers, [8, 14, 18, 70, 20])
    for approval in approvals:
        approval_sheet.append(
            [
                approval.get("round"),
                approval.get("actor"),
                approval.get("decision"),
                approval.get("note"),
                _iso_time(approval.get("created_at")),
            ]
        )
    _finish(approval_sheet, len(approvals))

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
