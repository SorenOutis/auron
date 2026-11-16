"""Plain-text reduction for retrieved pages (plan 13.1).

Retrieved content reaches the model as data, so it must be plain text first: script and
style blocks dropped entirely, tags removed, entities unescaped, whitespace collapsed.
This is not a sanitiser for HTML rendering — nothing in Auron renders retrieved HTML.
It exists so that markup cannot be used to hide or smuggle instructions past the
delimiter framing.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

#: Per-source character budget. One page must not be able to dominate the context
#: window or push the run over its token ceiling on its own (plan 5.7, 13.1).
DEFAULT_CONTENT_LIMIT = 4000

_DROP_TAGS = frozenset(
    {"script", "style", "noscript", "template", "svg", "iframe", "object", "embed"}
)
_BLOCK_TAGS = frozenset(
    {
        "p", "div", "br", "li", "tr", "section", "article", "header", "footer",
        "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "td", "th",
    }
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._suppressed = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_TAGS:
            self._suppressed += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_TAGS and self._suppressed:
            self._suppressed -= 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._suppressed:
            self.parts.append(data)


def strip_html(text: str) -> str:
    """Return visible text with markup, scripts, and styles removed."""
    if not text:
        return ""
    if "<" not in text and "&" not in text:
        # Already plain text; skip the parser to keep large payloads cheap.
        return _collapse(text)

    parser = _TextExtractor()
    parser.feed(text)
    parser.close()
    return _collapse("".join(parser.parts))


def _collapse(text: str) -> str:
    collapsed = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", collapsed).strip()


def truncate(text: str, limit: int = DEFAULT_CONTENT_LIMIT) -> tuple[str, bool]:
    """Cut to a character budget without splitting a word when avoidable.

    Returns the text and whether it was cut, so the caller can record truncation as
    metadata instead of silently shortening what the model saw.
    """
    if len(text) <= limit:
        return text, False
    window = text[:limit]
    boundary = window.rfind(" ")
    if boundary > limit - 200:
        window = window[:boundary]
    return window.rstrip() + " …", True
