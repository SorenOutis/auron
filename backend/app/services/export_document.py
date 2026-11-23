"""Word and PDF export of a finished run.

Both formats print the same document, so they are built from the same outline: a list of
blocks produced once from the run payload, then rendered twice. If the two were written
independently the Word file would silently grow a section the PDF never had, and nobody
would notice until a reader compared them.

The outline mirrors `render_markdown` in content, not in syntax — what an export says is
the contract; how it says it is up to the format.

Two constraints shape the PDF: it uses the fourteen standard fonts that every reader
already has (so no font files ship with the app and the file opens anywhere), and those
fonts are Latin-1 only. Characters outside that set are transliterated where an obvious
equivalent exists and replaced with `?` where none does, rather than raising in the middle
of an export.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.services.export import (
    _DECISION_WORDS,
    _body_heading,
    _fmt_duration,
    _fmt_time,
)

BlockKind = Literal[
    "h1", "h2", "h3", "para", "quote", "bullets", "numbers", "table", "rule", "meta"
]


@dataclass
class Block:
    kind: BlockKind
    text: str = ""
    items: list[str] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    #: Column weights, as a share of the printable width. A PDF table has no auto-fit: an
    #: over-wide row is clipped at the right margin, silently, so the widths are declared.
    widths: list[float] | None = None


# --- inline markdown ------------------------------------------------------


_INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def inline_segments(text: str) -> list[tuple[str, str, str | None]]:
    """Split one line into `(text, style, href)` runs.

    Styles are the ones a reader would miss if they vanished: strong, code, and a link.
    Emphasis is deliberately not supported — the deliverables use `**` and backticks, and
    a half-parser that mangles a stray asterisk is worse than one that leaves it alone.
    """
    segments: list[tuple[str, str, str | None]] = []
    for part in _INLINE.split(text):
        if part == "":
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            segments.append((part[2:-2], "strong", None))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            segments.append((part[1:-1], "code", None))
        elif (match := re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", part)) is not None:
            segments.append((match.group(1), "link", match.group(2)))
        else:
            segments.append((part, "", None))
    return segments


def plain(text: str) -> str:
    """The same line with its markup removed, for cells and titles."""
    return "".join(segment for segment, _, _ in inline_segments(text))


# --- markdown draft -> blocks ---------------------------------------------


def _is_table_rule(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and set(stripped) <= set("|-: ")


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def draft_blocks(markdown: str) -> list[Block]:
    """Turn the deliverable into the same block vocabulary the rest of the document uses.

    A draft is Markdown because that is what the writer produces and what the page renders.
    Printing it as a PDF means reading it, not pasting it: a heading is a heading in Word
    too, so the document has a navigation pane and an outline instead of one long run of
    asterisks.
    """
    blocks: list[Block] = []
    paragraph: list[str] = []
    bullets: list[str] = []
    numbers: list[str] = []
    table: list[list[str]] = []
    quote: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(Block("para", " ".join(paragraph)))
            paragraph.clear()

    def flush_bullets() -> None:
        if bullets:
            blocks.append(Block("bullets", items=list(bullets)))
            bullets.clear()

    def flush_numbers() -> None:
        if numbers:
            blocks.append(Block("numbers", items=list(numbers)))
            numbers.clear()

    def flush_quote() -> None:
        if quote:
            blocks.append(Block("quote", " ".join(quote)))
            quote.clear()

    def flush_table() -> None:
        if table:
            blocks.append(Block("table", headers=table[0], rows=[row for row in table[1:]]))
            table.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_bullets()
        flush_numbers()
        flush_quote()
        flush_table()

    for raw in markdown.splitlines():
        line = raw.rstrip()
        stripped = line.strip()

        if _is_table_rule(stripped):
            # The `|---|` row is punctuation, not data: the header is already in hand.
            continue
        if stripped.startswith("|"):
            flush_paragraph()
            flush_bullets()
            flush_numbers()
            flush_quote()
            table.append(_table_cells(stripped))
            continue
        flush_table()

        if stripped == "":
            flush_all()
            continue
        if re.fullmatch(r"-{3,}|\*{3,}|_{3,}", stripped):
            flush_all()
            blocks.append(Block("rule"))
            continue
        if heading := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            flush_all()
            # The document's own H1 is the workflow title, so the draft's H1 sits one level
            # below it and everything deeper nests from there — otherwise a draft section is
            # a sibling of "Deliverable" instead of part of it.
            level = min(len(heading.group(1)) + 1, 3)
            blocks.append(Block(f"h{level}", heading.group(2).strip()))
            continue
        if stripped.startswith(">"):
            flush_paragraph()
            flush_bullets()
            flush_numbers()
            quote.append(stripped.lstrip("> ").strip())
            continue
        if marker := re.match(r"^[-*+]\s+(.*)$", stripped):
            flush_paragraph()
            flush_numbers()
            flush_quote()
            bullets.append(marker.group(1).strip())
            continue
        if marker := re.match(r"^\d+[.)]\s+(.*)$", stripped):
            flush_paragraph()
            flush_bullets()
            flush_quote()
            numbers.append(marker.group(1).strip())
            continue

        flush_bullets()
        flush_numbers()
        flush_quote()
        paragraph.append(stripped)

    flush_all()
    return blocks


# --- the document outline -------------------------------------------------


def _cells(values: list[Any]) -> list[str]:
    return [plain("—" if value in (None, "") else str(value)) for value in values]


def build_outline(
    *,
    workflow: dict[str, Any],
    run: dict[str, Any],
    steps: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    findings: list[dict[str, Any]] | None = None,
    reviews: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> list[Block]:
    blocks: list[Block] = []
    blocks.append(Block("h1", plain(str(workflow.get("title") or "Untitled workflow"))))

    objective = str(workflow.get("objective") or "").strip()
    if objective:
        blocks.append(Block("quote", objective))

    status = str(run.get("status", "unknown"))
    blocks.append(
        Block(
            "meta",
            f"Status {status}  ·  Run {run.get('run_number', 1)}  ·  "
            f"Duration {_fmt_duration(run.get('started_at'), run.get('completed_at'))}  ·  "
            f"Tokens {int(run.get('tokens_in') or 0)} in / {int(run.get('tokens_out') or 0)} out",
        )
    )
    if run.get("fallback_used"):
        blocks.append(
            Block("para", "Provider fallback: the fallback provider answered at least one step.")
        )
    if run.get("error_code"):
        blocks.append(
            Block("para", f"Error: {run['error_code']} — {run.get('error_message') or ''}".strip())
        )
    blocks.append(
        Block(
            "meta",
            f"Started {_fmt_time(run.get('started_at'))}  ·  "
            f"Finished {_fmt_time(run.get('completed_at'))}",
        )
    )

    blocks.append(Block("h2", _body_heading(run)))
    body = str(run.get("final_output") or "").strip()
    if body:
        blocks.extend(draft_blocks(body))
    else:
        blocks.append(Block("quote", "This run produced no deliverable."))

    warnings = run.get("warnings") or []
    if warnings:
        blocks.append(Block("h2", "Warnings"))
        blocks.append(Block("bullets", items=[str(w) for w in warnings]))

    blocks.append(Block("h2", "Sources"))
    if sources:
        blocks.append(
            Block(
                "table",
                headers=["Label", "Source", "URL"],
                widths=[0.12, 0.36, 0.52],
                rows=[
                    [
                        str(source.get("source_id") or ""),
                        plain(str(source.get("title") or source.get("url") or "untitled")),
                        str(source.get("url") or ""),
                    ]
                    for source in sources
                ],
            )
        )
    else:
        blocks.append(Block("quote", "No sources were retrieved."))

    if findings:
        blocks.append(Block("h2", "Verification findings"))
        blocks.append(
            Block(
                "meta",
                "Citation findings are mechanical; support findings are a model's judgement "
                "about whether a source backs a claim.",
            )
        )
        blocks.append(
            Block(
                "table",
                headers=["Severity", "Kind", "Finding"],
                widths=[0.13, 0.15, 0.72],
                rows=[
                    _cells([finding.get("severity"), finding.get("kind"), finding.get("detail")])
                    for finding in findings
                ],
            )
        )

    if reviews:
        blocks.append(Block("h2", "Review history"))
        blocks.append(
            Block(
                "bullets",
                items=[
                    f"Round {review.get('round')}: {review.get('verdict')}"
                    + (
                        " — " + "; ".join(review.get("feedback") or [])
                        if review.get("feedback")
                        else ""
                    )
                    for review in reviews
                ],
            )
        )

    if approvals:
        blocks.append(Block("h2", "Human approval"))
        lines = []
        for approval in approvals:
            decision = str(approval.get("decision"))
            word = _DECISION_WORDS.get(decision, decision)
            note = f" — {approval.get('note')}" if approval.get("note") else ""
            lines.append(f"Round {approval.get('round')}: {word}{note}")
        blocks.append(Block("bullets", items=lines))

    citation = run.get("citation_report") or {}
    if citation:
        blocks.append(Block("h2", "Citation check"))
        blocks.append(
            Block(
                "bullets",
                items=[
                    f"Markers in the draft: {citation.get('total_markers', 0)}",
                    f"Resolved to a retrieved source: {citation.get('resolved', 0)}",
                    f"Unresolved: {citation.get('unresolved', 0)}",
                    f"Sources never cited: {citation.get('never_cited', 0)}",
                ]
                + (
                    ["Unresolved labels: " + ", ".join(citation["unresolved_labels"])]
                    if citation.get("unresolved_labels")
                    else []
                ),
            )
        )

    blocks.append(Block("h2", "Steps"))
    blocks.append(
        Block(
            "table",
            headers=["Step", "Agent", "Provider", "Model", "Status", "Tokens out", "Latency"],
            widths=[0.17, 0.13, 0.13, 0.17, 0.13, 0.13, 0.14],
            rows=[
                _cells(
                    [
                        step.get("step_key"),
                        step.get("agent_name"),
                        step.get("provider_type"),
                        step.get("model_name"),
                        step.get("status"),
                        step.get("tokens_out"),
                        f"{int(step.get('latency_ms') or 0)} ms",
                    ]
                )
                for step in steps
            ],
        )
    )

    budgets = run.get("budgets_json") or {}
    if budgets:
        blocks.append(Block("h2", "Budgets"))
        blocks.append(
            Block("bullets", items=[f"{key}: {value}" for key, value in sorted(budgets.items())])
        )

    blocks.append(Block("meta", f"Exported {_fmt_time(datetime.now(UTC))} from Auron."))
    return blocks


# --- Word -----------------------------------------------------------------

_INK = (0x1D, 0x1B, 0x18)
_MUTED = (0x6B, 0x65, 0x5C)
_HAIRLINE = "#D6D1C7"


def _docx_borders(table) -> None:
    """Hairline rules, no fills.

    The built-in table styles are not in python-docx's default template, and the ones Word
    does ship are blue-headed and banded. Auron's own pages are rules on paper, so the
    document matches the app instead of a wizard default.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    properties = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), _HAIRLINE)
        borders.append(element)
    properties.append(borders)


