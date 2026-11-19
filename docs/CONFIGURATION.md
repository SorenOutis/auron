# Configuration

Every knob the application reads, what it does, and what happens when it is wrong.
`Settings` lives in `app/core/settings.py`; the environment name is the field name in
capitals, because there is no `env_prefix`. A test (`tests/test_settings.py`) fails if
`.env.example` documents a variable the application never reads.

Load order: real environment → `.env` in the backend directory → `../.env`. A real
environment variable always wins, which is what makes one image deployable three ways.

## The three that stop production from starting

`AURON_ENV=production` makes these mandatory. The app refuses to boot without them rather
than discovering it at the first provider call:

| Variable | What it is |
|---|---|
| `AURON_SECRET_KEY` | Fernet key encrypting stored provider API keys. `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `AURON_JWT_SECRET` | Session cookie signing key. `openssl rand -hex 32` |
| `AURON_ADMIN_PASSWORD_HASH` | Argon2 hash of the single account's password. `uv run python -c "from argon2 import PasswordHasher; print(PasswordHasher().hash('...'))"` |
| `POSTGRES_PASSWORD` | The database credential, shared with the `db` container. It is not part of `DATABASE_URL` on purpose — see [Database](#database). |

Rotating `AURON_SECRET_KEY` makes every stored provider key unreadable — the providers must
be re-entered. Rotating `AURON_JWT_SECRET` logs everyone out. Neither is a bug.

## Application

| Variable | Default | Effect |
|---|---|---|
| `AURON_ENV` | `development` | `development`, `staging`, or `production`. Only `production` enforces the secrets above and sets `Secure` on the session cookie. |
| `AURON_DEBUG` | `true` | Verbose errors. Leave `false` in production. |
| `AURON_LOG_LEVEL` | `INFO` | Standard library levels. |
| `AURON_FRONTEND_ORIGIN` | `http://localhost:5173` | The only origin CORS accepts. Behind nginx the app is same-origin, so this is the public URL. |
| `AURON_SESSION_TTL_HOURS` | `12` | Cookie lifetime. |
| `SSE_HEARTBEAT_SECONDS` | `15` | Comment frame interval on the run stream; keep it under any proxy idle timeout. |

## Database

| Variable | Default | Effect |
|---|---|---|
| `DATABASE_URL` | empty | Full DSN. When set it wins, and nothing below is read. |
| `AURON_DB_USER` | `auron` | |
| `POSTGRES_PASSWORD` | empty | Shared with the database container. Percent-encoded before it enters the DSN, so `@`, `:`, and `/` in a generated secret do not break it. |
| `AURON_DB_HOST` | `localhost` | `db` inside Compose. |
| `AURON_DB_PORT` | `5433` | 5432 for a native install. |
| `AURON_DB_NAME` | `auron` | |

The password is a variable, not a component of `DATABASE_URL`, on purpose: a credential
pasted into a URL is a credential written down in a config file, and every secret scanner is
right to say so. Compose supplies the parts; the app assembles
`postgresql+asyncpg://user:password@host:port/name` at startup, percent-encoding the password
so `@`, `:` or `/` in a generated secret cannot corrupt it.

In production, a database with no credential is a **startup failure**, not a later
connection error — the same treatment the other secrets get.

Development here uses native PostgreSQL 17 on 5432; `docker-compose.yml` publishes 5433 to
avoid colliding with it.

## Search

| Variable | Default | Effect |
|---|---|---|
| `TAVILY_API_KEY` | empty | Required by the research step. **Absent, the run fails with `search_unavailable` and names the variable** instead of writing a sourceless draft. |

## Providers

| Variable | Default | Effect |
|---|---|---|
| `MODEL_MAX_RETRIES` | `2` | Retries per provider call, shared with the fallback decision. |
| `MODEL_TIMEOUT_S` | `60` | Per-call HTTP timeout. |
| `MODEL_MAX_TOKENS` | `2048` | Output ceiling per call. |
| `FALLBACK_POLICY` | `connection_only` | `disabled`, `connection_only` (network + timeout only), or `retryable` (also rate limit, quota, 5xx). Auth and schema failures never fall back, in any policy. |

## Budgets and spend

Per run. These are frozen into `workflow_runs.budgets_json` at start, so changing them does
not rewrite the limits of a finished run.

| Variable | Default | Effect |
|---|---|---|
| `MAX_STEPS` | `12` | Node executions allowed. |
| `MAX_REVISION_ROUNDS` | `2` | Writer revisions, including human-requested ones. |
| `MAX_STEP_RETRIES` | `2` | Retries inside one step. |
| `MAX_TOKENS_PER_WORKFLOW` | `200000` | In + out, summed over the run. |
| `MAX_WALLCLOCK_SECONDS` | `900` | Wallclock ceiling, checked at node boundaries. |
| `MAX_SOURCES_PER_RUN` | `10` | Sources the researcher may keep. |

Per day, per account:

| Variable | Default | Effect |
|---|---|---|
| `AURON_DAILY_TOKEN_CAP` | `0` | Tokens per UTC day across all runs, in + out. `0` disables. At the ceiling, `POST /run` returns **409 `spend_cap_reached`** naming the cap and today's spend, and no run row is created. |

A public demo needs the daily cap. The per-run budgets bound one run; nothing else bounds
the twenty after it, and a crawler or a forgotten browser tab does not get tired.

## Compose-only variables

Read by `docker-compose.production.yml`, not by the application:

| Variable | Default | Effect |
|---|---|---|
| `POSTGRES_PASSWORD` | none — required | Fails the stack loudly if unset. |
| `AURON_DB_USER` | `auron` | Database role. |
| `AURON_DB_NAME` | `auron` | Database name. |
| `AURON_PUBLIC_ORIGIN` | `http://localhost:8080` | Becomes `AURON_FRONTEND_ORIGIN` inside the container. |
| `AURON_HTTP_PORT` | `8080` | Host port for the frontend container. |

## Frontend

There is nothing to configure. The bundle calls `/api/...` relatively and relies on the Vite
dev proxy or nginx to put the API on the same origin. An absolute API URL would make the
session cookie cross-site and break login, which is why no such variable exists.
