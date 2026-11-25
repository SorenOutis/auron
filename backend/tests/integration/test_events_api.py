"""Live monitoring against a real PostgreSQL: events, SSE, export, history (plan 14.3/14.4).

The two paths that matter most here are the ones a browser cannot verify:

- **Replay.** Reconnect is `id > Last-Event-ID`, so a test has to prove that asking twice
  does not repeat events, and that asking from the middle returns exactly the tail.
- **The live tail.** A run that has already finished only ever exercises replay, so the
  "while it is running" test blocks the provider on a gate and opens the stream first.

Frames are read incrementally from a streaming response, which is why the reader below
exists instead of `response.text`.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable

import pytest
from sqlalchemy import delete
from workflow_stack import (
    PLAN_JSON,
    RESEARCH_JSON,
    WRITER_JSON,
    GatedProvider,
    Stack,
    create_workflow,
    stack_lifecycle,
    start_run,
    wait_for_terminal,
)

from app.api.routes.runs import _event_stream
from app.core.security import hash_password
from app.db.models import User
from app.providers.fake import FakeProvider

pytestmark = pytest.mark.integration


class SSEReader:
    """Reads one SSE frame at a time from a streaming response.

    `aiter_lines` is a single iterator, so it is created once and advanced frame by
    frame; a fresh iterator per call would drop buffered bytes.
    """

    def __init__(self, response) -> None:
        self._lines = response.aiter_lines()

    async def next_frame(self, wait_s: float = 15.0) -> dict | None:
        frame: dict[str, str] = {}
        while True:
            try:
                line = await asyncio.wait_for(self._lines.__anext__(), wait_s)
            except StopAsyncIteration:
                return None
            if line.startswith(":"):
                # Comment frame: the heartbeat that keeps proxies from timing out.
                return {"comment": line}
            if line == "":
                if not frame:
                    continue
                return frame
            if line.startswith("id: "):
                frame["id"] = line[4:]
            elif line.startswith("event: "):
                frame["event"] = line[7:]
            elif line.startswith("data: "):
                frame["data"] = line[6:]
            elif line.startswith("retry: "):
                frame["retry"] = line[7:]
            # Unknown fields are ignored by the SSE spec, so they are ignored here.

    async def until(self, predicate: Callable[[dict], bool], limit: int = 200) -> list[dict]:
        frames: list[dict] = []
        for _ in range(limit):
            frame = await self.next_frame()
            if frame is None:
                return frames
            frames.append(frame)
            if predicate(frame):
                return frames
        raise AssertionError(f"no matching frame within {limit} frames")


def _payload(frame: dict) -> dict:
    return json.loads(frame["data"])


async def _wait_until_blocked(providers: list[FakeProvider], budget_s: float = 10.0):
    """Wait for the run's provider to exist *and* be blocked inside `complete()`.

    `start_run` returns before the background task has built anything, so indexing
    `providers[0]` immediately is a race the test would lose intermittently.
    """
    deadline = asyncio.get_running_loop().time() + budget_s
    while asyncio.get_running_loop().time() < deadline:
        if providers:
            await asyncio.wait_for(providers[0].entered.wait(), timeout=budget_s)
            return providers[0]
        await asyncio.sleep(0.01)
    raise AssertionError("the run never reached a provider call")


@pytest.fixture
async def gated() -> AsyncIterator[tuple[Stack, asyncio.Event, list[FakeProvider]]]:
    """A stack whose provider blocks inside `complete()` until the gate is opened.

    The provider list is exposed so the test can wait for the block and then release it,
    which is what makes "the run is genuinely mid-flight" true rather than assumed.
    """
    gate = asyncio.Event()
    built: list[FakeProvider] = []

    def factory(config, _settings):
        provider = GatedProvider(
            config_id=config.id,
            provider_type="openai" if config.provider_type == "openai" else "ollama",
            model_name=config.model_name,
            responses=[PLAN_JSON, RESEARCH_JSON, WRITER_JSON],
            gate=gate,
        )
        built.append(provider)
        return provider

    async with stack_lifecycle(provider_factory=factory) as stack:
        yield stack, gate, built


# --- the event log --------------------------------------------------------


async def test_a_completed_run_records_an_ordered_event_log(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        started = await start_run(client, workflow["id"])
        run_id = started.json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        response = await client.get(f"/api/runs/{run_id}/events/replay")
        assert response.status_code == 200, response.text
        events = response.json()

    # The replay payload uses the same field names as the SSE frame (`type`/`data`),
    # so a client needs one adapter rather than two.
    assert set(events[0]) == {"id", "type", "message", "step_id", "created_at", "data"}

    types = [event["type"] for event in events]
    ids = [event["id"] for event in events]

    # Ids are the SSE cursor, so they must strictly increase.
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)

    assert types[0] == "run.started"
    assert types[-1] == "run.completed"
    for expected in (
        "plan.created",
        "step.started",
        "step.completed",
        "tool.called",
    ):
        assert expected in types, types

    # Every step announces itself and reports the model that answered it: that
    # attribution is the whole reason the event exists.
    completed = [event for event in events if event["type"] == "step.completed"]
    # Step keys carry their revision ("writer.r0"), so compare on the stem.
    assert {event["data"]["step_key"].split(".")[0] for event in completed} == {
        "orchestrator",
        "research",
        "analysis",
        "writer",
        "fact_check",
        "review",
    }
    assert all(event["data"].get("model") for event in completed)

    # The plan event states the node sequence the run intends to execute; the monitor
    # counts progress against exactly this, so it must match what actually ran.
    plan_event = next(event for event in events if event["type"] == "plan.created")
    planned = plan_event["data"]["steps"]
    assert planned[0] == "orchestrator"
    assert planned[-1] == "review"
    assert "research" in planned
    # Every branch in the plan is now implemented, so nothing is masked and the
    # denominator is the whole graph.
    assert set(planned) == {
        "orchestrator",
        "research",
        "analysis",
        "writer",
        "fact_check",
        "review",
    }
    assert {event["data"]["step_key"].split(".")[0] for event in completed} == set(planned)

    # The tool call records what search actually returned, not just that it ran.
    tool = next(event for event in events if event["type"] == "tool.called")
    assert tool["data"]["results"] > 0
    assert tool["data"]["query"]


async def test_run_events_are_not_visible_to_another_account(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

    other = User(
        id=uuid.uuid4(),
        name="Someone Else",
        email=f"other-{uuid.uuid4().hex[:8]}@auron.local",
        password_hash=hash_password("unused"),
    )
    async with stack.maker() as session:
        session.add(other)
        await session.commit()
        await session.refresh(other)

    try:
        async with stack.client(other) as client:
            assert (await client.get(f"/api/runs/{run_id}/events/replay")).status_code == 404
            # Every export format is loaded through the same bundle, so ownership is
            # checked once — but that is a claim about the code, so all of them are tried.
            for export_format in ("md", "json", "docx", "pdf", "xlsx", "pptx"):
                response = await client.get(f"/api/runs/{run_id}/export?format={export_format}")
                assert response.status_code == 404, export_format
            # And the history is scoped to the caller, not global.
            history = await client.get("/api/runs")
            assert history.json()["items"] == []
    finally:
        # These rows are committed, so a leftover account would trip the single-user
        # invariant check that another test asserts over the whole database.
        async with stack.maker() as session:
            await session.execute(delete(User).where(User.id == other.id))
            await session.commit()


# --- the stream -----------------------------------------------------------


async def test_stream_replays_a_finished_run_and_closes(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        async with client.stream("GET", f"/api/runs/{run_id}/events") as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            # Without this, nginx buffers the stream and the client sees nothing until
            # the run is over.
            assert response.headers["x-accel-buffering"] == "no"

            reader = SSEReader(response)
            frames = await reader.until(lambda frame: frame.get("event") == "run.completed")

    kinds = [frame.get("event") for frame in frames if "event" in frame]
    assert kinds[0] == "run.started"
    assert kinds[-1] == "run.completed"
    # The retry hint comes first so a reconnect is quick.
    assert frames[0].get("retry") == "3000"
    assert all("id" in frame for frame in frames if "event" in frame)


async def test_last_event_id_replays_only_what_came_after_it(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        everything = (await client.get(f"/api/runs/{run_id}/events/replay")).json()
        assert len(everything) > 3
        resume_from = everything[2]["id"]

        async with client.stream(
            "GET",
            f"/api/runs/{run_id}/events",
            headers={"Last-Event-ID": str(resume_from)},
        ) as response:
            frames = await SSEReader(response).until(
                lambda frame: frame.get("event") == "run.completed"
            )

    ids = [int(frame["id"]) for frame in frames if "id" in frame]
    assert ids == [event["id"] for event in everything[3:]]
    assert all(event_id > resume_from for event_id in ids)


async def test_a_malformed_last_event_id_is_rejected(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        response = await client.get(
            f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "not-a-number"}
        )

    # A silent restart from zero would replay the entire run as if it were new.
    assert response.status_code == 422
    assert response.json()["error_code"] == "validation_error"


class _RequestStub:
    """Only `is_disconnected()` is used by the stream, so that is all this provides."""

    async def is_disconnected(self) -> bool:
        return False


async def test_live_stream_tails_a_run_that_is_still_running(gated):
    """The live path, driven directly through the generator.

    `httpx.ASGITransport` buffers a response until the app finishes it, so a stream that
    only ends after the test releases a gate would deadlock before the first byte could
    be read. The transport is therefore not used here: the generator is consumed step by
    step, against the real engine, bus, and database. The HTTP layer itself is covered by
    the replay and cancellation tests, which use finite responses.
    """
    stack, gate, providers = gated

    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await _wait_until_blocked(providers)

        stream = _event_stream(uuid.UUID(run_id), 0, request=_RequestStub(), heartbeat_s=0.05)
        frames: list[str] = []
        try:
            # The replay half: events already persisted when the client connected.
            while True:
                chunk = await asyncio.wait_for(anext(stream), timeout=5)
                frames.append(chunk)
                if "event: run.started" in chunk:
                    break

            # The run is genuinely between nodes, not finished-but-reported-running.
            status = (await client.get(f"/api/runs/{run_id}")).json()["status"]
            assert status not in {"completed", "failed", "cancelled"}

            gate.set()

            # The live half: these were published by the engine while subscribed.
            while True:
                chunk = await asyncio.wait_for(anext(stream), timeout=10)
                frames.append(chunk)
                if "event: run.completed" in chunk:
                    break
        finally:
            await stream.aclose()

        final = await wait_for_terminal(client, run_id)

    body = "".join(frames)
    assert "event: plan.created" in body
    assert "event: step.completed" in body
    assert "event: tool.called" in body
    # One terminal event closes the stream; nothing may follow it.
    assert body.count("event: run.completed") == 1
    assert final["status"] == "completed"


async def test_stream_stops_after_a_terminal_event_without_waiting_for_a_heartbeat(gated):
    stack, gate, providers = gated

    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await _wait_until_blocked(providers)
        gate.set()
        await wait_for_terminal(client, run_id)

        stream = _event_stream(uuid.UUID(run_id), 0, request=_RequestStub(), heartbeat_s=30.0)
        chunks = []
        # A finished run replays and closes; a 30s heartbeat means a hang would show up
        # as a timeout rather than a slow pass.
        async with asyncio.timeout(10):
            async for chunk in stream:
                chunks.append(chunk)

    assert "event: run.completed" in "".join(chunks)


# --- cancellation ---------------------------------------------------------


async def test_cancelling_records_the_request_and_the_outcome(gated):
    stack, gate, providers = gated

    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await _wait_until_blocked(providers)

        cancelled = await client.post(f"/api/runs/{run_id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["cancellation_requested"] is True

        # The request is recorded immediately: waiting for a node boundary to log it
        # would hide the request until after the thing it asked to stop.
        events = (await client.get(f"/api/runs/{run_id}/events/replay")).json()
        assert "run.cancel_requested" in [event["type"] for event in events]

        gate.set()
        run = await wait_for_terminal(client, run_id)

        events = (await client.get(f"/api/runs/{run_id}/events/replay")).json()

    assert run["status"] == "cancelled"
    # The replay payload uses the same field names as the SSE frame (`type`/`data`),
    # so a client needs one adapter rather than two.
    assert set(events[0]) == {"id", "type", "message", "step_id", "created_at", "data"}

    types = [event["type"] for event in events]
    assert types[-1] == "run.cancelled"
    # Cancellation is cooperative, so the run stops at the next boundary rather than
    # mid-call; the writer must not have produced a deliverable after the request.
    assert run["final_output"] is None


# --- export ---------------------------------------------------------------


async def test_markdown_export_is_a_readable_document(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        response = await client.get(f"/api/runs/{run_id}/export?format=md")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "attachment" in response.headers["content-disposition"]
    assert "explain-riverdale-nitrate-run1.md" in response.headers["content-disposition"]

    body = response.text
    assert body.startswith("# Explain Riverdale nitrate")
    assert "## Deliverable" in body
    assert "[S1]" in body
    assert "**S1**" in body
    assert "## Steps" in body
    assert "| research | researcher |" in body


async def test_json_export_is_the_full_record(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        response = await client.get(f"/api/runs/{run_id}/export?format=json")

    assert response.status_code == 200
    assert "explain-riverdale-nitrate-run1.json" in response.headers["content-disposition"]

    body = response.json()
    assert body["format_version"] == 1
    assert body["workflow"]["title"] == "Explain Riverdale nitrate"
    assert body["run"]["status"] == "completed"
    assert [step["step_key"].split(".")[0] for step in body["steps"]] == [
        "orchestrator",
        "research",
        "analysis",
        "writer",
        "fact_check",
        "review",
    ]
    assert body["sources"]
    # The event log travels with the record, so an export is auditable on its own.
    assert body["events"]
    assert body["events"][-1]["type"] == "run.completed"


async def test_export_rejects_an_unknown_format(stack: Stack):
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        response = await client.get(f"/api/runs/{run_id}/export?format=csv")

    assert response.status_code == 422


# --- history --------------------------------------------------------------


async def test_history_lists_runs_with_attribution_and_paginates(stack: Stack):
    async with stack.client() as client:
        first = await create_workflow(client, title="First task")
        second = await create_workflow(client, title="Second task")
        first_run = (await start_run(client, first["id"])).json()["run"]["id"]
        await wait_for_terminal(client, first_run)
        second_run = (await start_run(client, second["id"])).json()["run"]["id"]
        await wait_for_terminal(client, second_run)

        page = await client.get("/api/runs?limit=1")
        assert page.status_code == 200
        body = page.json()
        assert len(body["items"]) == 1
        # Newest first, so the second run comes back before the first.
        assert body["items"][0]["id"] == second_run
        assert body["items"][0]["workflow_title"] == "Second task"
        assert body["items"][0]["model_name"] == "primary-model"
        assert body["items"][0]["provider_type"] == "openai"
        assert body["items"][0]["fallback_used"] is False
        assert body["next_cursor"]

        # `params` so httpx encodes the cursor; a cursor must not depend on that.
        rest = await client.get("/api/runs", params={"limit": 1, "cursor": body["next_cursor"]})
        assert [item["id"] for item in rest.json()["items"]] == [first_run]


async def test_run_history_cursor_is_url_safe(stack: Stack):
    """A cursor with a `+` in it becomes a space in an unencoded query string."""
    async with stack.client() as client:
        workflow = await create_workflow(client)
        run_id = (await start_run(client, workflow["id"])).json()["run"]["id"]
        await wait_for_terminal(client, run_id)

        first = await client.get("/api/runs", params={"limit": 1})
        cursor = first.json()["next_cursor"]
        assert cursor is None or "+" not in cursor

        # The unencoded form must work too, because that is how humans paste it.
        unencoded = await client.get(f"/api/runs?limit=1&cursor={cursor or ''}")
        assert unencoded.status_code == 200
