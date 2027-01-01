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
    "h1", "h2", "h3", "para", "quote", "code", "bullets", "numbers", "table", "rule", "meta"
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


_INLINE = re.compile(
    r"(\*\*[^*]+\*\*|\*(?!\s)[^*\n]+(?<!\s)\*|`[^`]+`|\[[^\]]+\]\([^)]+\))"
)


def inline_segments(text: str) -> list[tuple[str, str, str | None]]:
    """Split one line into `(text, style, href)` runs."""
    segments: list[tuple[str, str, str | None]] = []
    for part in _INLINE.split(text):
        if part == "":
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            segments.append((part[2:-2], "strong", None))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            segments.append((part[1:-1], "italic", None))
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

    lines = markdown.splitlines()
    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        line = raw.rstrip()
        stripped = line.strip()

        if stripped.startswith("```"):
            flush_all()
            code_lines: list[str] = []
            idx += 1
            while idx < len(lines) and not lines[idx].strip().startswith("```"):
                code_lines.append(lines[idx].rstrip())
                idx += 1
            blocks.append(Block("code", "\n".join(code_lines)))
            idx += 1
            continue

        if _is_table_rule(stripped):
            # The `|---|` row is punctuation, not data: the header is already in hand.
            idx += 1
            continue
        if stripped.startswith("|"):
            flush_paragraph()
            flush_bullets()
            flush_numbers()
            flush_quote()
            table.append(_table_cells(stripped))
            idx += 1
            continue
        flush_table()

        if stripped == "":
            flush_all()
            idx += 1
            continue
        if re.fullmatch(r"-{3,}|\*{3,}|_{3,}", stripped):
            flush_all()
            blocks.append(Block("rule"))
            idx += 1
            continue
        if heading := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            flush_all()
            # The document's own H1 is the workflow title, so the draft's H1 sits one level
            # below it and everything deeper nests from there — otherwise a draft section is
            # a sibling of "Deliverable" instead of part of it.
            level = min(len(heading.group(1)) + 1, 3)
            blocks.append(Block(f"h{level}", heading.group(2).strip()))
            idx += 1
            continue
        if stripped.startswith(">"):
            flush_paragraph()
            flush_bullets()
            flush_numbers()
            quote.append(stripped.lstrip("> ").strip())
            idx += 1
            continue
        if marker := re.match(r"^[-*+]\s+(.*)$", stripped):
            flush_paragraph()
            flush_numbers()
            flush_quote()
            bullets.append(marker.group(1).strip())
            idx += 1
            continue
        if marker := re.match(r"^\d+[.)]\s+(.*)$", stripped):
            flush_paragraph()
            flush_bullets()
            flush_quote()
            numbers.append(marker.group(1).strip())
            idx += 1
            continue

        flush_bullets()
        flush_numbers()
        flush_quote()
        paragraph.append(stripped)
        idx += 1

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
    title_text = plain(str(workflow.get("title") or "Untitled workflow"))
    blocks.append(Block("h1", title_text))

    # Prefer this run's prompt on follow-up turns so a chat that started with "hello"
    # does not print "hello" as the subtitle of a deep research PDF.
    objective = str(run.get("request_text") or workflow.get("objective") or "").strip()
    if objective and objective.lower() != title_text.strip().lower():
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
        elif style == "italic":
            run.italic = True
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
        elif block.kind == "code":
            paragraph = document.add_paragraph()
            run = paragraph.add_run(block.text)
            run.font.name = "Consolas"
            run.font.size = Pt(8.5)
            run.font.color.rgb = RGBColor(*_INK)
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
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "—",
    "\u2015": "--",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "-",
    "\u2026": "...",
    "\u202f": " ",
    "\u2009": " ",
    "\u200b": "",
    "\u00a0": " ",
    "\u00ad": "",
    "\ufeff": "",
    "\u2192": "->",
    "\u2190": "<-",
    "\u2260": "!=",
    "\u2264": "<=",
    "\u2265": ">=",
    "\u2212": "-",
    "\u00d7": "x",
    "\u25cf": "-",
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
    # Convert literal HTML line breaks emitted by models inside markdown table cells.
    normalised = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    pieces: list[str] = []
    for segment, style, href in inline_segments(normalised):
        escaped = (
            pdf_safe(segment)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br/>")
        )
        if style == "strong":
            pieces.append(f"<b>{escaped}</b>")
        elif style == "italic":
            pieces.append(f"<i>{escaped}</i>")
        elif style == "code":
            pieces.append(f'<font face="Courier" size="7.6">{escaped}</font>')
        elif style == "link" and href:
            safe_href = pdf_safe(href).replace("&", "&amp;").replace('"', "&quot;")
            pieces.append(f'<link href="{safe_href}">{escaped}</link>')
        else:
            pieces.append(escaped)
    return "".join(pieces)


