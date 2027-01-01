"""Rate limiter behaviour (plan 11, 13.2)."""

from __future__ import annotations

import pytest

from app.core.ratelimit import RateLimitedError, SlidingWindowLimiter


def test_allows_requests_up_to_the_limit():
    limiter = SlidingWindowLimiter(limit=3, window_s=60)

    for _ in range(3):
        limiter.check("user-1")


def test_blocks_the_request_after_the_limit():
    limiter = SlidingWindowLimiter(limit=2, window_s=60)
    limiter.check("user-1")
    limiter.check("user-1")

    with pytest.raises(RateLimitedError) as excinfo:
        limiter.check("user-1")

    assert excinfo.value.status_code == 429
    assert excinfo.value.error_code.value == "rate_limited"
    assert excinfo.value.details["retry_after_s"] >= 1


def test_the_window_slides():
    limiter = SlidingWindowLimiter(limit=1, window_s=60)
    limiter.check("user-1", now=1000.0)

    with pytest.raises(RateLimitedError):
        limiter.check("user-1", now=1030.0)

    # 61 seconds later the original hit has aged out.
    limiter.check("user-1", now=1061.0)


def test_keys_are_independent():
    limiter = SlidingWindowLimiter(limit=1, window_s=60)
    limiter.check("user-1")

    limiter.check("user-2")


def test_reset_clears_history():
    limiter = SlidingWindowLimiter(limit=1, window_s=60)
    limiter.check("user-1")

    limiter.reset()

    limiter.check("user-1")


def test_prune_removes_expired_keys_and_keeps_active_ones():
    limiter = SlidingWindowLimiter(limit=2, window_s=60)
    limiter.check("old", now=1000.0)
    limiter.check("fresh", now=1050.0)

    removed = limiter.prune(now=1061.0)

    assert removed == 1
    assert "old" not in limiter._hits
    assert "fresh" in limiter._hits


def test_auto_prunes_when_exceeding_threshold():
    limiter = SlidingWindowLimiter(limit=2, window_s=60)
    for i in range(limiter._PRUNE_THRESHOLD):
        limiter.check(f"old-{i}", now=1000.0)

    limiter.check("trigger", now=1061.0)

    assert list(limiter._hits.keys()) == ["trigger"]