def _docx_runs(paragraph, text: str, *, size: float | None = None) -> None:
    from docx.shared import Pt, RGBColor

    for segment, style, _href in inline_segments(text):
        run = paragraph.add_run(segment)
        if size is not None:
            run.font.size = Pt(size)
        if style == "strong":
            run.bold = True
        elif style == "code":
            run.font.name = "Consolas"
            run.font.size = Pt((size or 10.5) - 1)
            run.font.color.rgb = RGBColor(*_INK)
        elif style == "link":
            run.underline = True
            run.font.color.rgb = RGBColor(*_INK)


def render_docx(outline: list[Block], *, title: str) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin = section.right_margin = Cm(2.2)

    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(8)

    for name, size in (("Heading 1", 20), ("Heading 2", 13), ("Heading 3", 11.5)):
        style = document.styles[name]
        style.font.name = "Georgia"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(*_INK)
        style.paragraph_format.space_before = Pt(16 if name != "Heading 1" else 0)
        style.paragraph_format.space_after = Pt(6)

    document.core_properties.title = title
    document.core_properties.author = "Auron"
    document.core_properties.comments = "Exported from Auron, a multi-agent workflow platform."

    footer = section.footer.paragraphs[0]
    footer.text = f"Auron · {plain(title)}"
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for run in footer.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(*_MUTED)

    for block in outline:
        if block.kind == "h1":
            document.add_heading(plain(block.text), level=1)
        elif block.kind == "h2":
            document.add_heading(plain(block.text), level=2)
        elif block.kind == "h3":
            document.add_heading(plain(block.text), level=3)
        elif block.kind == "meta":
            paragraph = document.add_paragraph()
            _docx_runs(paragraph, block.text, size=8.5)
            for run in paragraph.runs:
                run.font.color.rgb = RGBColor(*_MUTED)
        elif block.kind == "quote":
            paragraph = document.add_paragraph()
            _docx_runs(paragraph, block.text)
            for run in paragraph.runs:
                run.italic = True
                run.font.color.rgb = RGBColor(*_MUTED)
        elif block.kind in ("bullets", "numbers"):
            style = "List Bullet" if block.kind == "bullets" else "List Number"
            for item in block.items:
                _docx_runs(document.add_paragraph(style=style), item)
        elif block.kind == "rule":
            paragraph = document.add_paragraph()
            paragraph.add_run("─" * 30)
            for run in paragraph.runs:
                run.font.color.rgb = RGBColor(*_MUTED)
        elif block.kind == "table":
            table = document.add_table(rows=1, cols=max(1, len(block.headers)))
            _docx_borders(table)
            header = table.rows[0]
            for index, heading in enumerate(block.headers):
                cell = header.cells[index]
                cell.text = ""
                run = cell.paragraphs[0].add_run(heading)
                run.bold = True
                run.font.size = Pt(9)
                run.font.name = "Consolas"
                run.font.color.rgb = RGBColor(*_MUTED)
            for row in block.rows:
                cells = table.add_row().cells
                for index, value in enumerate(row[: len(block.headers)]):
                    cells[index].text = ""
                    run = cells[index].paragraphs[0].add_run(value)
                    run.font.size = Pt(9)
            document.add_paragraph()
        else:
            paragraph = document.add_paragraph()
            _docx_runs(paragraph, block.text)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# --- PDF ------------------------------------------------------------------

