"""Unit tests for PDF/DOCX export fixes: table wrapping, code blocks, Unicode, and subtitles."""

from __future__ import annotations

from app.services.export_document import (
    build_outline,
    draft_blocks,
    inline_segments,
    pdf_safe,
    render_pdf,
)


def test_pdf_safe_transliterates_non_breaking_hyphens_and_spaces():
    assert pdf_safe("PHP\u2011FPM/CLI\u202f8.3\u20132024") == "PHP-FPM/CLI 8.3-2024"
    assert "?" not in pdf_safe("Deep\u2011Dive \u00d7 Best\u2010Practice")


def test_inline_segments_supports_italic_bold_and_code():
    segments = inline_segments("See **bold**, *italic*, and `int` types.")
    assert ("bold", "strong", None) in segments
    assert ("italic", "italic", None) in segments
    assert ("int", "code", None) in segments


def test_draft_blocks_parses_fenced_code_blocks_without_headings():
    blocks = draft_blocks("```php\n# comment line\necho 'hi';\n```\n\nAfter.")
    assert blocks[0].kind == "code"
    assert "# comment line" in blocks[0].text
    assert blocks[1].kind == "para"


def test_build_outline_prefers_run_request_text_over_turn_1_greeting():
    outline = build_outline(
        workflow={"title": "Run a deep research about php", "objective": "hello"},
        run={
            "request_text": "Compare PHP 8.3 and Python 3.12",
            "status": "completed",
            "run_number": 2,
            "final_output": "Short body.",
        },
        steps=[],
        sources=[],
    )
    quotes = [b.text for b in outline if b.kind == "quote"]
    assert "Compare PHP 8.3 and Python 3.12" in quotes
    assert "hello" not in quotes


def test_render_pdf_handles_wide_tables_markup_and_code_blocks():
    md = (
        "# PHP Deep\u2011Dive\n\n"
        "*(All details reflect PHP 8.3.)*\n\n"
        "| Feature | Example | Description | Trade\u2011offs |\n"
        "| --- | --- | --- | --- |\n"
        "| **Typed scalars** | `int`, `string` | Enforce runtime & static contracts. "
        "Long sentence that must wrap cleanly inside column bounds. | Coercion unless strict. |\n"
        "| **Union & intersection** | `Foo\\|Bar` | Express richer types cleanly. "
        "| Slightly verbose. |\n\n"
        "```php\n<?php\ndeclare(strict_types=1);\necho 'hello';\n```\n"
    )
    outline = build_outline(
        workflow={"title": "Run a deep research about php programming", "objective": "hello"},
        run={
            "request_text": "Run a deep research about php programming",
            "status": "completed",
            "run_number": 2,
            "final_output": md,
        },
        steps=[],
        sources=[],
    )
    pdf_bytes = render_pdf(outline, title="PHP Deep Dive")
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1500
