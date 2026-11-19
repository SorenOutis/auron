"""Markdown and JSON export (plan 9.4).

An export leaves the application and is read by someone who cannot click through to the
run, so it has to carry the audit trail too: which sources backed the draft, which
citations did not resolve, and what went wrong if anything did.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.services.export import export_filename, render_json, render_markdown, slugify

STARTED = datetime(2026, 1, 2, 10, 0, 0, tzinfo=UTC)
COMPLETED = datetime(2026, 1, 2, 10, 0, 3, tzinfo=UTC)

WORKFLOW = {
    "id": "wf-1",
    "title": "Nitrate in Riverdale",
    "objective": "Explain nitrate levels and what drives them.",
    "instructions": None,
    "status": "completed",
    "created_at": STARTED.isoformat(),
}

RUN = {
    "id": "run-1",
    "workflow_id": "wf-1",
    "run_number": 2,
    "trigger": "initial",
    "status": "completed",
    "budgets_json": {"max_steps": 12, "max_tokens_per_workflow": 200000},
    "fallback_used": False,
    "tokens_in": 30,
    "tokens_out": 90,
    "error_code": None,
    "error_message": None,
    "created_at": STARTED.isoformat(),
    "started_at": STARTED.isoformat(),
    "completed_at": COMPLETED.isoformat(),
    "final_output": "# Nitrate\n\nThe average was **4.1 mg/L** [S1].",
    "plan_json": None,
    "warnings": ["regional data does not describe the treated supply"],
    "citation_report": {
        "total_markers": 2,
        "resolved": 1,
        "unresolved": 1,
        "never_cited": 1,
        "unresolved_labels": ["S7"],
    },
}

STEPS = [
    {
        "step_key": "orchestrator",
        "agent_name": "orchestrator",
        "provider_type": "openai",
        "model_name": "gpt-4o-mini",
        "status": "completed",
        "tokens_out": 20,
        "latency_ms": 120,
    },
    {
        "step_key": "research",
        "agent_name": "researcher",
        "provider_type": "ollama",
        "model_name": "qwen2.5|7b",  # deliberately contains a table-breaking pipe
        "status": "completed",
        "tokens_out": 30,
        "latency_ms": 830,
    },
]

SOURCES = [
    {
        "source_id": "S1",
        "title": "Riverdale water quality report",
        "url": "https://example.org/riverdale-water",
        "content_hash": "a" * 64,
        "metadata": {},
        "retrieved_at": STARTED.isoformat(),
    }
]


def _render(**overrides) -> str:
    return render_markdown(
        workflow=WORKFLOW,
        run={**RUN, **overrides.pop("run", {})},
        steps=overrides.pop("steps", STEPS),
        sources=overrides.pop("sources", SOURCES),
    )


# --- markdown -------------------------------------------------------------


def test_markdown_carries_the_task_the_result_and_the_evidence():
    markdown = _render()

    assert markdown.startswith("# Nitrate in Riverdale")
    assert "Explain nitrate levels and what drives them." in markdown
    assert "`completed`" in markdown
    assert "The average was **4.1 mg/L** [S1]." in markdown
    assert (
        "**S1** Riverdale water quality report — <https://example.org/riverdale-water>"
        in markdown
    )


def test_markdown_reports_the_citation_audit_and_unresolved_labels():
    markdown = _render()

    assert "## Citation check" in markdown
    assert "Markers in the draft: 2" in markdown
    assert "Unresolved: 1" in markdown
    assert "Unresolved labels: `S7`" in markdown


def test_markdown_escapes_pipes_so_the_table_survives():
    markdown = _render()

    row = next(line for line in markdown.splitlines() if line.startswith("| research"))
    assert "qwen2.5\\|7b" in row
    # Escaped, so the row still has the declared number of columns.
    assert row.count("|") - row.count("\\|") == 8


def test_markdown_states_a_missing_deliverable_instead_of_printing_nothing():
    markdown = _render(
        run={
            "final_output": None,
            "status": "failed",
            "error_code": "provider_connection",
        }
    )

    assert "_This run produced no deliverable._" in markdown
    assert "**Error:** `provider_connection`" in markdown


def test_markdown_calls_a_parked_draft_a_draft_not_a_deliverable():
    """Found while writing the E2E test.

    `final_output` holds each draft as soon as the writer produces one, so a run waiting at
    the human gate has text there. Exporting it under "## Deliverable" told the reader the
    work was finished at the moment they were being asked to approve it.
    """
    markdown = _render(
        run={
            "final_output": "# Draft\n\nA claim [S1].\n",
            "status": "awaiting_approval",
            "awaiting_approval": True,
        }
    )

    assert "## Draft awaiting approval" in markdown
    assert "## Deliverable" not in markdown


def test_markdown_calls_a_half_finished_run_a_draft_too():
    markdown = _render(
        run={"final_output": "# Draft\n\nA claim [S1].\n", "status": "fact_checking"}
    )

    assert "## Draft so far" in markdown


def test_markdown_includes_warnings_and_budgets():
    markdown = _render()

    assert "## Warnings" in markdown
    assert "regional data does not describe the treated supply" in markdown
    assert "`max_steps`: 12" in markdown


def test_markdown_handles_a_run_with_no_sources():
    markdown = _render(sources=[])

    assert "_No sources were retrieved._" in markdown


def test_markdown_formats_duration_in_ms_and_seconds():
    assert "3.0 s" in _render()
    assert "—" in _render(run={"started_at": None, "completed_at": None})


# --- json -----------------------------------------------------------------


def test_json_export_contains_the_whole_record():
    body = render_json(
        workflow=WORKFLOW,
        run=RUN,
        steps=STEPS,
        sources=SOURCES,
        events=[{"id": 1, "type": "run.completed"}],
    )

    assert body["format_version"] == 1
    assert body["workflow"]["title"] == "Nitrate in Riverdale"
    assert body["run"]["tokens_out"] == 90
    assert len(body["steps"]) == 2
    assert body["sources"][0]["source_id"] == "S1"
    assert body["events"][0]["type"] == "run.completed"
    assert body["exported_at"]


def test_json_export_defaults_events_to_an_empty_list():
    body = render_json(workflow=WORKFLOW, run=RUN, steps=STEPS, sources=SOURCES)

    assert body["events"] == []


# --- filenames ------------------------------------------------------------


def test_slugify_strips_everything_a_shell_could_misread():
    """The title reaches `Content-Disposition`, so it is reduced, never trusted."""
    assert slugify("../../etc/passwd") == "etc-passwd"
    assert slugify('Nitrate "in" Riverdale; rm -rf /') == "nitrate-in-riverdale-rm-rf"
    assert slugify("   ") == "run"


def test_export_filename_includes_the_run_number():
    assert export_filename("Nitrate in Riverdale", 2, extension="md") == (
        "auron-nitrate-in-riverdale-run2.md"
    )


def test_export_filename_truncates_a_very_long_title():
    name = export_filename("a" * 200, 1, extension="json")

    assert name.startswith("auron-aaaa")
    assert len(name) < 100
    assert name.endswith("-run1.json")
