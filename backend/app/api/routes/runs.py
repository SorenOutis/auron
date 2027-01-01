"""Run resources: detail, cancellation, the event stream, export, and history (plan 11).

The stream is the interesting part. Two invariants shape it:

- **Subscribe before replay, dedupe by id.** An event committed between the replay query
  and the subscription would otherwise be lost; an event committed just before both would
  otherwise be delivered twice. Subscribing first and dropping live payloads whose id was
  already sent covers both.
- **The database is the record, the stream is a convenience.** On a slow client the bus
  marks the subscriber lagged instead of dropping events quietly; the stream then sends
  `event: resync` and closes, and the browser reconnects with its last id and replays.
  The client also refetches `GET /runs/{id}` on terminal events, so a missed event can
  never leave the page showing the wrong status.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy import select

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.core.errors import AuronError, ErrorCode
from app.db.models import (
    WorkflowApproval,
    WorkflowReview,
    WorkflowRun,
    WorkflowSource,
    WorkflowStep,
)
from app.db.session import get_sessionmaker
from app.schemas.workflow import (
    ApprovalIn,
    ApprovalOut,
    ApprovalResultOut,
    CancelOut,
    EventOut,
    FindingOut,
    ReviewOut,
    RunDetailOut,
    RunHistoryItem,
    RunHistoryOut,
    RunSummaryOut,
    SourceOut,
    StepOut,
)
from app.services import export as export_service
from app.services import export_document, export_presentation, export_sheet
from app.services import workflows as service
from app.workflows.events import (
    format_sse,
    get_bus,
    is_terminal_event,
    serialize,
)
from app.workflows.states import RunStatus, is_terminal

router = APIRouter(prefix="/api", tags=["runs"])

#: Page size cap for replay. A run that emitted more than this resumes on the next
#: connection rather than materializing an unbounded response.
_REPLAY_BATCH = 200

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    # Nginx buffers proxied responses by default, which turns a live stream into one
    # large response delivered at the end.
    "X-Accel-Buffering": "no",
}


# --- detail ---------------------------------------------------------------


@router.get("/runs", response_model=RunHistoryOut)
async def list_runs(
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> RunHistoryOut:
    rows, next_cursor = await service.list_runs(session, user.id, limit=limit, cursor=cursor)
    return RunHistoryOut(
        items=[
            RunHistoryItem(
                **RunSummaryOut.model_validate(run).model_dump(),
                workflow_title=title,
                provider_type=provider_type,
                model_name=model_name,
            )
            for run, title, provider_type, model_name in rows
        ],
        next_cursor=next_cursor,
    )


@router.get("/runs/{run_id}", response_model=RunDetailOut)
async def get_run(run_id: uuid.UUID, user: CurrentUser, session: DbSession) -> RunDetailOut:
    run, _workflow, steps, sources, reviews, approvals = await service.load_run_bundle(
        session, user.id, run_id
    )
    return RunDetailOut(
        **RunSummaryOut.model_validate(run).model_dump(),
        plan_json=run.plan_json,
        final_output=run.final_output,
        draft_hash=(run.checkpoint_json or {}).get("draft_hash"),
        draft_preview=(run.checkpoint_json or {}).get("draft_preview"),
        steps=[StepOut.model_validate(step) for step in steps],
        sources=[SourceOut.model_validate(source) for source in sources],
        findings=[FindingOut(**finding) for finding in (run.findings_json or [])],
        reviews=[
            ReviewOut(
                round=review.round,
                verdict=review.status,
                reviewer_agent=review.reviewer_agent,
                feedback=list(review.feedback or []),
                created_at=review.created_at,
            )
            for review in reviews
        ],
        approvals=[
            ApprovalOut(
                actor=approval.actor,
                decision=approval.decision,
                note=approval.note,
                round=approval.round,
                created_at=approval.created_at,
                draft_hash=approval.draft_hash,
                draft_preview=approval.draft_preview,
            )
            for approval in approvals
        ],
        awaiting_approval=run.status == RunStatus.AWAITING_APPROVAL.value,
        warnings=_warnings(run, steps),
    )


@router.get("/runs/{run_id}/events/replay", response_model=list[EventOut])
async def replay_run_events(
    run_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=_REPLAY_BATCH, ge=1, le=1000),
) -> list[EventOut]:
    """The same rows the stream replays, as JSON.

    Kept because a machine reader (a test, a script, an incident review) should not have
    to parse an event stream to answer "what happened in this run".
    """
    run = await service.get_run(session, user.id, run_id)
    events = await service.list_events(session, run.id, after=after, limit=limit)
    return [EventOut(**serialize(event)) for event in events]


@router.post("/runs/{run_id}/cancel", response_model=CancelOut)
async def cancel_run(run_id: uuid.UUID, user: CurrentUser, session: DbSession) -> CancelOut:
    """Request cancellation; the engine observes it at the next node boundary.

    Cooperative by design (plan 11.3): a node mid-call cannot be interrupted safely, so
    this returns the state at request time rather than blocking until termination.
    """
    run = await service.request_cancel(session, user.id, run_id)
    return CancelOut(
        run=RunSummaryOut.model_validate(run),
        cancellation_requested=run.cancel_requested_at is not None,
    )


@router.post("/runs/{run_id}/approval", response_model=ApprovalResultOut, status_code=202)
async def decide_approval(
    run_id: uuid.UUID,
    payload: ApprovalIn,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> ApprovalResultOut:
    """Record a human decision at the gate and continue the run (plan 5.8).

    202, not 200: the decision is durable the moment this returns, but a revision re-enters
    the graph in the background, so the run is not finished yet. `approved` and `rejected`
    runs do reach a terminal state before the response is built.
    """
    run, task = await service.decide_approval(
        session,
        user.id,
        run_id,
        decision=payload.decision,
        note=payload.note,
        settings=settings,
        revision_draft_hash=payload.revision_draft_hash,
    )
    if payload.decision in ("approve", "reject"):
        # Both end the run without touching a model, so waiting here is cheap and the
        # caller gets the real final status instead of a status it has to poll for.
        await task
        await session.refresh(run)
    return ApprovalResultOut(run=RunSummaryOut.model_validate(run), recorded=True)


# --- event stream ---------------------------------------------------------


def _parse_cursor(last_event_id: str | None, after: int | None) -> int:
    """`Last-Event-ID` wins, because that is what the browser sends on reconnect.

    `after` exists for a manual client that wants a specific position; a malformed header
    is a 422 rather than a silent restart from zero, which would replay the whole run.
    """
    if after is not None and last_event_id is None:
        return after
    if last_event_id is None or not last_event_id.strip():
        return 0
    try:
        return max(0, int(last_event_id.strip()))
    except ValueError as exc:
        raise AuronError(
            ErrorCode.VALIDATION_ERROR,
            "Last-Event-ID must be the integer id of the last event received.",
            status_code=422,
        ) from exc


async def _current_status(run_id: uuid.UUID) -> str | None:
    """Read the run status with a fresh query.

    Not `session.get`: the session is long-lived for the life of the stream and would
    return the identity-mapped instance, which is exactly the stale value this check
    exists to catch.
    """
    async with get_sessionmaker()() as session:
        result = await session.execute(select(WorkflowRun.status).where(WorkflowRun.id == run_id))
        return result.scalar_one_or_none()


async def _event_stream(
    run_id: uuid.UUID, cursor: int, *, request: Request, heartbeat_s: float
) -> AsyncIterator[str]:
    bus = get_bus()
    subscriber = bus.subscribe(str(run_id))
    last_sent = cursor
    try:
        # Reconnection hint for EventSource, then the replay.
        yield "retry: 3000\n\n"

        async with get_sessionmaker()() as session:
            while True:
                events = await service.list_events(
                    session, run_id, after=last_sent, limit=_REPLAY_BATCH
                )
                if not events:
                    break
                for event in events:
                    payload = serialize(event)
                    if payload["id"] <= last_sent:
                        continue
                    last_sent = payload["id"]
                    yield format_sse(payload)
                    if is_terminal_event(payload):
                        return
                if len(events) < _REPLAY_BATCH:
                    break

        # Replay done. If the run is already finished, close: a completed run needs no
        # open connection, and the client already has every event.
        status = await _current_status(run_id)
        if status is None or is_terminal(status):
            return

        while True:
            if subscriber.lagged:
                # Tell the client to reconnect rather than continue with a gap. It will
                # send Last-Event-ID and replay the events it missed.
                yield 'event: resync\ndata: {"reason":"stream lagged"}\n\n'
                return

            try:
                payload = await asyncio.wait_for(subscriber.queue.get(), timeout=heartbeat_s)
            except TimeoutError:
                # Comment frame: keeps proxies from closing an idle connection, and is
                # ignored by EventSource.
                yield ": keep-alive\n\n"
                if await request.is_disconnected():
                    return
                # A terminal event can be missed if the run finished in another process,
                # or after orphan recovery marked it failed with no engine still alive.
                status = await _current_status(run_id)
                if status is None or is_terminal(status):
                    return
                continue

            if payload["id"] <= last_sent:
                continue
            last_sent = payload["id"]
            yield format_sse(payload)
            if is_terminal_event(payload):
                return
    finally:
        bus.unsubscribe(str(run_id), subscriber)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: int | None = Query(default=None, ge=0),
) -> StreamingResponse:
    """Server-sent events for one run, with replay on reconnect (plan 11.2)."""
    # Ownership is checked before the stream opens, so a 404 is an HTTP status rather
    # than an empty stream that looks like a run with no events. Release the connection
    # immediately so a long-lived SSE stream does not pin a pool slot.
    await service.get_run(session, user.id, run_id)
    await session.close()
    cursor = _parse_cursor(last_event_id, after)
    return StreamingResponse(
        _event_stream(run_id, cursor, request=request, heartbeat_s=settings.sse_heartbeat_seconds),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


# --- export ---------------------------------------------------------------


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _unique(values) -> list[str]:
    seen: dict[str, None] = {}
    for value in values:
        if value:
            seen.setdefault(str(value), None)
    return list(seen)


def _warnings(run: WorkflowRun, steps: list[WorkflowStep]) -> list[str]:
    """Run-level warnings first, then each step's, deduplicated and in order.

    An engine warning explains the shape of the run; a step warning explains one step's
    output. Reading them in that order is the order the page shows them in.
    """
    return _unique(
        [
            *(run.warnings_json or []),
            *(
                warning
                for step in steps
                for warning in ((step.output_json or {}).get("warnings") or [])
            ),
        ]
    )


def _run_payload(
    run: WorkflowRun,
    steps: list[WorkflowStep],
    sources: list[WorkflowSource],
    reviews: list[WorkflowReview],
    approvals: list[WorkflowApproval] | None = None,
) -> dict:
    """The run as a plain dict, assembled once and used by both export formats."""
    citation_report = None
    for step in steps:
        output = step.output_json or {}
        if isinstance(output, dict) and output.get("citations"):
            citation_report = output["citations"]
    warnings = _warnings(run, steps)
    return {
        "id": str(run.id),
        "workflow_id": str(run.workflow_id),
        "run_number": run.run_number,
        "trigger": run.trigger,
        "status": run.status,
        "budgets_json": run.budgets_json or {},
        "fallback_used": run.fallback_used,
        "tokens_in": run.tokens_in,
        "tokens_out": run.tokens_out,
        "error_code": run.error_code,
        "error_message": run.error_message,
        "created_at": _iso(run.created_at),
        "started_at": _iso(run.started_at),
        "completed_at": _iso(run.completed_at),
        "cancel_requested_at": _iso(run.cancel_requested_at),
        "final_output": run.final_output,
        # Part of the run, not just of the detail view: an export has to be able to say
        # whether the text it is about to print has been approved yet.
        "awaiting_approval": run.status == RunStatus.AWAITING_APPROVAL.value,
        "draft_hash": (run.checkpoint_json or {}).get("draft_hash"),
        "plan_json": run.plan_json,
        "warnings": warnings,
        "citation_report": citation_report,
        "findings": list(run.findings_json or []),
        "reviews": [
            {
                "round": review.round,
                "verdict": review.status,
                "reviewer_agent": review.reviewer_agent,
                "feedback": list(review.feedback or []),
                "created_at": _iso(review.created_at),
            }
            for review in reviews
        ],
        "approvals": [
            {
                "actor": approval.actor,
                "decision": approval.decision,
                "note": approval.note,
                "round": approval.round,
                "created_at": _iso(approval.created_at),
            }
            for approval in approvals or []
        ],
    }


#: The registered type for each Office format. Guessing here is how a download arrives
#: as .docx and opens in a text editor.
_MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _document(
    format: str, *, workflow: dict, run: dict, steps: list[dict], sources: list[dict]
) -> bytes:
    """Render one of the binary formats from the payload every format shares."""
    findings = run["findings"]
    reviews = run["reviews"]
    approvals = run["approvals"]
    if format == "xlsx":
        return export_sheet.render_xlsx(
            workflow=workflow,
            run=run,
            steps=steps,
            sources=sources,
            findings=findings,
            reviews=reviews,
            approvals=approvals,
        )
    if format == "pptx":
        return export_presentation.render_pptx(
            workflow=workflow,
            run=run,
            steps=steps,
            sources=sources,
            findings=findings,
            reviews=reviews,
            approvals=approvals,
        )
    outline = export_document.build_outline(
        workflow=workflow,
        run=run,
        steps=steps,
        sources=sources,
        findings=findings,
        reviews=reviews,
        approvals=approvals,
    )
    title = str(workflow.get("title") or "run")
    if format == "docx":
        return export_document.render_docx(outline, title=title)
    return export_document.render_pdf(outline, title=title)


@router.get("/runs/{run_id}/export")
async def export_run(
    run_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    format: str = Query(default="md", pattern="^(md|json|docx|pdf|xlsx|pptx)$"),
) -> Response:
    """The finished run as a document, a spreadsheet, or the full JSON record (plan 9.4).

    Markdown and JSON are the canonical forms; Word, PDF, PowerPoint and Excel are
    presentations of the same material for readers who will not open a `.md` file. All of
    them are built from the same payload, so a format cannot quietly omit a section the
    others print.
    """
    run, workflow, steps, sources, reviews, approvals = await service.load_run_bundle(
        session, user.id, run_id
    )

    workflow_payload = {
        "id": str(workflow.id),
        "title": workflow.title,
        "objective": workflow.objective,
        "instructions": workflow.instructions,
        "status": workflow.status,
        "created_at": _iso(workflow.created_at),
    }
    run_payload = _run_payload(run, steps, sources, reviews, approvals)
    step_payloads = [
        {
            "id": str(step.id),
            "step_key": step.step_key,
            "agent_name": step.agent_name,
            "agent_version": step.agent_version,
            "status": step.status,
            "attempt": step.attempt,
            "provider_type": step.provider_type,
            "model_name": step.model_name,
            "tokens_in": step.tokens_in,
            "tokens_out": step.tokens_out,
            "latency_ms": step.latency_ms,
            "fallback_triggered": step.fallback_triggered,
            "fallback_reason": step.fallback_reason,
            "error_code": step.error_code,
            "error_message": step.error_message,
            "started_at": _iso(step.started_at),
            "completed_at": _iso(step.completed_at),
            "input_json": step.input_json,
            "output_json": step.output_json,
        }
        for step in steps
    ]
    source_payloads = [
        {
            "source_id": source.source_id,
            "title": source.title,
            "url": source.url,
            "content_hash": source.content_hash,
            "metadata": source.source_metadata_json,
            "retrieved_at": _iso(source.retrieved_at),
        }
        for source in sources
    ]

    filename = export_service.export_filename(workflow.title, run.run_number, extension=format)
    disposition = f'attachment; filename="{filename}"'

    if format == "json":
        events = await service.list_events(session, run.id, after=0, limit=1000)
        body = export_service.render_json(
            workflow=workflow_payload,
            run=run_payload,
            steps=step_payloads,
            sources=source_payloads,
            events=[EventOut(**serialize(event)).model_dump(mode="json") for event in events],
            findings=run_payload["findings"],
            reviews=run_payload["reviews"],
            approvals=run_payload["approvals"],
        )
        return JSONResponse(body, headers={"Content-Disposition": disposition})

    if format in ("docx", "pdf", "pptx", "xlsx"):
        return Response(
            _document(
                format,
                workflow=workflow_payload,
                run=run_payload,
                steps=step_payloads,
                sources=source_payloads,
            ),
            media_type=_MEDIA_TYPES[format],
            headers={"Content-Disposition": disposition},
        )

    markdown = export_service.render_markdown(
        workflow=workflow_payload,
        run=run_payload,
        steps=step_payloads,
        sources=source_payloads,
        findings=run_payload["findings"],
        reviews=run_payload["reviews"],
        approvals=run_payload["approvals"],
    )
    return Response(
        markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": disposition},
    )
