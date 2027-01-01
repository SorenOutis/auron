"""Rate-limit parsing, retry delay computation, and proactive TPM/RPM pacing.

Providers such as Groq report remaining quotas and reset durations on both 200 OK
and 429 responses using Go-style durations (``"1m12.5s"``, ``"450ms"``) or plain
seconds (``"4.2"``). Keeping the parser and in-memory pacer in one small module
lets both the HTTP provider and the retry loops honor those signals consistently.
"""

from __future__ import annotations

import math
import random
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.providers.base import Message, ProviderError

MAX_RETRY_WAIT_S = 30.0
MAX_PACING_WAIT_S = 15.0
_MAX_BUCKETS = 128

_UNIT_SECONDS: dict[str, float] = {
    "h": 3600.0,
    "m": 60.0,
    "s": 1.0,
    "ms": 0.001,
    "us": 1e-6,
    "µs": 1e-6,
}

_DURATION_PART_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)(ms|us|µs|h|m|s)")
_BODY_RETRY_RE = re.compile(
    r"try again in\s+"
    r"([0-9]+(?:\.[0-9]+)?(?:ms|us|µs|h|m|s)(?:[0-9]+(?:\.[0-9]+)?(?:ms|us|µs|m|s))*)",
    re.IGNORECASE,
)


def parse_duration_seconds(raw: str | None) -> float | None:
    """Parse plain seconds (``"4.2"``) or Go-style durations (``"1m12.5s"``, ``"450ms"``)."""
    if not raw:
        return None
    text = raw.strip().lower()
    if not text:
        return None

    try:
        value = float(text)
    except ValueError:
        pass
    else:
        if math.isfinite(value) and value >= 0:
            return value
        return None

    total = 0.0
    pos = 0
    for match in _DURATION_PART_RE.finditer(text):
        if match.start() != pos:
            return None
        amount = float(match.group(1))
        unit = match.group(2)
        total += amount * _UNIT_SECONDS[unit]
        pos = match.end()

    if pos != len(text) or pos == 0:
        return None
    if math.isfinite(total) and total >= 0:
        return total
    return None


def _lower_headers(headers: Mapping[str, str] | None) -> dict[str, str]:
    if not headers:
        return {}
    return {str(k).lower(): str(v) for k, v in headers.items()}


def parse_retry_delay(headers: Mapping[str, str] | None, body: str = "") -> float | None:
    """Extract a retry delay in seconds from response headers or an error body."""
    lowered = _lower_headers(headers)

    retry_after = parse_duration_seconds(lowered.get("retry-after"))
    if retry_after is not None and retry_after > 0:
        return retry_after

    reset_candidates: list[float] = []
    for name in ("x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        parsed = parse_duration_seconds(lowered.get(name))
        if parsed is not None and parsed > 0:
            reset_candidates.append(parsed)
    if reset_candidates:
        return max(reset_candidates)

    if body:
        match = _BODY_RETRY_RE.search(body)
        if match:
            parsed = parse_duration_seconds(match.group(1))
            if parsed is not None and parsed > 0:
                return parsed

    return None


def estimate_messages_tokens(messages: Sequence[Message]) -> int:
    """Fast heuristic prompt token estimate for proactive TPM pacing."""
    chars = sum(len(str(m.get("content", ""))) for m in messages)
    return max(64, chars // 4 + 32)


@dataclass
class _BucketState:
    remaining_tokens: int | None = None
    tokens_reset_at: float | None = None
    remaining_requests: int | None = None
    requests_reset_at: float | None = None


def _parse_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


class RateLimitPacer:
    """Lightweight in-memory TPM/RPM pacer keyed by ``(base_url, model_name)``."""

    def __init__(self, max_buckets: int = _MAX_BUCKETS) -> None:
        self._max_buckets = max_buckets
        self._buckets: dict[tuple[str, str], _BucketState] = {}

    def record_headers(
        self,
        key: tuple[str, str],
        headers: Mapping[str, str] | None,
        *,
        now: float | None = None,
    ) -> None:
        lowered = _lower_headers(headers)
        rem_tokens = _parse_int(lowered.get("x-ratelimit-remaining-tokens"))
        reset_tokens = parse_duration_seconds(lowered.get("x-ratelimit-reset-tokens"))
        rem_requests = _parse_int(lowered.get("x-ratelimit-remaining-requests"))
        reset_requests = parse_duration_seconds(lowered.get("x-ratelimit-reset-requests"))

        if (
            rem_tokens is None
            and reset_tokens is None
            and rem_requests is None
            and reset_requests is None
        ):
            return

        current = time.monotonic() if now is None else now
        state = self._buckets.get(key)
        if state is None:
            if len(self._buckets) >= self._max_buckets:
                oldest = next(iter(self._buckets))
                del self._buckets[oldest]
            state = _BucketState()
            self._buckets[key] = state

        if rem_tokens is not None:
            state.remaining_tokens = rem_tokens
        if reset_tokens is not None:
            state.tokens_reset_at = current + reset_tokens
        if rem_requests is not None:
            state.remaining_requests = rem_requests
        if reset_requests is not None:
            state.requests_reset_at = current + reset_requests

    def delay_before_call(
        self,
        key: tuple[str, str],
        estimated_tokens: int,
        *,
        now: float | None = None,
    ) -> float:
        state = self._buckets.get(key)
        if state is None:
            return 0.0

        current = time.monotonic() if now is None else now
        waits: list[float] = []

        if (
            state.remaining_requests is not None
            and state.remaining_requests <= 0
            and state.requests_reset_at is not None
            and state.requests_reset_at > current
        ):
            waits.append(state.requests_reset_at - current)

        if (
            state.remaining_tokens is not None
            and state.remaining_tokens < estimated_tokens
            and state.tokens_reset_at is not None
            and state.tokens_reset_at > current
        ):
            waits.append(state.tokens_reset_at - current)

        if not waits:
            return 0.0
        return min(max(waits) + 0.15, MAX_PACING_WAIT_S)

    def clear(self) -> None:
        self._buckets.clear()


default_pacer = RateLimitPacer()


def compute_retry_delay(
    exc: ProviderError,
    attempt_index: int,
    *,
    base_backoff: float = 0.25,
    max_wait: float = MAX_RETRY_WAIT_S,
    jitter: float | None = None,
) -> float:
    """Compute a capped retry wait honoring ``exc.retry_after_s`` when present."""
    if exc.retry_after_s is not None and exc.retry_after_s > 0:
        extra = random.uniform(0.1, 0.4) if jitter is None else jitter
        return min(exc.retry_after_s + extra, max_wait)
    return min(base_backoff * (2**attempt_index), max_wait)
