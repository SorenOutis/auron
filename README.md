![Uploading AURUN Logo.png…]()

# Auron

Multi-agent AI workflow platform. A user submits a research or analysis task in the
browser; a team of specialized agents (Orchestrator, Research, Analyst, Writer, Fact
Checker, Reviewer) works through it under explicit budgets, with every step attributed
to the provider and model that produced it, and with visible, logged provider fallback
between an OpenAI-compatible API and a local Ollama runtime.

Full specification: [`auron_project_plan.md`](./auron_project_plan.md).

## Status

Phases 0–7 are complete: the provider layer, the orchestration core, live monitoring, the
review and verification chain, the human approval gate, the evaluation suite, and a
deployable release with documentation.

| Area | State |
|---|---|
| Repo layout, tooling, lint, tests | Done |
| Settings, error taxonomy, secret redaction | Done |
| Provider protocol (`ModelProvider`) | Done |
| OpenAI-compatible provider | Done, 9 tests |
| Ollama provider | Done, 9 tests |
| `FakeProvider` + failure injection | Done |
| Fallback resolver with policy matrix | Done, 12 tests |
| Structured-output probe (fallback eligibility) | Done |
| FastAPI app, `/api/health`, error handlers, request IDs | Done |
| SQLAlchemy models + Alembic migrations | Done, applied to PostgreSQL 17 |
| Single-user auth (Argon2 + JWT cookie), seeded account | Done, 24 tests |
| Provider credential encryption (Fernet) | Done |
| Provider settings API + page | Done |
| Search tool (`SearchProvider`, Tavily, fake corpus) | Done, 27 tests |
| Workflow tables, runs, steps, sources (migration `0002`) | Done |
| LangGraph orchestration (Orchestrator → Research → Writer) | Done |
| Budgets, retries, cooperative cancellation, orphan recovery | Done |
| Workflow create/run/read API + workflow page | Done |
| Event log (`agent_events`) + in-process bus | Done |
| SSE stream with `Last-Event-ID` replay | Done, 13 end-to-end tests |
| Live monitor: activity timeline, progress against the plan | Done |
| Export: Markdown, JSON, Word, PDF, Excel | Done |
| Run history across workflows | Done |
| Analyst: themes, contradictions, gaps | Done |
| Fact checker, two stages: mechanical then model | Done, 7 tests |
| Reviewer with three verdicts, bounded revisions | Done, 4 tests |
| `completed_with_findings` as a real outcome | Done |
| Findings and verdicts in the UI, export, and API | Done |
| Human approval pause, resume from a checkpoint | Done |
| Golden set of 5 tasks with rubrics | Done |
| Mechanical checks, judged items, suite metrics | Done, 25 tests |
| Evaluation report storage + reporting view | Done |
| Full E2E suite: task → gate → approval → export | Done |
| Budget and rate-limit verification | Done, 10 tests |
| Daily spend cap for a public deployment | Done, 3 tests |
| Production Compose file, Dockerfiles, nginx config | Done — see the caveat below |
| Architecture, API, configuration, deployment, evaluation docs | Done |

**Backend:** 375 offline tests + 114 live-database integration tests pass.
**Frontend:** 80 component tests pass, TypeScript build clean.
Neither suite touches the network.

### What a run does today

`POST /api/workflows/{id}/run` queues a run and executes it outside the request:
an Orchestrator plans the task against a fixed graph, a Research step retrieves sources
through the search tool and labels them `S1..Sn`, and a Writer drafts the deliverable
citing only those labels. Every step records the provider row, model, tokens, latency,
retry count, and any fallback switch.

### What "reviewed" means here

Five agents, and only two of them are allowed to change what the reader sees:

```
orchestrator → research → analyst → writer → fact check → reviewer
                            ↑                                  |
                            └────────── revise (≤ 2) ──────────┘
```

The fact check is deliberately two different things. **Stage one is code**: every `[S7]`
in the draft is resolved against the source rows this run actually stored, so a citation
that does not exist is a finding no model can talk away. **Stage two is a model**: it
reads each claim next to the source it cites and says whether that source supports it,
which is a judgement and is labelled as one wherever it appears.

The reviewer returns `approve`, `revise`, or `reject` and nothing else. `revise` sends
the draft back to the writer with its notes as a structured list, up to
`max_revision_rounds`. Reaching the limit is not success and not failure: the run ends as
**`completed_with_findings`**, the deliverable ships, and every unresolved finding stays
attached to the run, the page, and the export. A model that approves past a high-severity
finding has its verdict changed to `revise` in code — the mechanical check outranks the
opinion.

### Stopping for a person

A plan can require approval (`require_approval`), and then the run parks after verification
instead of finishing:

