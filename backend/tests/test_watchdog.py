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


async def test_fail_stale_runs_batches_queries_and_stages_before_commit(monkeypatch):
    import uuid
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from app.workflows.states import RunStatus

    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    old = now - timedelta(hours=2)

    wf1_id, wf2_id = uuid.uuid4(), uuid.uuid4()
    run1_id, run2_id = uuid.uuid4(), uuid.uuid4()

    runs = [
        SimpleNamespace(
            id=run1_id,
            workflow_id=wf1_id,
            status=RunStatus.RESEARCHING.value,
            started_at=old,
            created_at=old,
            error_code=None,
            error_message=None,
            completed_at=None,
            checkpoint_json=None,
        ),
        SimpleNamespace(
            id=run2_id,
            workflow_id=wf2_id,
            status=RunStatus.WRITING.value,
            started_at=old,
            created_at=old,
            error_code=None,
            error_message=None,
            completed_at=None,
            checkpoint_json=None,
        ),
    ]
    workflows = [
        SimpleNamespace(id=wf1_id, status=RunStatus.RESEARCHING.value),
        SimpleNamespace(id=wf2_id, status=RunStatus.WRITING.value),
    ]

    order: list[str] = []

    class FakeResult:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return SimpleNamespace(all=lambda: self._rows)

        def all(self):
            return self._rows

    class FakeSession:
        def __init__(self):
            self.queries = 0

        async def execute(self, statement):
            self.queries += 1
            if self.queries == 1:
                return FakeResult(runs)
            if self.queries in (2, 3):
                return FakeResult([])
            return FakeResult(workflows)

        async def commit(self):
            order.append("commit")

    class FakeRecorder:
        def __init__(self, session, run_id):
            self.run_id = run_id

        async def stage(self, event_type, **kwargs):
            order.append(f"stage:{self.run_id}")
            return SimpleNamespace(id=self.run_id)

        def publish(self, event):
            order.append(f"publish:{event.id}")

    monkeypatch.setattr(watchdog, "EventRecorder", FakeRecorder)

    session = FakeSession()
    touched = await watchdog.fail_stale_runs(session, stale_after_seconds=1800, now=now)

    assert touched == [run1_id, run2_id]
    # 1 candidate runs + 2 batched activity queries + 1 batched workflow query = 4 total
    assert session.queries == 4
    assert all(r.status == RunStatus.FAILED.value for r in runs)
    assert all(w.status == RunStatus.FAILED.value for w in workflows)
    assert order == [
        f"stage:{run1_id}",
        f"stage:{run2_id}",
        "commit",
        f"publish:{run1_id}",
        f"publish:{run2_id}",
    ]