def _auto_col_widths(headers: list[str], rows: list[list[str]]) -> list[float]:
    """Compute proportional column widths from text length so cells wrap gracefully."""
    ncols = max(1, len(headers))
    if ncols == 1:
        return [1.0]
    raw: list[float] = []
    for col in range(ncols):
        lengths = [len(plain(headers[col]))]
        for row in rows:
            cell = row[col] if col < len(row) else ""
            lengths.append(len(plain(cell)))
        lengths.sort()
        # Use 75th percentile so a single outlier does not starve sibling columns.
        p75 = lengths[int(0.75 * (len(lengths) - 1))]
        raw.append(float(max(10, min(90, p75))))
    total = sum(raw) or 1.0
    weights = [w / total for w in raw]
    floor = min(0.14, 0.8 / ncols)
    cap = 0.56
    clamped = [min(cap, max(floor, w)) for w in weights]
    clamped_total = sum(clamped) or 1.0
    return [w / clamped_total for w in clamped]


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

    ink = colors.HexColor("#181715")
    body_ink = colors.HexColor("#33302B")
    muted = colors.HexColor("#6D675E")
    hairline = colors.HexColor("#E4DFD6")
    header_bg = colors.HexColor("#F3F0EA")
    stripe_bg = colors.HexColor("#FAF9F6")
    meta_bg = colors.HexColor("#F6F4F0")
    code_bg = colors.HexColor("#F4F2EE")
    ember = colors.HexColor("#D45A33")

    base = ParagraphStyle(
        "body",
        fontName="Helvetica",
        fontSize=9.2,
        leading=13.6,
        spaceAfter=5,
        textColor=body_ink,
        alignment=TA_LEFT,
    )
    styles = {
        "h1": ParagraphStyle(
            "h1",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=23,
            textColor=ink,
            spaceAfter=5,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=12.5,
            leading=16.5,
            textColor=ink,
            spaceBefore=14,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "h3": ParagraphStyle(
            "h3",
            parent=base,
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=14,
            textColor=ink,
            spaceBefore=10,
            spaceAfter=3,
            keepWithNext=True,
        ),
        "para": base,
        "quote": ParagraphStyle(
            "quote",
            parent=base,
            fontName="Helvetica-Oblique",
            fontSize=9.2,
            leading=13.5,
            textColor=muted,
            leftIndent=8,
            spaceAfter=6,
        ),
        "meta": ParagraphStyle(
            "meta",
            parent=base,
            fontName="Courier",
            fontSize=7.4,
            leading=11,
            textColor=muted,
            spaceAfter=0,
        ),
        "bullet": ParagraphStyle("bullet", parent=base, spaceAfter=2.5),
    }
    eyebrow_style = ParagraphStyle(
        "eyebrow",
        parent=base,
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=10,
        textColor=ember,
        spaceAfter=3,
    )
    th_style = ParagraphStyle(
        "th",
        parent=base,
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=10.5,
        textColor=ink,
        spaceAfter=0,
        splitLongWords=True,
    )
    td_style = ParagraphStyle(
        "td",
        parent=base,
        fontName="Helvetica",
        fontSize=7.8,
        leading=11,
        textColor=body_ink,
        spaceAfter=0,
        splitLongWords=True,
    )
    code_style = ParagraphStyle(
        "code",
        parent=base,
        fontName="Courier",
        fontSize=7.6,
        leading=10.8,
        textColor=ink,
        spaceAfter=0,
        splitLongWords=True,
    )

    available = A4[0] - 40 * mm
    story: list[Any] = [
        HRFlowable(width="100%", color=ember, thickness=1.5, spaceAfter=8),
        Paragraph("AURON  ·  REPORT", eyebrow_style),
    ]
    for block in outline:
        if block.kind == "meta":
            card = Table(
                [[Paragraph(_pdf_markup(block.text), styles["meta"])]],
                colWidths=[available],
            )
            card.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), meta_bg),
                        ("BOX", (0, 0), (-1, -1), 0.5, hairline),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 7),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ]
                )
            )
            story.append(card)
            story.append(Spacer(1, 3))
        elif block.kind == "code":
            escaped_code = (
                pdf_safe(block.text)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace(" ", "&nbsp;")
                .replace("\n", "<br/>")
            )
            box = Table([[Paragraph(escaped_code, code_style)]], colWidths=[available])
            box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), code_bg),
                        ("LINEBEFORE", (0, 0), (0, -1), 2, ember),
                        ("BOX", (0, 0), (-1, -1), 0.4, hairline),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            story.append(box)
            story.append(Spacer(1, 7))
        elif block.kind in styles:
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
                    spaceAfter=4,
                )
            )
        elif block.kind == "rule":
            story.append(
                HRFlowable(
                    width="100%", color=hairline, thickness=0.6, spaceBefore=6, spaceAfter=6
                )
            )
        elif block.kind == "table":
            ncols = max(1, len(block.headers))
            norm_rows = [(row + [""] * ncols)[:ncols] for row in block.rows]
            # Wrap EVERY cell in a Paragraph so markup renders and text wraps inside columns.
            header_cells = [Paragraph(_pdf_markup(cell), th_style) for cell in block.headers]
            body_rows = [
                [Paragraph(_pdf_markup(cell), td_style) for cell in row]
                for row in norm_rows
            ]
            data = [header_cells] + body_rows
            weights = block.widths or _auto_col_widths(block.headers, norm_rows)
            table = Table(
                data,
                colWidths=[available * weight for weight in weights],
                repeatRows=1,
                hAlign="LEFT",
                splitByRow=1,
            )
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, stripe_bg]),
                        ("LINEABOVE", (0, 0), (-1, 0), 0.7, ink),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.7, ink),
                        ("LINEBELOW", (0, 1), (-1, -1), 0.4, hairline),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(Spacer(1, 2))
            story.append(table)
            story.append(Spacer(1, 9))
    story = story or [Paragraph("This run produced no content.", base)]

    def decorate(canvas, document) -> None:
        canvas.saveState()
        canvas.setStrokeColor(hairline)
        canvas.setLineWidth(0.5)
        canvas.line(20 * mm, 16 * mm, A4[0] - 20 * mm, 16 * mm)
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(muted)
        canvas.drawString(20 * mm, 11.5 * mm, pdf_safe(f"Auron  ·  {plain(title)}"))
        canvas.drawRightString(A4[0] - 20 * mm, 11.5 * mm, f"page {document.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=plain(title),
        author="Auron",
        subject="Workflow run export",
        creator="Auron",
    )
    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()
