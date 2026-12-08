"""The watchdog loop itself, without a database.

The sweep's database behaviour belongs to the integration suite. What is pinned down here
is the loop: one failed pass must not end it, and shutting the app down must stop it
without noise. A watchdog that dies quietly is worse than none, because its absence looks
exactly like a healthy system.
"""

from __future__ import annotations

import asyncio

import pytest

from app.core.settings import Settings
from app.services import watchdog


async def _run_until(condition, monkeypatch, sweep) -> None:
    monkeypatch.setattr(watchdog, "sweep_once", sweep)
    monkeypatch.setattr(watchdog, "SWEEP_INTERVAL_SECONDS", 0.001)
    task = asyncio.create_task(watchdog.run_watchdog(Settings(_env_file=None)))
    try:
        for _ in range(400):
            if condition():
                break
            await asyncio.sleep(0.005)
        assert condition()
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_a_sweep_opens_its_own_session(monkeypatch):
    """The loop outlives any request, so it must not borrow one's session."""
    seen = {}

    class FakeSession:
        async def __aenter__(self):
            return "the session"

        async def __aexit__(self, *exc):
            return False

    class FakeMaker:
        def __call__(self):
            return FakeSession()

    async def fake_fail(session, *, stale_after_seconds):
        seen["session"] = session
        seen["stale_after_seconds"] = stale_after_seconds
        return []

    monkeypatch.setattr(watchdog, "get_sessionmaker", lambda: FakeMaker())
    monkeypatch.setattr(watchdog, "fail_stale_runs", fake_fail)

    settings = Settings(_env_file=None, auron_run_stall_seconds=60)
    assert await watchdog.sweep_once(settings) == []
    assert seen == {"session": "the session", "stale_after_seconds": 60}


async def test_a_failed_sweep_does_not_stop_the_watchdog(monkeypatch):
    passes = 0

    async def failing(settings):
        nonlocal passes
        passes += 1
        raise RuntimeError("the database went away")

    await _run_until(lambda: passes >= 3, monkeypatch, failing)


async def test_the_watchdog_keeps_sweeping_until_cancelled(monkeypatch):
    passes = 0

    async def clean(settings):
        nonlocal passes
        passes += 1
        return []

    await _run_until(lambda: passes >= 3, monkeypatch, clean)