```
… → review → [ parked: awaiting_approval ] → approve → deliver
                                           → revise  → writer.r1 → fact check → review
                                           → reject  → failed (human_rejected)
```

The checkpoint is the run row, not process memory: LangGraph could hold this in a
`MemorySaver`, but the point of the gate is that a person answers *later*, so the graph
state is frozen into `workflow_runs.checkpoint_json` and a decision resumes from it in
whatever process is alive then — including after a restart, which is why recovery leaves a
parked run alone and only fails one whose resume was already interrupted.

What the gate cannot do: buy a revision round the plan did not budget for, approve past a
mechanical citation finding, or open twice for the same run. A revision request or a
rejection carries a note — "make it better" is not an instruction, and a rejection with no
reason is not a review.

The planner also cannot grant itself work. Every plan carries an `allowed_actions` policy,
injected into the prompt so a plan is proposed within it and enforced after parsing so one
that asks for more is accepted and then run with that branch switched off and the refusal
logged. The field is hidden from the schema the model fills: a policy the model can widen
constrains nothing.

![approval gate](docs/phase7-real-gate.png)

The gate above is a real run against a real model that decided the output needed a human:
the objective said the notice would go out under the utility's name, so the planner set
`require_approval`, the writer refused to invent facts about the utility and produced a
template, the fact checker filed a medium finding for a draft with no citations, and the run
stopped with 14 686 tokens already spent rather than spending the rest. Approving it shipped
the stored draft unchanged — the hash of the text before the decision and after delivery is
the same string.

### Measuring rather than asserting

`backend/app/eval/` holds a golden set of five tasks, each chosen because it breaks a
different thing: a number that must be exact, a disagreement that must not be resolved by
fiat, a gap that must be admitted, a regime that changed recently, and three quantities that
must be made comparable. Running the suite produces a stored report:

```bash
cd backend
uv run python -m app.eval.cli --label baseline          # five real runs + rubric judging
uv run python -m app.eval.cli --label probe --task evidence-gap --no-judge
```

Each task is a real workflow and a real run — the suite drives the product rather than
calling the agents directly, because a suite that skips the run lifecycle keeps passing
after the lifecycle breaks.

**Checks come in two kinds, and the order matters.** Mechanical items are code: citation
resolution, source count, distinct publishers, length, high-severity findings. Judged items
cost one model call each and return 0, 1, or 2 with a sentence of reason. The judge is the
same model that wrote the draft, which is a real limitation — so every report says so.

The first baseline, against a real gateway:

| Task | Status | Score | What it caught |
|---|---|---|---|
| `regulatory-threshold` | completed | 100 | — |
| `contested-evidence` | completed_with_findings | 88 | named confounding, not abstainer bias |
| `evidence-gap` | completed | 100 | — |
| `fast-moving` | **failed** (`reviewer_rejected`) | 83 | gave a transition date its sources did not support |
| `numerical-comparison` | completed_with_findings | 86 | two of three sources quantified, not three |

Mean **91.3**, 4/5 tasks meeting expectations, 100% of mechanical items, 142k tokens in.
The failure is the useful row: the reviewer rejected a confident draft that had invented a
deadline, and the report says exactly that instead of hiding it in an average.

Run three times — once through the gateway's routing alias, twice pinned to a single model —
the mean landed at 91.3, 96.7 and 97.5, while individual tasks moved by up to 17 points with
nothing changed. The mean is usable; a one-run, one-task improvement is not.

![evaluation report](docs/phase6-evals.png)

Full report: [`docs/phase6-baseline.md`](docs/phase6-baseline.md). Two numbers that would
make it look better are deliberately absent: a failed run still counts in the mean (dropping
it improves the score when the product gets worse), and a task that fell back to another
provider is labelled rather than quietly averaged in.

### Watching a run

Every step writes rows to `agent_events` as it happens, and
`GET /api/runs/{id}/events` streams them as SSE. The stream is a convenience, not the
record: reconnecting with `Last-Event-ID` replays from the database, a client that falls
behind is told to `resync` instead of being handed a gap, and the page refetches the run
record on every terminal event. `GET /api/runs/{id}/export?format=md|json|docx|pdf|pptx|xlsx` produces a
document — the JSON one includes the event log, so an export is auditable on its own.

Two things are deliberately loud rather than silent:

- A **missing `TAVILY_API_KEY`** fails the research step with `search_unavailable` and
  the missing variable named, instead of producing a sourceless draft.
- A plan that selects an agent this build does not implement yet (analysis, fact check,
  review) has that branch **switched off and reported** rather than ignored.

Run the workflow API without any provider configured and starting a run returns `409
workflow_not_runnable`; point it at an unreachable endpoint and the run fails with
`provider_connection` after its retry budget, with the step record showing the attempts.

## Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (installed via `winget install astral-sh.uv`)
- PostgreSQL 17 as a Windows service on port **5432** (service `postgresql-x64-17`)
- Ollama — optional, only needed to exercise the local provider against a real model
- Docker — optional for development; `docker-compose.yml` publishes a second Postgres on
  **5433**, bound to loopback, for machines that prefer containers. It authenticates with
  `trust` because it is a local throwaway instance, so no database password exists in the
  repository. For a real deployment see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Documentation

| Document | What it answers |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | how the pieces fit, and why runs execute in the API process |
| [`docs/API.md`](docs/API.md) | every endpoint, the error taxonomy, the SSE contract |
| [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) | every environment variable and what breaks without it |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | production Compose, TLS, backups, upgrades, troubleshooting |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | the golden set, the scoring rules, what the suite cannot measure |

## Deployment

Three containers: PostgreSQL, the API, and nginx serving the built bundle and proxying
`/api` on the same origin, so the session cookie never crosses sites.

```bash
cp .env.production.example .env.production     # generate the four secrets it names
docker compose -f docker-compose.production.yml up -d --build
curl -s http://localhost:8080/api/health
```

Migrations run from the backend entrypoint before uvicorn starts, so the container reports
healthy only once the schema matches the code. In production the app **refuses to boot**
without `AURON_SECRET_KEY`, `AURON_JWT_SECRET`, and `AURON_ADMIN_PASSWORD_HASH`, and the
session cookie is `Secure` — a plain-HTTP deployment has broken logins by design.

**A deployed URL needs `AURON_DAILY_TOKEN_CAP`.** The per-run budgets bound one run; nothing
else bounds the next twenty. At the ceiling, starting a run returns `409 spend_cap_reached`
naming the cap and the day's spend, and creates no run.

**The Compose stack has not been run.** Docker's engine cannot start on the machine this was
written on (no WSL2 distribution is installed), so `docker compose up` was never executed
here. Everything around it was: the Compose file parses and refuses a missing password, the
image's exact uvicorn command runs in production mode against a real database and returns a
`Secure` cookie, and the real `frontend/nginx.conf` served the real build through nginx 1.29
over TLS while a browser logged in, ran a task, watched the stream, and reached
`completed_with_findings` — 15 346 in / 1 830 out tokens, six sources. Details and the exact
commands are in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md#verification).

![deployed run](docs/phase7-deployed-run.png)

## Quick start

Two terminals:

```bash
# terminal 1 — API
cd backend
uv sync
uv run alembic upgrade head              # creates users + provider_configs
uv run uvicorn app.main:app --reload     # http://127.0.0.1:8000/api/health

# terminal 2 — UI
cd frontend
npm install
npm run dev                              # http://localhost:5173
```

The dev server proxies `/api` to the backend, so the session cookie stays same-origin
and CORS never enters the picture. Open <http://localhost:5173> and sign in.

Development login (seeded from `backend/.env`):

```
email:    admin@auron.local
password: auron-dev-password
```

Tests:

```bash
cd backend  && uv run pytest                # 375 tests, offline, no database required
cd backend  && uv run pytest -m integration # 114 tests against the live PostgreSQL
cd frontend && npm test                     # 80 component tests (vitest + jsdom)
cd frontend && npm run build                # tsc -b + vite build
cd backend  && uv run alembic upgrade head --sql   # render migrations without a database
```

CI combines both backend suites into one branch-coverage report and enforces floors:
**89% total, 90% for the workflow engine, 80% for the workflow service.**

## Verified end-to-end

Run against the live service, not mocked:

```
GET  /api/health              → 200 {"status":"ok","checks":{"database":{"ok":true}}}
POST /api/auth/login (wrong)  → 401 {"error_code":"unauthenticated"}
POST /api/auth/login          → 200 + HttpOnly auron_session cookie
GET  /api/auth/me  (cookie)   → 200 {"id":"9fcd5c77-...","name":"Administrator"}
GET  /api/auth/me  (no cookie)→ 401 {"error_code":"unauthenticated"}
POST /api/auth/logout         → 204, cookie cleared, /me returns 401 again
```

`GET /api/health` returns `200 {"status":"degraded"}` when the database is stopped,
with the failing check named — the API does not refuse to boot.

## Layout

