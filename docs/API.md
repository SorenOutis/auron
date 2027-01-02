# API

Base path `/api`. Interactive docs are at `/api/docs`, the OpenAPI document at
`/api/openapi.json`.

Every response carries `X-Request-ID`; send your own to correlate, it is echoed back.

## Errors

One shape, everywhere, including uncaught exceptions:

```json
{
  "error_code": "schema_validation",
  "message": "the model answered with a tool call instead of content",
  "details": { "tool": "memory_search" }
}
```

`error_code` is a stable string from `app/core/errors.py`; `message` is for a person. Codes
are grouped by where they come from: auth (`unauthenticated`, `forbidden`, `rate_limited`),
resource (`not_found`, `conflict`, `validation_error`), lifecycle (`workflow_not_runnable`,
`budget_exceeded`, `step_budget_exceeded`, `timeout`, `interrupted`, `reviewer_rejected`,
`human_rejected`, `approval_not_pending`, `cancelled`, `spend_cap_reached`), providers
(`provider_connection`, `provider_auth`, `provider_rate_limit`, `provider_quota`,
`provider_prompt_too_long`, `schema_validation`, `content_filter`), and tools
(`search_unavailable`).

Deployments do not leak internals: an unexpected exception returns `internal_error` with no
traceback, and API keys are redacted from logs by structure, not by substring.

## Auth

The session is an HttpOnly cookie (`auron_session`), not a bearer token. It is `Secure`
when `AURON_ENV=production`, so **a production deployment must be served over HTTPS** or
the browser will not store it.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/auth/register` | `{name, email, password}` → creates a `student` account (ignores/forbids role smuggling), sets cookie, 201 |
| `POST` | `/api/auth/verify-email` | `{token}` → marks email verified and activates account |
| `POST` | `/api/auth/resend-verification` | `{email}` → generic 200 response; queues a new verification token if pending |
| `POST` | `/api/auth/password/forgot` | `{email}` → generic 200 response; queues a password reset token |
| `POST` | `/api/auth/password/reset` | `{token, new_password}` → updates password and revokes existing sessions |
| `POST` | `/api/auth/login` | `{email, password}` → sets the cookie. 401 `unauthenticated` on failure, 403 if suspended. |
| `POST` | `/api/auth/logout` | revokes session (`token_version`) and clears the cookie |
| `GET` | `/api/auth/me` | current user (`id`, `name`, `email`, `role`, `status`, `email_verified`), or 401 |

Public registration creates `student` accounts only. One `admin` account is seeded at
startup from `AURON_ADMIN_EMAIL` / `AURON_ADMIN_PASSWORD_HASH`.

## Profile

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/profile` | student's optional academic preferences |
| `PATCH` | `/api/profile` | update `academic_level`, `discipline`, `preferred_language`, `research_experience` |

## Projects

Student-owned research project containers. Every lookup returns `404` for missing or
other-account projects.

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/projects` | list active projects (`?include_archived=true` to include archived) |
| `POST` | `/api/projects` | create a research project (201) |
| `GET` | `/api/projects/{project_id}` | project details |
| `PATCH` | `/api/projects/{project_id}` | update metadata, stage, research questions, or keywords |
| `DELETE` | `/api/projects/{project_id}` | delete project (204; workflows keep history with `project_id = null`) |
| `POST` | `/api/projects/{project_id}/archive` | toggle `active` ↔ `archived` |
| `GET` | `/api/projects/{project_id}/overview` | project summary, workflow count, and recent workflows |

## Academic Discovery, Library & Literature Matrix

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/academic/search` | query OpenAlex & Crossref with deduplication (`?q=&limit=&year_from=&year_to=&open_access_only=`) |
| `GET` | `/api/academic/works/resolve-doi` | resolve and verify a DOI via Crossref (`?doi=`) |
| `GET` | `/api/library/sources` | student's personal saved source library |
| `POST` | `/api/library/sources` | save/upsert an academic work to the personal library (201) |
| `PATCH` | `/api/library/sources/{source_id}` | update `reading_status`, `notes`, or `tags` |
| `DELETE` | `/api/library/sources/{source_id}` | remove a source from the personal library (204) |
| `GET` | `/api/projects/{project_id}/sources` | list sources attached to a research project |
| `POST` | `/api/projects/{project_id}/sources` | attach a work (`work_id` or `work`) to a project (201) |
| `DELETE` | `/api/projects/{project_id}/sources/{source_id}` | detach a source from a project (204) |
| `GET` | `/api/projects/{project_id}/literature-matrix` | list structured study comparison rows for a project |
| `POST` | `/api/projects/{project_id}/literature-matrix` | create/update a matrix row for a project source (201) |
| `PATCH` | `/api/literature-matrix/{entry_id}` | update matrix fields (`theme`, `design`, `sample`, `variables`, `method`, `findings`, `limitations`, `relevance`, `evidence_excerpt`) |
| `DELETE` | `/api/literature-matrix/{entry_id}` | remove a matrix row (204) |
| `GET` | `/api/projects/{project_id}/citations` | deterministic APA 7 references with missing-field warnings |

