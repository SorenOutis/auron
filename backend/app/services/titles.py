"""Smart sidebar title generation (ported from LSI's SmartChatTitleGenerator).

Replaces trivial placeholder greetings ("hello", "hi", "thanks") once the user sends
their first substantive follow-up, keeping the conversation sidebar readable.
"""

from __future__ import annotations

import re

_PLACEHOLDER_TITLES = frozenset(
    {
        "",
        "new chat",
        "quick greeting",
        "hello",
        "hi",
        "hey",
        "good morning",
        "good afternoon",
        "good evening",
        "thanks",
        "thank you",
        "thx",
        "ok",
        "okay",
        "yo",
        "test",
        "hola",
        "sup",
        "bye",
        "goodbye",
    }
)

_PREAMBLE_PATTERNS = (
    re.compile(r"^(?:hey|hi|hello)\s+auron[,:\s-]*", re.I),
    re.compile(r"^auron[,:\s-]+", re.I),
    re.compile(r"^(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:help\s+me\s+)?", re.I),
    re.compile(r"^(?:please\s+)?help\s+me\s+(?:to\s+)?", re.I),
    re.compile(r"^i\s+(?:want|need|would\s+like)\s+to\s+", re.I),
    re.compile(r"^please\s+", re.I),
    re.compile(r"^(?:give\s+me|show\s+me|list\s+all|list)\s+", re.I),
)

_ACRONYMS = {
    "ai": "AI",
    "api": "API",
    "cli": "CLI",
    "csv": "CSV",
    "db": "DB",
    "html": "HTML",
    "http": "HTTP",
    "json": "JSON",
    "llm": "LLM",
    "pdf": "PDF",
    "prd": "PRD",
    "saas": "SaaS",
    "sql": "SQL",
    "sse": "SSE",
    "ts": "TS",
    "ui": "UI",
    "url": "URL",
    "ux": "UX",
}


def is_placeholder_title(title: str | None) -> bool:
    normalized = (title or "").strip().lower().strip(" \t\n\r.!?")
    return normalized in _PLACEHOLDER_TITLES


def smart_title(message: str, *, max_len: int = 68) -> str:
    clean = message.strip()
    if is_placeholder_title(clean):
        return "Quick Greeting"

    # Strip leading slash skill token if present (e.g. "/briefing compare...")
    clean = re.sub(r"^/[a-z0-9_-]+\s+", "", clean, flags=re.I)

    stripped_any = False
    for pattern in _PREAMBLE_PATTERNS:
        updated = pattern.sub("", clean).strip()
        if updated and updated != clean:
            clean = updated
            stripped_any = True

    clean = re.sub(r"\s+", " ", clean)
    clean = clean.strip(" \t\n\r\"'?!." if stripped_any else " \t\n\r\"'.")
    if not clean:
        return "Quick Greeting"

    words: list[str] = []
    for idx, word in enumerate(clean.split(" ")):
        key = word.lower().strip(".,:;!?()[]{}")
        if key in _ACRONYMS:
            words.append(re.sub(re.escape(key), _ACRONYMS[key], word, flags=re.I))
        elif idx == 0 and word:
            words.append(word[0].upper() + word[1:])
        else:
            words.append(word)
    result = " ".join(words)
    if len(result) <= max_len:
        return result
    truncated = result[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (truncated or result[:max_len].rstrip()) + "…"
