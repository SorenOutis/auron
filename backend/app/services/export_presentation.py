"""PowerPoint export of a finished run.

A deck is not a document with bigger type. It is the same material read aloud: one idea
per slide, short lines, and the evidence available without turning the presentation into
the full record. The deck is built from the same outline as Word and PDF, so a section
cannot disappear between formats; only the amount of detail shown changes.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Emu, Inches, Pt

from app.services.export_document import Block, build_outline, plain

_INK = RGBColor(0x1D, 0x1B, 0x18)
_BONE = RGBColor(0xF7, 0xF4, 0xEF)
_MUTED = RGBColor(0x6B, 0x65, 0x5C)
_SOFT = RGBColor(0xB9, 0xB1, 0xA5)
_EMBER = RGBColor(0xC4, 0x57, 0x38)
_HAIRLINE = RGBColor(0xD6, 0xD1, 0xC7)

_SLIDE_W = Inches(13.333)
_SLIDE_H = Inches(7.5)
_FONT = "Aptos"


def _background(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _textbox(slide, *, left, top, width, height):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.TOP
    return frame


def _paragraph(
    frame, text: str, *, size: int, color: RGBColor, bold: bool = False, space: int = 8
):
    first = frame.paragraphs[0]
    paragraph = first if len(frame.paragraphs) == 1 and first.text == "" else frame.add_paragraph()
    paragraph.text = text
    paragraph.space_after = Pt(space)
    for run in paragraph.runs:
        run.font.name = _FONT
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.font.bold = bold
    return paragraph


def _bullet(frame, text: str, *, size: int = 16, color: RGBColor = _INK) -> None:
    paragraph = frame.add_paragraph()
    paragraph.text = text
    paragraph.level = 0
    paragraph.space_after = Pt(7)
    paragraph.font.name = _FONT
    paragraph.font.size = Pt(size)
    paragraph.font.color.rgb = color
    # python-pptx has no public bullet API; a hanging indent with a literal marker is
    # honest and survives every PowerPoint-compatible reader.
    paragraph.text = f"•  {text}"
    run = paragraph.runs[0]
    run.font.name = _FONT
    run.font.size = Pt(size)
    run.font.color.rgb = color


def _eyebrow(slide, text: str, *, color: RGBColor = _MUTED) -> None:
    frame = _textbox(
        slide,
        left=Inches(0.72),
        top=Inches(0.42),
        width=Inches(11.9),
        height=Inches(0.28),
    )
    _paragraph(frame, text.upper(), size=9, color=color, bold=True, space=0)


def _footer(slide, text: str, *, color: RGBColor = _MUTED) -> None:
    frame = _textbox(
        slide,
        left=Inches(0.72),
        top=Inches(7.08),
        width=Inches(11.9),
        height=Inches(0.24),
    )
    _paragraph(frame, text, size=8, color=color, space=0)


_RULE_TOP = Inches(0.78)
_RULE_LEFT = Inches(0.72)
_RULE_WIDTH = Inches(11.9)


def _rule(slide, *, top=_RULE_TOP, left=_RULE_LEFT, width=_RULE_WIDTH, color=_HAIRLINE):
    shape = slide.shapes.add_shape(1, left, top, width, Emu(9525))
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()


def _title_slide(prs, *, block: Block, objective: str, meta: str, run: dict[str, Any]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _background(slide, _INK)

    eyebrow = _textbox(
        slide,
        left=Inches(0.72),
        top=Inches(0.6),
        width=Inches(11.9),
        height=Inches(0.3),
    )
    _paragraph(
        eyebrow,
        f"AURON  ·  RUN {run.get('run_number', 1)}",
        size=9,
        color=_EMBER,
        bold=True,
        space=0,
    )

    title = _textbox(
        slide,
        left=Inches(0.72),
        top=Inches(1.45),
        width=Inches(11.2),
        height=Inches(2.25),
    )
    _paragraph(title, plain(block.text), size=40, color=_BONE, bold=True, space=0)

    if objective:
        _rule(slide, top=Inches(3.95), width=Inches(2.2), color=_EMBER)
        subtitle = _textbox(
            slide,
            left=Inches(0.72),
            top=Inches(4.22),
            width=Inches(9.6),
            height=Inches(1.1),
        )
        _paragraph(subtitle, objective, size=17, color=_SOFT, space=0)

    if meta:
        note = _textbox(
            slide,
            left=Inches(0.72),
            top=Inches(6.7),
            width=Inches(11.9),
            height=Inches(0.3),
        )
        _paragraph(note, meta, size=9, color=_SOFT, space=0)


def _content_slide(prs, *, title: str, run: dict[str, Any]) -> tuple[Any, Any]:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _background(slide, _BONE)
    _eyebrow(slide, f"Auron  ·  run {run.get('run_number', 1)}")
    _rule(slide)

    heading = _textbox(
        slide,
        left=Inches(0.72),
        top=Inches(1.02),
        width=Inches(11.9),
        height=Inches(0.9),
    )
    readable = title if len(title) <= 90 else f"{title[:87]}…"
    _paragraph(heading, readable, size=28, color=_INK, bold=True, space=0)

    body = _textbox(
        slide,
        left=Inches(0.72),
        top=Inches(2.05),
        width=Inches(11.7),
        height=Inches(4.7),
    )
    return slide, body


def _table_lines(block: Block, *, limit: int = 5) -> list[str]:
    lines = []
    for row in block.rows[:limit]:
        cells = [value for value in row if value]
        if cells:
            lines.append("  ·  ".join(cells))
    if len(block.rows) > limit:
        lines.append(f"+ {len(block.rows) - limit} more in the exported record")
    return lines


def _section_slides(prs, *, title: str, blocks: list[Block], run: dict[str, Any]) -> None:
    slide, body = _content_slide(prs, title=title, run=run)
    used = 0

    def next_slide() -> None:
        nonlocal slide, body, used
        slide, body = _content_slide(prs, title=f"{title} (continued)", run=run)
        used = 0

    for block in blocks:
        if block.kind == "rule":
            continue
        if block.kind == "table":
            lines = _table_lines(block)
            if used + len(lines) > 8:
                next_slide()
            for line in lines:
                _bullet(body, line, size=12)
                used += 1
            continue
        if block.kind in ("bullets", "numbers"):
            items = block.items
            if used + len(items) > 8:
                next_slide()
            for item in items:
                _bullet(body, plain(item), size=15)
                used += 1
            continue

        text = plain(block.text).strip()
        if text == "":
            continue
        if block.kind == "meta":
            if used + 1 > 9:
                next_slide()
            _paragraph(body, text, size=10, color=_MUTED, space=7)
            used += 1
            continue
        # A paragraph is allowed to wrap; a deck with 40 lines is not. Long prose is
        # broken into readable chunks rather than shrunk until nobody can read it.
        chunks = [text[i : i + 420] for i in range(0, len(text), 420)]
        for chunk in chunks:
            if used >= 7:
                next_slide()
            _paragraph(body, chunk, size=16, color=_INK, space=9)
            used += 2

    _footer(slide, "Auron · generated from the run record")


def render_pptx(
    *,
    workflow: dict[str, Any],
    run: dict[str, Any],
    steps: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    findings: list[dict[str, Any]] | None = None,
    reviews: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> bytes:
    outline = build_outline(
        workflow=workflow,
        run=run,
        steps=steps,
        sources=sources,
        findings=findings,
        reviews=reviews,
        approvals=approvals,
    )

    prs = Presentation()
    prs.slide_width = _SLIDE_W
    prs.slide_height = _SLIDE_H

    title_block = next((block for block in outline if block.kind == "h1"), Block("h1", "Run"))
    objective = next((block.text for block in outline if block.kind == "quote"), "")
    meta = next((block.text for block in outline if block.kind == "meta"), "")

    _title_slide(prs, block=title_block, objective=plain(objective), meta=plain(meta), run=run)

    # The deck is the deliverable and its evidence, not an appendix. Steps, budgets and
    # review history stay in the full record; a slide nobody presents is noise.
    skip_sections = {"Steps", "Budgets", "Review history", "Human approval"}
    sections: list[tuple[str, list[Block]]] = []
    current: tuple[str, list[Block]] | None = None
    for block in outline:
        if block.kind == "h2":
            if current is not None and current[0] not in skip_sections:
                sections.append(current)
            current = (plain(block.text), [])
        elif current is not None and current[0] not in skip_sections:
            current[1].append(block)
    if current is not None and current[0] not in skip_sections:
        sections.append(current)

    for title, blocks in sections:
        if not blocks:
            continue
        _section_slides(prs, title=title, blocks=blocks, run=run)

    prs.core_properties.title = plain(str(workflow.get("title") or "Auron run"))
    prs.core_properties.author = "Auron"
    prs.core_properties.comments = "Exported from Auron, a multi-agent workflow platform."
    prs.core_properties.created = datetime.now(UTC)

    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()