## Documents, Uploads & Writing Studio

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/projects/{project_id}/documents` | list project manuscripts, uploads, and datasets |
| `POST` | `/api/projects/{project_id}/documents` | create a manuscript draft with version 1 (201) |
| `POST` | `/api/projects/{project_id}/documents/upload` | upload allowlisted `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.xlsx` (magic-byte validated, 10 MB max) |
| `GET` | `/api/projects/{project_id}/documents/search` | owner/project-scoped keyword passage search (`?q=&limit=`) |
| `GET` | `/api/documents/{document_id}` | document metadata and current content |
| `DELETE` | `/api/documents/{document_id}` | delete document metadata, chunks, versions, and stored file (204) |
| `GET` | `/api/documents/{document_id}/versions` | list immutable manuscript versions |
| `POST` | `/api/documents/{document_id}/versions` | save a new version snapshot and re-index passages (201) |
| `POST` | `/api/documents/{document_id}/restore/{version_id}` | restore an earlier version as a new version snapshot |

## Statistics Lab, Defense Practice & Integrity Checks

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/datasets/{document_id}/preview` | column type inference, missing counts, and sample rows for CSV/XLSX |
| `POST` | `/api/datasets/{document_id}/analyze` | deterministic `descriptive`, `frequency`, `crosstab`, `correlation`, or `ttest_ind` calculation (201) |
| `GET` | `/api/projects/{project_id}/statistics` | list saved reproducible analyses for a project |
| `GET` | `/api/statistics/analyses/{analysis_id}` | retrieve one analysis record |
| `POST` | `/api/projects/{project_id}/defense-sessions` | start a manuscript-grounded defense practice session (201) |
| `GET` | `/api/defense-sessions/{session_id}` | inspect questions, answers, and feedback |
| `POST` | `/api/defense-sessions/{session_id}/answer` | submit an answer and receive structured practice feedback |
| `POST` | `/api/defense-sessions/{session_id}/finish` | finish session and generate practice summary |
| `GET` | `/api/projects/{project_id}/integrity-check` | transparent attribution & metadata check (not a plagiarism/AI detector) |

## Admin

All `/api/admin/*` and `/api/providers*` routes require an account with `role = 'admin'`.
Students receive `403 forbidden`.

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/admin/overview` | platform user, workflow, run, provider, and token counts |
| `GET` | `/api/admin/users` | list/search accounts (`?q=&limit=`) |
| `PATCH` | `/api/admin/users/{user_id}/status` | set `active` or `suspended` (records an audit event; revokes sessions on suspend) |
| `GET` | `/api/admin/audit-events` | recent immutable security/admin audit events |

## Health

```bash
curl -s http://127.0.0.1:8000/api/health
```

```json
{"status":"ok","version":"0.2.0","checks":{"database":{"ok":true,"detail":"connection established"}}}
```

`status` is `degraded` when a check fails, and the check reports why. It never raises: a
health endpoint that 500s cannot tell you the database is down.

## Providers

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/providers` | rows include `last_test_ok` and `last_test_capabilities_json` |
| `POST` | `/api/providers` | 201; the API key is encrypted before it is stored |
| `GET` | `/api/providers/{id}` | 404 (not 403) for another account's provider |
| `PATCH` | `/api/providers/{id}` | any edit clears the stored test verdict |
| `DELETE` | `/api/providers/{id}` | |
| `POST` | `/api/providers/{id}/test` | real call plus a structured-output probe |
| `GET` | `/api/providers/{id}/models` | what the endpoint says it serves |

