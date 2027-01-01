"""In-process rate limiting (plan 11, 13.2).

Deliberately small: a single-process deployment does not need Redis for this, and the
plan defers the queue. The limiter is in-memory, so it resets on restart and does not
coordinate across workers — acceptable for v1 and documented rather than hidden.
"""

from __future__ import annotations

import time
from collections import deque

from app.core.errors import AuronError, ErrorCode


class RateLimitedError(AuronError):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(
            ErrorCode.RATE_LIMITED,
            f"Too many requests. Try again in {retry_after_s}s.",
            status_code=429,
            details={"retry_after_s": retry_after_s},
        )


class SlidingWindowLimiter:
    _PRUNE_THRESHOLD = 1024

    def __init__(self, limit: int, window_s: float = 60.0) -> None:
        self.limit = limit
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, *, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        hits = self._hits.get(key)

        if hits is not None:
            while hits and current - hits[0] >= self.window_s:
                hits.popleft()
            if hits and len(hits) >= self.limit:
                retry_after = int(self.window_s - (current - hits[0])) + 1
                raise RateLimitedError(max(retry_after, 1))
        else:
            hits = deque()
            self._hits[key] = hits

        hits.append(current)
        if len(self._hits) > self._PRUNE_THRESHOLD:
            self.prune(now=current)

    def prune(self, *, now: float | None = None) -> int:
        """Evict keys whose newest hit has aged out of the window."""
        current = time.monotonic() if now is None else now
        stale = [
            key
            for key, hits in self._hits.items()
            if not hits or current - hits[-1] >= self.window_s
        ]
        for key in stale:
            del self._hits[key]
        return len(stale)

    def reset(self) -> None:
        self._hits.clear()