#: WinAnsi cannot represent these, and the standard fonts are the only ones available, so
#: the obvious equivalents are substituted rather than guessed at in a different typeface.
_PDF_TRANSLITERATE = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "—",
    "\u2026": "...",
    "\u2022": "-",
    "\u00a0": " ",
    "\u2192": "->",
    "\u2190": "<-",
    "\u2264": "<=",
    "\u2265": ">=",
    "\u2212": "-",
    "\u2713": "yes",
    "\u2717": "no",
    "\u00b7": "·",
}


def pdf_safe(text: str) -> str:
    """Make text renderable by the standard PDF fonts."""
    out = []
    for character in text:
        if character in _PDF_TRANSLITERATE:
            out.append(_PDF_TRANSLITERATE[character])
            continue
        try:
            character.encode("cp1252")
        except UnicodeEncodeError:
            out.append("?")
            continue
        out.append(character)
    return "".join(out)


def _pdf_markup(text: str) -> str:
    """Escape for reportlab's mini-HTML and keep the emphasis a reader would miss."""
    pieces: list[str] = []
    for segment, style, href in inline_segments(text):
        escaped = pdf_safe(segment).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        if style == "strong":
            pieces.append(f"<b>{escaped}</b>")
        elif style == "code":
            pieces.append(f'<font face="Courier">{escaped}</font>')
        elif style == "link" and href:
            pieces.append(f'<link href="{pdf_safe(href)}">{escaped}</link>')
        else:
            pieces.append(escaped)
    return "".join(pieces)