`/test` is the only endpoint that reports `fallback_eligible`. A failure there names the
mechanism, because "did not return valid JSON" and "answered with a tool call" point at
different things to fix.

## Workflows and runs

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/workflows` | `{title, objective?, instructions?}` → 201 |
| `GET` | `/api/workflows` | paginated, newest first |
| `GET` | `/api/workflows/{id}` | includes recent runs |
| `DELETE` | `/api/workflows/{id}` | 204; removes its runs, sources, and record. 409 while a run is active |
| `POST` | `/api/workflows/{id}/run` | **requires `Idempotency-Key`**; 202 `{run, created}` |

`objective` is optional, because a title is enough to start: left out (or blank), the
stored objective is the title, with the instructions appended when there are any —
`"Computer programming Java"` plus `"A syllabus for beginners, 600 words."` becomes
`"Computer programming Java. A syllabus for beginners, 600 words."`. The composed text is
what is stored, so the record shows the exact assignment the agents were given. A short
objective that *is* supplied is refused rather than expanded:

```bash
curl -s -X POST http://127.0.0.1:8000/api/workflows -H 'Content-Type: application/json' \
  -d '{"title": "Computer programming Java", "instructions": "A syllabus for beginners."}'
# 201 {"objective": "Computer programming Java. A syllabus for beginners.", ...}
```

| Status | Code | Cause |
|---|---|---|
| 422 | `validation_error` | blank title, or an objective under 10 characters |

Starting a run can fail synchronously rather than queueing something that cannot start:

| Status | Code | Cause |
|---|---|---|
| 409 | `workflow_not_runnable` | no provider, or no usable provider |
| 409 | `run_already_active` | a run for this workflow is not terminal |
| 409 | `spend_cap_reached` | today's spend reached `AURON_DAILY_TOKEN_CAP` |
| 429 | `rate_limited` | burst limit on the run endpoint; `details.retry_after_s` |

```bash
curl -s -X POST http://127.0.0.1:8000/api/workflows/$WF/run \
  -H "Idempotency-Key: $(uuidgen)" -H "Content-Type: application/json" -d '{}'
```

The `Idempotency-Key` is not ceremony: a double-clicked Run button would otherwise spend
the budget twice. Reusing a key returns the existing run with `created: false`.

A follow-up turn in an existing conversation sends the message it answers:

```bash
curl -s -X POST http://127.0.0.1:8000/api/workflows/$WF/run \
  -H "Idempotency-Key: $(uuidgen)" -H "Content-Type: application/json" \
  -d '{"message": "What about queueing delay at the uplink?"}'
```

The workflow is the conversation and each run is one turn. `message` is stored on the run
as `request_text` (the raw text the chat shows) and is composed with the previous answer
into the objective the agents run — the earlier answer stays on its own run. A blank
message is not a turn and is treated as an ordinary run of the workflow objective.

## Reading a run

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/runs` | all runs for the account, paginated |
| `GET` | `/api/runs/{id}` | run, steps, sources, findings, reviews, approvals, warnings |
| `GET` | `/api/runs/{id}/events/replay` | **a bare list** of events, oldest first |
| `GET` | `/api/runs/{id}/events` | SSE stream |
| `POST` | `/api/runs/{id}/cancel` | 202; cancellation is cooperative |
| `POST` | `/api/runs/{id}/approval` | 202; `{decision, note, revision_draft_hash}` |
| `GET` | `/api/runs/{id}/export?format=md\|json\|docx\|pdf\|pptx\|xlsx` | a document, not a JSON view |

