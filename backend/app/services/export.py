"""Markdown and JSON export of a finished run (plan 9.4).

Deliberately pure functions over plain data rather than ORM objects: an export is a
formatting concern, and keeping it independent of the session means it is testable
without a database and cannot accidentally trigger a lazy load during serialization.

The Markdown export is built to be readable as-is — a reader who never opens the app
should still see what was asked, what was produced, which sources supported it, and
what went wrong if anything did. Unresolved citations are listed rather than smoothed
over; an export that hides the audit trail is a worse export.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.workflows.states import is_terminal

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")


def slugify(text: str, *, fallback: str = "run") -> str:
    """A filesystem-safe filename fragment.

    `Content-Disposition` is the one header a browser will happily hand to the shell, so
    the title is reduced to `[a-z0-9-]` rather than trusted.
    """
    slug = _SLUG_STRIP.sub("-", text.lower()).strip("-")
    return slug[:60].strip("-") or fallback


def export_filename(title: str, run_number: int, *, extension: str) -> str:
    return f"auron-{slugify(title)}-run{run_number}.{extension}"


def _as_datetime(value: datetime | str | None) -> datetime | None:
    """Accept both shapes on purpose.

    The renderer is fed plain dicts (it stays session-free and testable), and the JSON
    payload it is given may hold either datetime objects or the ISO strings the export
    route serializes. Normalizing here keeps that decision out of every call site.
    """
    if value is None or isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:  # pragma: no cover - only reachable with a corrupt row
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _fmt_duration(
    started: datetime | str | None, completed: datetime | str | None
) -> str:
    start, end = _as_datetime(started), _as_datetime(completed)
    if start is None or end is None:
        return "—"
    seconds = max(0.0, (end - start).total_seconds())
    return f"{seconds * 1000:.0f} ms" if seconds < 1 else f"{seconds:.1f} s"


def _fmt_time(value: datetime | str | None) -> str:
    parsed = _as_datetime(value)
    if parsed is None:
        return "—"
    return parsed.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%SZ")


def _cell(value: Any) -> str:
    """Escape a value for a Markdown table cell: a pipe or newline would break the row."""
    text = "—" if value in (None, "") else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


#: A decision is a record, so it reads as one. "approve" is what the button says; the
#: export describes what happened.
_DECISION_WORDS = {
    "approve": "approved",
    "revise": "revision requested",
    "reject": "rejected",
}


def _body_heading(run: dict[str, Any]) -> str:
    if run.get("awaiting_approval"):
        return "Draft awaiting approval"
    if is_terminal(run.get("status") or ""):
        return "Deliverable"
    return "Draft so far"


def render_markdown(
    *,
    workflow: dict[str, Any],
    run: dict[str, Any],
    steps: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    findings: list[dict[str, Any]] | None = None,
    reviews: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> str:
    lines: list[str] = []
    add = lines.append

    add(f"# {workflow.get('title') or 'Untitled workflow'}")
    add("")
    add(f"> {workflow.get('objective', '').strip()}")
    add("")

    status = run.get("status", "unknown")
    add(
        f"**Status:** `{status}`  ·  **Run:** {run.get('run_number', 1)}  ·  "
        f"**Duration:** {_fmt_duration(run.get('started_at'), run.get('completed_at'))}  ·  "
        f"**Tokens:** {int(run.get('tokens_in') or 0)} in / "
        f"{int(run.get('tokens_out') or 0)} out"
    )
    if run.get("fallback_used"):
        add("")
        add("**Provider fallback:** the fallback provider answered at least one step.")
    if run.get("error_code"):
        add("")
        add(f"**Error:** `{run['error_code']}` — {run.get('error_message') or ''}".rstrip())
    add("")
    add(
        f"*Started {_fmt_time(run.get('started_at'))} · "
        f"Finished {_fmt_time(run.get('completed_at'))}*"
    )
    add("")

    body = (run.get("final_output") or "").strip()
    # A run that is parked at the human gate, or still working, has text under
    # `final_output` — the writer stores each draft there as soon as it exists. Calling
    # that a deliverable tells the reader it is finished when it is the thing they are
    # being asked to judge.
    add(f"## {_body_heading(run)}")
    add("")
    if body:
        add(body)
    else:
        add("_This run produced no deliverable._")
    add("")

    warnings = run.get("warnings") or []
    if warnings:
        add("## Warnings")
        add("")
        lines.extend(f"- {warning}" for warning in warnings)
        add("")

    add("## Sources")
    add("")
    if sources:
        for source in sources:
            title = source.get("title") or source.get("url") or "untitled"
            add(f"- **{source.get('source_id')}** {title} — <{source.get('url')}>")
    else:
        add("_No sources were retrieved._")
    add("")

    if findings:
        add("## Verification findings")
        add("")
        add(
            "Raised by the checks on this run. Citation findings are mechanical; support "
            "findings are a model's judgement about whether a source backs a claim."
        )
        add("")
        add("| Severity | Kind | Finding |")
        add("|---|---|---|")
        for finding in findings:
            add(
                "| "
                + " | ".join(
                    _cell(value)
                    for value in (
                        finding.get("severity"),
                        finding.get("kind"),
                        finding.get("detail"),
                    )
                )
                + " |"
            )
        add("")

    if reviews:
        add("## Review history")
        add("")
        for review in reviews:
            add(
                f"- Round {review.get('round')}: **{review.get('verdict')}**"
                + (
                    " — " + "; ".join(review.get("feedback") or [])
                    if review.get("feedback")
                    else ""
                )
            )
        add("")

    if approvals:
        # Written down even when the decision was "approve": an export that cannot say
        # whether a person looked at this is missing the most important fact about it.
        add("## Human approval")
        add("")
        for approval in approvals:
            decision = str(approval.get("decision"))
            word = _DECISION_WORDS.get(decision, decision)
            note = f" — {approval.get('note')}" if approval.get("note") else ""
            add(f"- Round {approval.get('round')}: **{word}**{note}")
        add("")

    citation = run.get("citation_report") or {}
    if citation:
        add("## Citation check")
        add("")
        add(
            f"- Markers in the draft: {citation.get('total_markers', 0)}\n"
            f"- Resolved to a retrieved source: {citation.get('resolved', 0)}\n"
            f"- Unresolved: {citation.get('unresolved', 0)}\n"
            f"- Sources never cited: {citation.get('never_cited', 0)}"
        )
        unresolved = citation.get("unresolved_labels") or []
        if unresolved:
            add("")
            add("Unresolved labels: " + ", ".join(f"`{label}`" for label in unresolved))
        add("")

    add("## Steps")
    add("")
    add("| Step | Agent | Provider | Model | Status | Tokens out | Latency |")
    add("|---|---|---|---|---|---|---|")
    for step in steps:
        add(
            "| "
            + " | ".join(
                _cell(value)
                for value in (
                    step.get("step_key"),
                    step.get("agent_name"),
                    step.get("provider_type"),
                    step.get("model_name"),
                    step.get("status"),
                    step.get("tokens_out"),
                    f"{int(step.get('latency_ms') or 0)} ms",
                )
            )
            + " |"
        )
    add("")

    budgets = run.get("budgets_json") or {}
    if budgets:
        add("## Budgets")
        add("")
        lines.extend(f"- `{key}`: {value}" for key, value in sorted(budgets.items()))
        add("")

    add(f"*Exported {_fmt_time(datetime.now(UTC))} from Auron.*")
    add("")
    return "\n".join(lines)


def render_json(
    *,
    workflow: dict[str, Any],
    run: dict[str, Any],
    steps: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    events: list[dict[str, Any]] | None = None,
    findings: list[dict[str, Any]] | None = None,
    reviews: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The full record, as the plan asks: steps, sources, and usage included."""
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "format_version": 1,
        "workflow": workflow,
        "run": run,
        "steps": steps,
        "sources": sources,
        "events": events or [],
        # Findings and verdicts are part of the record, not decoration: an export that
        # dropped them would turn a `completed_with_findings` run into a clean one.
        "findings": findings or [],
        "reviews": reviews or [],
        "approvals": approvals or [],
    }
