"""Secret redaction (plan 6.4).

Every log line and every metadata_json write goes through this module. Redaction is
centralised here rather than at each call site, because a per-call-site rule is a rule
that gets forgotten exactly once and then leaks a key into a workflow history table.

Matching is on key structure, not substrings. A substring rule turns ``tokens_out``
and ``max_tokens`` into redacted fields, which silently destroys the usage and budget
data the provider layer exists to record.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "***REDACTED***"

#: Keys that look sensitive but carry measurements or identifiers we must keep.
NON_SECRET_KEYS = frozenset(
    {
        "tokens",
        "tokens_in",
        "tokens_out",
        "token_count",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "max_tokens",
        "max_tokens_per_call",
        "max_tokens_per_workflow",
        "num_predict",
        "step_key",
        "cache_key",
        "idempotency_key",
        "public_key",
    }
)

#: Whole-key matches.
SENSITIVE_EXACT = frozenset(
    {
        "key",
        "api_key",
        "apikey",
        "token",
        "secret",
        "password",
        "authorization",
        "credentials",
        "cookie",
        "bearer",
    }
)

#: Suffix matches, applied after normalising separators to underscores.
SENSITIVE_SUFFIXES: tuple[str, ...] = (
    "_api_key",
    "_apikey",
    "_secret",
    "_password",
    "_token",
    "_credential",
    "_credentials",
    "_authorization",
    "_cookie",
)

# Anything that looks like a bearer token or a well-known API key prefix.
_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9._\-]{12,}"),
    re.compile(r"\btvly-[A-Za-z0-9._\-]{12,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"),
)


def _normalise(key: str) -> str:
    return re.sub(r"[\s.\-]+", "_", key.strip().lower())


def is_sensitive_key(key: str) -> bool:
    lowered = _normalise(key)
    if lowered in NON_SECRET_KEYS:
        return False
    if lowered in SENSITIVE_EXACT:
        return True
    return any(lowered.endswith(suffix) for suffix in SENSITIVE_SUFFIXES)


def redact(value: Any) -> Any:
    """Return a copy of ``value`` with sensitive values replaced.

    Walks dicts, lists/tuples/sets, and replaces bearer-style tokens inside strings.
    """
    if isinstance(value, dict):
        return {
            key: REDACTED if is_sensitive_key(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, set):
        return {redact(item) for item in value}
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_text(text: str) -> str:
    for pattern in _TEXT_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def mask_secret(secret: str | None, *, keep_last: int = 4) -> str | None:
    """Return a display-safe form of a credential: ``sk-...4f2a``.

    Short values are fully masked rather than partially revealed, since a four
    character suffix of an eight character secret is half the secret.
    """
    if secret is None:
        return None
    if len(secret) <= keep_last * 2:
        return REDACTED
    return f"***...{secret[-keep_last:]}"