### Export formats

| Format | Type | What the reader gets |
|---|---|---|
| `md` | `text/markdown` | the canonical document |
| `json` | `application/json` | the full record, events included |
| `docx` | `…wordprocessingml.document` | the document as Word: real headings, tables, a footer |
| `pdf` | `application/pdf` | the same document, A4, page-numbered, links live |
| `pptx` | `…presentationml.presentation` | the answer and evidence as a widescreen deck |
| `xlsx` | `…spreadsheetml.sheet` | the run as data: one sheet per table |

All six are built from the same payload, so no format can quietly omit a section another
one prints. Word, PDF, and PowerPoint share a single outline — a list of blocks rendered three
ways — for the same reason.

Two constraints worth knowing:

- **The PDF uses the fourteen standard fonts**, so no font file ships with the app and the
  file opens anywhere. Those fonts cover Latin-1 only: `→` and `✓` are transliterated,
  and a character with no obvious equivalent renders as `?` rather than failing the export
  in the middle of a download. Run ids, model names and URLs are all ASCII, so this only
  bites on prose a model decorated.
- **Excel keeps values as values** — tokens are numbers you can sum, timestamps are ISO-8601
  (`2025-11-23T12:14:58Z`), the header row is frozen and filterable, and the draft is one row
  per block rather than a single 5,000-character cell.

An unknown format is a `422`; another account's run is a `404`, like every other route.

`GET /api/runs/{id}` returns `final_output`, the deliverable markdown (or the draft, when the
run is parked — check `awaiting_approval` and `status` before calling it finished), plus
`findings[]` shaped as `{kind, severity, detail, claim, source_ids}`.

### The stream

```
event: step.started
id: 42
data: {"id":"...","type":"step.started","created_at":"...","payload":{...}}

```

- `Last-Event-ID` replays from `agent_events` before joining the live bus.
- A client too far behind receives `resync` instead of a gap; refetch the run.
- `:heartbeat` comment frames arrive every `SSE_HEARTBEAT_SECONDS` so proxies keep the
  connection open.
- The terminal event (`run.completed`, `run.completed_with_findings`, `run.failed`,
  `run.cancelled`) is the signal to refetch authoritatively. The stream is a convenience;
  the database is the record.

### Approval

```bash
# draft_hash comes from GET /api/runs/$RUN while the run is awaiting approval.
curl -s -X POST http://127.0.0.1:8000/api/runs/$RUN/approval \
  -H "Content-Type: application/json" \
  -d "{\"decision\":\"revise\",\"note\":\"Add the 2026 compliance deadline.\",\"revision_draft_hash\":\"$DRAFT_HASH\"}"
```

`approve` ships the stored draft unchanged. `revise` re-enters the writer with the note, and
cannot exceed the plan's revision budget — it warns and delivers instead. `reject` fails the
run with `human_rejected`. A `revise` or `reject` with no note is 422.

`revision_draft_hash` is required once the run has a draft: it must equal the `draft_hash`
returned by `GET /api/runs/{id}`. Omitting it is 422 `validation_error`; naming a different
draft is 409 `conflict`. This stops an open page, or a caller that never read the draft, from
approving bytes it did not identify. A second decision on the same run is 409
`approval_not_pending`.

## Evaluations

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/evals` | stored reports, newest first |
| `GET` | `/api/evals/{id}` | one report; 404 for another account's |

Read-only: the suite runs from the CLI (`python -m app.eval.cli`), because a five-task
evaluation costs real money and should be an explicit act, not a button.

## Skills

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/skills` | built-in `SKILL.md` playbooks plus the account's custom skills |
| `POST` | `/api/skills` | create a custom skill (`slug`, `name`, `description`, `default_mode`, `instructions`) |
| `PATCH` | `/api/skills/{id}` | update or enable/disable a custom skill; 404 for another account's |
| `DELETE` | `/api/skills/{id}` | delete a custom skill; 204 |
