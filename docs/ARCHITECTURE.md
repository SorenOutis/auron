# Architecture

Auron is one process serving an HTTP API, plus a static frontend. Everything below is
written down because the alternative — a diagram in someone's head — is how a codebase
stops being explainable.

```
browser
  │  HTTPS
  ▼
nginx (frontend container)          serves the built bundle, proxies /api
  │  http://backend:8000
  ▼
uvicorn + FastAPI                    one process, no --reload, no worker pool
  ├─ /api/auth, /api/providers, /api/workflows, /api/runs, /api/evals
  ├─ services/            ownership checked on every query
  ├─ workflows/engine.py  the graph: nodes, budgets, retries, checkpoints
  ├─ agents/              orchestrator, researcher, analyst, writer,
  │                       fact checker (2 stages), reviewer
  ├─ providers/           ModelProvider protocol + resolver (primary → fallback)
  ├─ search/              SearchProvider protocol; Tavily in production
  └─ db/                  SQLAlchemy 2 async + Alembic
        │
        ├─ PostgreSQL 17   the record: runs, steps, sources, events, findings, approvals
        └─ agent_events    append-only event log, streamed as SSE
```

## Why a single process

Runs execute inside the API process (`asyncio.create_task`), not in a worker queue. That
choice is deliberate for v1 and it costs something:

- **Gained:** one process to deploy, no broker, no serializer between the engine and the
  event bus, and a run that streams to the browser without a hop.
- **Paid:** a restart interrupts in-flight runs, so startup has an orphan-recovery pass that
  fails them with `interrupted` instead of leaving them `running` forever; and concurrency
  is bounded by the process, so two API containers would double the effective run capacity
  while the in-process rate limiter and the SSE bus would each only see half the traffic.

A resumed run after a human approval is the same story: the checkpoint lives on the run row,
so the second process can pick it up, which is why the gate survives a restart.

## The run lifecycle

```
queued → planning → researching → [analysing] → writing
       → [fact_checking] → [reviewing] → [awaiting_approval] → completed
                                                            → completed_with_findings
                                                            → failed
                                                            → cancelled
```

Bracketed nodes are optional and toggled by the plan. The topology itself is compiled in
`workflows/engine.py`; a model cannot add a node, reorder one, or raise a budget. What the
Orchestrator may do is choose which optional branches run — a bad plan degrades the run
instead of endangering it.

Three terminal states, and the third is the point: `completed` means the checks passed,
`completed_with_findings` means the work was delivered with a recorded objection, `failed`
means it was not delivered. Findings are never silently dropped (`workflows/states.py`,
`TERMINAL_STATUSES`).

### Budgets and retries

`Budgets` is built from settings at run start, then **frozen into `workflow_runs.budgets_json`**
so a later settings change cannot retroactively change what a finished run was allowed to do.
The engine checks the wallclock, token, step, source, and retry ceilings at node boundaries,
which is why `tests/integration/test_budgets.py` reaches every ceiling rather than trusting
the code to have one.

Cancellation is cooperative: `POST /runs/{id}/cancel` writes a timestamp, and the engine
looks at it between nodes. Nothing kills a coroutine mid-call — that would leave a provider
request half-written and a step row lying about what happened.

### The human gate

`require_approval: true` on a plan parks the run with a **checkpoint** (`checkpoint_json`)
holding the state the graph needs to continue. `POST /runs/{id}/approval` resumes it:
`_build_resume_graph()` enters at `writer`, so approval ships the stored draft verbatim
instead of re-running research that has already been paid for. `revise` re-enters the writer
with the human's note; `reject` fails the run with `human_rejected`. One gate per run.

## Providers and the fallback policy

`ModelProvider` (`providers/base.py`) is the seam: `complete()` and `complete_structured()`
plus a capability probe. Implementations: `openai_compat` (any OpenAI-compatible endpoint),
`ollama`, and `fake` for tests.

`ProviderResolver` holds a primary and an optional fallback and decides from the **error
class**, not the HTTP status:

| Error class | Falls back |
|---|---|
| `connection`, `timeout`, `rate_limit`, `quota`, `server` | yes (policy-dependent) |
| `prompt_too_long` | yes (always), and never retried on the same provider — a second attempt sends the same oversized prompt |
| `auth`, `invalid_config` | no |
| `schema_validation`, `content_filter` | no |

A fallback is eligible only if the structured-output probe passed — the model must return
valid JSON for a schema, because every agent downstream of the orchestrator depends on it.
When the resolver switches, the run records `fallback_used` and emits `provider.switched`;
a fallback is never silent.