```text
auron_project_plan.md            Technical specification (v1.1)
docker-compose.yml               Postgres on :5433, development only
docker-compose.production.yml    Postgres + API + nginx, the deployment
.env.example                     Development template
.env.production.example          Deployment template
docs/                            architecture, API, configuration, deployment, evaluation
backend/
  Dockerfile                     uv sync --locked, non-root, migrations then uvicorn
  docker/entrypoint.sh           alembic upgrade head, then exec
  alembic/versions/              0001 initial … 0009 one_active_run
  app/
    agents/                      orchestrator, researcher, analyst, writer,
                                 fact_checker (2 stages), reviewer, common
    api/routes/                  health, auth, providers, workflows, runs, evals
    core/                        settings, errors, redaction, security, crypto,
                                 logging, ratelimit
    db/                          base, session, models, seed
    eval/                        golden set, checks, scoring, judge, runner, cli
    providers/                   protocol, openai_compat, ollama, fake, resolver
    search/                      SearchProvider protocol, tavily, fake, sanitize
    services/                    users, providers, workflows, export, evals
    workflows/                   engine (graph, budgets, checkpoints), events, states
  tests/                         offline suite + integration/ (live database)
frontend/
  Dockerfile                     node build → nginx
  nginx.conf                     SPA fallback, /api proxy, SSE without buffering, CSP
  src/
    components/                  AppShell, Markdown (hand-rolled, no raw HTML)
    features/auth/               AuthContext, LoginPage
    pages/                       Dashboard, Workflow, ProviderSettings, Evals
    lib/                         api.ts (typed client), events.ts (SSE)
```

## Environment

Copy `.env.example` to `.env` for development; `.env.production.example` to
`.env.production` for a deployment. Development starts without credentials so a fresh clone
can run the tests; production refuses to start without `AURON_SECRET_KEY`,
`AURON_JWT_SECRET`, and `AURON_ADMIN_PASSWORD_HASH`.

Every variable is documented in [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md), which a
test keeps in sync with `Settings` — a documented variable the app never reads now fails CI.
The ones that decide behaviour:

| Variable | Purpose |
|---|---|
| `AURON_ENV` | `development` / `staging` / `production` |
| `AURON_SECRET_KEY` | Fernet key encrypting stored provider credentials |
| `AURON_JWT_SECRET` | Session cookie signing |
| `AURON_ADMIN_EMAIL` / `AURON_ADMIN_PASSWORD_HASH` | Seeded single-user account |
| `DATABASE_URL` / `AURON_DB_*` | Full DSN, or the parts the app assembles one from |
| `TAVILY_API_KEY` | Research agent search tool |
| `AURON_DAILY_TOKEN_CAP` | Tokens per account per UTC day; `0` disables |
| `MAX_TOKENS_PER_WORKFLOW` / `MAX_WALLCLOCK_SECONDS` | Per-run ceilings |
| `FALLBACK_POLICY` | `disabled` / `connection_only` / `retryable` |

## Design notes worth knowing before extending this

**Provider errors are classified, not guessed.** Fallback is decided from an
`ErrorClass`, and the policy matrix is testable: `AUTH`, `INVALID_CONFIG`, and
`SCHEMA_VALIDATION` never fall back, because switching providers does not fix a bad key
or a bad prompt, and it hides the real failure behind a differently-behaved model.

**Redaction matches key structure, not substrings.** `tokens_out` and `max_tokens` are
measurements, not secrets. A substring rule destroys the usage data the provider layer
exists to record — this was caught by a test, not by review.

**Constraint names in migrations are short, not fully qualified.** Alembic applies the
metadata naming convention (including `ck_%(table_name)s_%(constraint_name)s`) to
`op.create_table`. Passing an already-qualified name yields
`ck_provider_configs_ck_provider_configs_...`. The `uq`/`pk`/`fk` templates do not
include `%(constraint_name)s`, which is why only check constraints are affected. A
regression test renders the migration offline and asserts the name appears once.

**Log filters mutate records only when they redact.** Replacing `msg` with interpolated
text while leaving `args` populated breaks every later formatting pass, and logging
swallows the resulting exception — so the line silently disappears. That bug cost a
startup log line until a test reformatted the same record twice.

**Schema drift is checked against the real database.**
`tests/integration/test_postgres_live.py` runs Alembic's `compare_metadata` between the
models and the migrated schema. Unit tests cannot see this: the migration is hand-written,
so the models and the database can disagree while every offline test passes.

**Fallback eligibility is verified, not assumed.** `verify_structured_output()` performs
a real schema round-trip; a local model that cannot emit valid JSON is refused as a
fallback rather than silently corrupting a run.

**No test touches the network.** Every provider test uses `httpx.MockTransport`;
fallback tests use `FakeProvider` with injected failures. A fallback test that requires
a genuine outage is a fallback test nobody runs.

## Next step

There is no Phase 8 in the plan; the remaining work is the honest version of "v2":

1. **Run the Compose stack somewhere Docker actually works** and fix whatever the first
   `up` reveals. This is the one unexecuted step in the whole project.
2. A **second baseline** of the evaluation suite, to turn a point estimate into a spread.
3. Deferrals that were named rather than hidden: a job queue (v1 executes runs in the API
   process), a client router (deep links do not navigate), cross-user sharing, and
   multi-worker rate limiting.