def render_pdf(outline: list[Block], *, title: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        HRFlowable,
        ListFlowable,
        ListItem,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    ink = colors.HexColor("#1D1B18")
    muted = colors.HexColor("#6B655C")
    hairline = colors.HexColor(_HAIRLINE)

    base = ParagraphStyle(
        "body", fontName="Helvetica", fontSize=9.6, leading=14, textColor=ink, alignment=TA_LEFT
    )
    styles = {
        "h1": ParagraphStyle(
            "h1", parent=base, fontName="Times-Bold", fontSize=21, leading=25, spaceAfter=6
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base,
            fontName="Times-Bold",
            fontSize=13.5,
            leading=17,
            spaceBefore=16,
            spaceAfter=5,
        ),
        "h3": ParagraphStyle(
            "h3", parent=base, fontName="Times-Bold", fontSize=11.5, leading=15, spaceBefore=10
        ),
        "para": base,
        "quote": ParagraphStyle(
            "quote", parent=base, fontName="Helvetica-Oblique", textColor=muted, leftIndent=8
        ),
        "meta": ParagraphStyle(
            "meta", parent=base, fontName="Courier", fontSize=8, leading=12, textColor=muted
        ),
        "bullet": base,
    }

    available = A4[0] - 44 * mm
    story: list[Any] = []
    for block in outline:
        if block.kind in styles:
            story.append(Paragraph(_pdf_markup(block.text), styles[block.kind]))
        elif block.kind in ("bullets", "numbers"):
            story.append(
                ListFlowable(
                    [
                        ListItem(Paragraph(_pdf_markup(item), styles["bullet"]))
                        for item in block.items
                    ],
                    bulletType="bullet" if block.kind == "bullets" else "1",
                    bulletFontSize=7,
                    leftIndent=14,
                )
            )
        elif block.kind == "rule":
            story.append(HRFlowable(width="100%", color=hairline, thickness=0.6))
        elif block.kind == "table":
            data = [block.headers] + block.rows
            weights = block.widths or [1.0 / len(block.headers)] * len(block.headers)
            table = Table(
                [[_pdf_markup(cell) for cell in row] for row in data],
                colWidths=[available * weight for weight in weights],
                repeatRows=1,
                hAlign="LEFT",
            )
            table.setStyle(
                TableStyle(
                    [
                        ("FONT", (0, 0), (-1, 0), "Courier", 7.2),
                        ("TEXTCOLOR", (0, 0), (-1, 0), muted),
                        ("FONT", (0, 1), (-1, -1), "Helvetica", 7.8),
                        ("TEXTCOLOR", (0, 1), (-1, -1), ink),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.6, ink),
                        ("LINEBELOW", (0, 1), (-1, -1), 0.4, hairline),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            story.append(table)
            story.append(Spacer(1, 8))
    story = story or [Paragraph("This run produced no content.", base)]

    def decorate(canvas, document) -> None:
        canvas.saveState()
        canvas.setFont("Courier", 7)
        canvas.setFillColor(muted)
        canvas.drawString(
            22 * mm, 12 * mm, pdf_safe(f"Auron · {plain(title)} · page {document.page}")
        )
        canvas.restoreState()

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=plain(title),
        author="Auron",
        subject="Workflow run export",
        creator="Auron",
    )
    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()