Two rules keep the fallback worth paying for:

- **A fallback is chosen on a different host when one exists.** Selection compares
  `base_url` hosts, because two provider rows behind one aggregator are one route: the pool
  that just answered 502 for the primary answers it for the backup a second later. An
  explicit choice still wins when it is genuinely independent, and is still used when it is
  the only eligible one.
- **A host that just failed is skipped for a few minutes** (`providers/cooldown.py`, keyed by
  host, `connection` for 120 s, `rate_limit` 60 s, `unknown` 90 s, `quota` 600 s). A step
  never buys the same outage twice. The memory is per worker and in-process — no table, no
  migration — and it only ever short-circuits a switch the policy already allows: with
  `fallback_policy=disabled`, or when no fallback is eligible, the primary is tried anyway.

Two facts are recorded separately, because they are different facts:

- `workflow_steps.fallback_triggered` — the engine asked the fallback for this step. Set on
  success *and* on failure, so a run whose primary and fallback both failed shows that it
  tried rather than looking like a primary-only outage. Its `provider.switched` event says
  the fallback was tried and failed too.
- `workflow_runs.fallback_used` — what was delivered came from a provider other than the
  primary. A run that reached for the fallback, failed there, and delivered nothing does not
  claim otherwise.

`tests/integration/test_fallback_policy.py` holds the matrix at the level of a run, with a
fallback that is configured, eligible, and asserted to be untouched where the policy forbids
it: a connection failure still delivers, while an `auth` or `schema_validation` failure ends
the run instead of spending the backup's quota to hide a 401 or repeat a malformed reply.

## Data model

| Table | Holds | Notes |
|---|---|---|
| `users` | one row per account | single-user deployment; ownership still checked on every query |
| `provider_configs` | endpoints, encrypted API keys | any edit invalidates the stored test verdict |
| `workflows` | the task: objective, instructions, plan overrides | |

### Watching a run

The activity view is built from the event stream, grouped by the node that produced each
event: planned chips, the search query and its result count, the sources it retrieved with
their citation labels, the findings the fact check raised, the reviewer's verdict, and the
decision a person took. Steps that have not started yet are shown as pending, because a
plan you cannot see is indistinguishable from a system thinking about something else, and
progress is counted against the plan rather than against step rows — a revision round runs
the same node twice, so counting rows would report "6 of 5".

Before the planner answers there is no honest denominator, so the bar is indeterminate
rather than sitting at 0%.

`src/lib/events.ts` holds a copy of `EventType` for the `EventSource` listeners, and a copy
rots: `tests/test_event_types.py` compares it against the Python enum in both directions.
It exists because `run.completed_with_findings` was missing, which meant the most common
honest outcome left the page claiming to be live.

The objective is resolved at creation, not at plan time: if none is supplied, the title and
instructions are composed into one and *that* is stored. Nothing downstream has to know
there are two ways to author a task, and the record cannot disagree with the prompt.
| `workflow_runs` | status, budgets, plan, tokens, findings, warnings, checkpoint | the record |
| `workflow_steps` | one row per node execution | ordered by the engine-assigned `sequence` |
| `workflow_sources` | retrieved sources, `S1..Sn` | citation labels are assigned here, not by a model |
| `workflow_findings` / `workflow_reviews` / `workflow_approvals` | verification and the gate | findings are code-generated from verdicts |
| `agent_events` | append-only event log | the source for SSE replay and exports |
| `eval_reports` | stored evaluation reports | JSON; read-only API |

Migrations `0001`–`0006`, each with a working `downgrade()` and constraint names set with
`op.f()` so PostgreSQL sees the same name Alembic thinks it created.

## Invariants worth knowing before changing anything

1. **The database is the record; the stream is a convenience.** Events are committed before
   they are published; a reconnecting client replays from `agent_events` by `Last-Event-ID`.
2. **Citations are assigned by code.** The researcher may reference `S1..Sn`; it may not
   invent one. The fact checker's stage 1 audit is mechanical for the same reason.
3. **Models never file their own findings.** Stage-1 validity is code; stage-2 support
   findings are built in code from per-claim verdicts, so a model cannot invent a severity.
4. **Reviewer `approve` cannot survive a high-severity finding** — the code converts it.
5. **The revision ceiling lives in the engine**, not in the prompt.
6. **A disabled primary must not look like an action** — UI rule, enforced in CSS and tests.
7. **Deliverable markdown is untrusted text** — rendered as React children, never as HTML.
8. **Nothing in the test suite touches the network.** Every provider test uses
   `httpx.MockTransport` or `FakeProvider`.
