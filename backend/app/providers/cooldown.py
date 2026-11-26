"""Which provider endpoints just failed, and for how long to stay away (plan 6.3).

A gateway pool that returned 502 for the primary ten seconds ago will very likely do it
again for the fallback, because both rows point at the same pool. Retrying it costs an
attempt, a fallback slot, and the wallclock of two HTTP round trips to learn a fact the
last step already established.

This is a memory with a short expiry, not state: nothing is persisted, nothing is migrated,
and losing it on restart costs nothing. It is deliberately keyed by *host* rather than by
provider row, so two configured providers behind one aggregator share one verdict. They are
one route wearing two names.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from urllib.parse import urlparse

from app.providers.base import ErrorClass

#: How long a failure keeps a host out of rotation. A rate limit usually clears in seconds
#: and a burned quota usually needs minutes, so the classes are not treated alike. Classes
#: absent from this map are not host failures at all: `auth` and `invalid_config` wait on a
#: person, `prompt_too_long` is about one prompt, `content_filter` and `schema_validation`
#: are about one reply.
_COOLDOWN_SECONDS: dict[ErrorClass, float] = {
    ErrorClass.RATE_LIMIT: 60.0,
    ErrorClass.UNKNOWN: 90.0,
    ErrorClass.CONNECTION: 120.0,
    ErrorClass.QUOTA: 600.0,
}


_DEFAULT_PORTS = {"http": 80, "https": 443}


def cooldown_seconds(error_class: ErrorClass) -> float | None:
    """How long `error_class` should sideline a host, or `None` if it should not."""
    return _COOLDOWN_SECONDS.get(error_class)


def host_of(base_url: str | None) -> str | None:
    """The identity two providers share when they sit behind the same endpoint.

    `https://Gateway.Example/v1` and `https://gateway.example:443/v1` are one host. The
    path is ignored because an aggregator picks its upstream per request, so it says
    nothing about what will answer next.
    """
    if not base_url:
        return None
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    port = parsed.port
    if port == _DEFAULT_PORTS.get((parsed.scheme or "").lower()):
        port = None
    return f"{host}:{port}" if port else host


class ProviderCooldown:
    """Hosts that failed recently, with the class that sidelined them.

    One event loop, no locking: the resolver touches this from the run task, and a stale
    read costs at most one extra HTTP call.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._until: dict[str, float] = {}
        self._because: dict[str, ErrorClass] = {}

    def record(self, host: str, error_class: ErrorClass) -> float | None:
        """Sideline `host` if the class justifies it. Returns the seconds applied, if any."""
        seconds = cooldown_seconds(error_class)
        if seconds is None:
            return None
        self._until[host] = self._clock() + seconds
        self._because[host] = error_class
        return seconds

    def remaining(self, host: str | None) -> float:
        """Seconds left for `host`; 0.0 when it is free. Expired entries are dropped."""
        if host is None:
            return 0.0
        until = self._until.get(host)
        if until is None:
            return 0.0
        left = until - self._clock()
        if left <= 0:
            self.forget(host)
            return 0.0
        return left

    def reason(self, host: str | None) -> ErrorClass | None:
        """The class that sidelined `host`, or `None` if it is free to try."""
        if self.remaining(host) <= 0.0:
            return None
        return self._because.get(host)

    def forget(self, host: str | None) -> None:
        """Let `host` back in, because it just answered."""
        if host is None:
            return
        self._until.pop(host, None)
        self._because.pop(host, None)

    def clear(self) -> None:
        self._until.clear()
        self._because.clear()


#: What this worker knows right now. Shared on purpose: the second step of a run benefits
#: from what the first step learned, and so does the next run.
COOLDOWNS = ProviderCooldown()