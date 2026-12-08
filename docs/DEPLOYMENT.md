# Deployment

The supported deployment is three containers: PostgreSQL, the API, and nginx serving the
built frontend. `docker-compose.production.yml` is the whole topology; `docker-compose.yml`
is the development backing-service file and is not a deployment.

> **What has actually been run.** The Compose stack was **not** executed while this document
> was written: Docker Desktop on the authoring machine cannot start its engine (no WSL2
> distribution is installed), so `docker compose up` has never run here. What *was* verified
> is listed under [Verification](#verification) — including the real `nginx.conf`, the exact
> uvicorn command from the image, and a production-mode API behind TLS. The commands below
> are believed correct but the first `up` is yours.

## What you need

- Docker Engine with Compose v2.24 or newer (the file uses `env_file: required: false`).
- A domain and TLS if anyone other than you will reach it: the session cookie is `Secure`
  in production, so plain HTTP leaves every login broken.
- A model endpoint that passes the structured-output probe (see [Providers](#providers)).
- A Tavily API key, or accept `search_unavailable` on every run.

## First deploy

```bash
git clone https://github.com/SorenOutis/auron.git && cd auron
cp .env.production.example .env.production    # gitignored
```

Fill in `.env.production` — the password lives there, not in the Compose file, because a
`*_PASSWORD:` line in committed configuration is what secret scanners are for. At minimum:

```bash
openssl rand -hex 24                                             # POSTGRES_PASSWORD
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # AURON_SECRET_KEY
openssl rand -hex 32                                             # AURON_JWT_SECRET
uv run python -c "from argon2 import PasswordHasher; print(PasswordHasher().hash('your-password'))"  # AURON_ADMIN_PASSWORD_HASH
```

Those two Python one-liners need the backend's environment: run them from `backend/` with
`uv run`, or from a `python -m venv` that has `cryptography` and `argon2-cffi`.

Then:

```bash
docker compose -f docker-compose.production.yml up -d --build
docker compose -f docker-compose.production.yml ps        # wait for (healthy)
curl -s http://localhost:8080/api/health
```

Migrations run inside the backend container's entrypoint before uvicorn starts, so `ps` shows
the backend as healthy only after the schema is current.

Open `http://<host>:8080`, sign in with `AURON_ADMIN_EMAIL` and the password you hashed, and
add a provider within the app — credentials belong in the Providers screen, not in `.env`.

## Putting TLS in front

Two acceptable shapes:

1. **Reverse proxy on the host** (Caddy, nginx, Traefik) terminating TLS for your domain and
   forwarding to `127.0.0.1:8080`. Set `AURON_PUBLIC_ORIGIN=https://your.domain` and publish
   the port on loopback only: `"127.0.0.1:${AURON_HTTP_PORT:-8080}:8080"`.
2. **TLS added to the bundled nginx**, with your certificate mounted at
   `/etc/nginx/certs/` and an `ssl` server block. The shipped `frontend/nginx.conf` is a
   plain-HTTP server block on 8080 for exactly this reason — TLS terminates in front of it.

Either way the API is reachable only through nginx on `/api`, which is what keeps the cookie
same-origin.

## Providers

Auron calls any OpenAI-compatible endpoint, plus a local Ollama if you have one. Configure
both from the app's Providers screen:

1. Add the endpoint (`base_url`, model, API key). The key is encrypted with
   `AURON_SECRET_KEY` before it is stored and never returned by the API.
2. Press **Test**. This makes a real call *and* a structured-output probe. A provider is
   eligible as a fallback only if the probe passes.
3. Add a second provider if you want fallback. Policy: `FALLBACK_POLICY=connection_only` by
   default — network and timeout failures switch, auth and schema failures do not.

Two things worth knowing, both learned by doing this against a real gateway:

- **A model that answers with a tool call instead of content is not a bad-JSON model.** The
  test says so in the message, because the fix is at the gateway, not the prompt.
- **Agent-style models are usually wrong for this job.** Endpoints that attach their own
  tools to every call will hijack a schema request. A plain instruct model is what a
  workflow engine needs.

### Ollama on the host

Not part of this Compose file, deliberately: a container competing for the CPU that answers
its requests defeats the purpose, and GPU passthrough is a deployment of its own.

```bash
# on the host
ollama serve                                   # listens on 127.0.0.1:11434
ollama pull llama3.1:8b
```

Then add a provider with type `ollama` and `base_url`:

- **Linux:** `http://host.docker.internal:11434` plus a host-gateway entry on the backend
  service:

  ```yaml
  extra_hosts:
    - "host.docker.internal:host-gateway"
  ```

- **macOS / Windows:** `http://host.docker.internal:11434` works without changes.

`OLLAMA_HOST=0.0.0.0:11434` is required if the container must reach it and the loopback
binding is not visible from the container network — a real security decision, since it
exposes the model to your LAN.

## Operating it

```bash
# logs
docker compose -f docker-compose.production.yml logs -f backend

# backup (the database is the record; nothing else needs backing up)
docker compose -f docker-compose.production.yml exec db \
  pg_dump -U auron auron | gzip > auron-$(date +%F).sql.gz

# restore
gunzip -c auron-2026-01-01.sql.gz | docker compose -f docker-compose.production.yml exec -T db \
  psql -U auron -d auron

# upgrade
git pull
docker compose -f docker-compose.production.yml up -d --build     # entrypoint migrates

# roll back a release
git checkout <previous-tag>
docker compose -f docker-compose.production.yml up -d --build
```

**Restarts interrupt runs.** The engine executes inside the API process, so a restart fails
in-flight runs rather than resuming them; startup's orphan-recovery pass marks them
`failed` / `interrupted` so nothing sits `running` forever. A run parked at the human gate is
the exception — its checkpoint is on the run row, so it survives a restart and can be decided
later.

**A run that stops moving is failed, not left thinking.** Startup recovery only helps after a
restart; a task that deadlocks or vanishes while the process stays up would otherwise sit
`running` forever. A sweep runs once a minute and fails any non-terminal run whose newest
recorded activity is older than `AURON_RUN_STALL_SECONDS` — by default twice
`MAX_WALLCLOCK_SECONDS`, and never less than 30 minutes. A run parked at the gate is exempt
for as long as its checkpoint exists, because that wait is the reader's, not the run's.

**Migrations are forward-only in practice.** Each one has a `downgrade()`, and
`tests/integration` runs them, but a rollback that discards a column discards its data. Back
up before upgrading.

### Upgrading to 0.1.0

`0009_one_active_run` refuses to create its partial unique index while a workflow has more
than one live run. The migration resolves that case by keeping the newest run and failing
the older ones as `interrupted`, but the cleanup is one-way. If this database has been
running a pre-0.1 build, inspect it before the upgrade:

```sql
SELECT workflow_id, count(*) AS live_runs
FROM workflow_runs
WHERE status NOT IN ('completed', 'completed_with_findings', 'failed', 'cancelled')
GROUP BY workflow_id
HAVING count(*) > 1;
```

No rows means the index applies cleanly. Rows mean the named workflows will lose every
live run except the newest; back up first, and decide whether that is the outcome you want
before running `docker compose ... up -d --build`. A run parked at `awaiting_approval` is
counted as live on purpose, because it still owns the checkpoint that a decision resumes.

The image applies migrations before uvicorn starts. Watch the backend log through the first
start after an upgrade; a migration failure leaves the container unhealthy rather than
serving on an old schema.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Container restarts with `Refusing to start in production without: ...` | A secret in `.env.production` is empty. The message names which. |
| Backend restarts with `Refusing to start in production without: POSTGRES_PASSWORD` | `POSTGRES_PASSWORD` is missing from `.env.production`. Production will not run against a passwordless database. |
| Login succeeds, then every request is 401 | Served over plain HTTP: the cookie is `Secure` in production. Terminate TLS. |
| Runs fail with `search_unavailable` | `TAVILY_API_KEY` is unset or rejected. The message names the variable. |
| Runs fail with `provider_connection` | Nothing is listening at the provider `base_url` from *inside* the container. `host.docker.internal`, not `localhost`. |
| Provider test fails with "did not return valid JSON" | The model, or the gateway. Try a plain instruct model; the message distinguishes a tool call from bad JSON. |
| `409 workflow_not_runnable` | No enabled provider, or none eligible. Run the test on one. |
| `409 spend_cap_reached` | Today's tokens reached `AURON_DAILY_TOKEN_CAP`. Resets at 00:00 UTC. |
| Stream stalls behind a proxy | `proxy_buffering off` on `/api/`; the shipped nginx config sets it. |
| Frontend loads, API 404s | The `/api` location is missing, so the SPA fallback answered `/api/health` with HTML. |

## Verification

The list below is what was actually executed while writing this, so you can repeat it:

```bash
# 1. The Compose file parses and refuses to start without a password.
POSTGRES_PASSWORD=x docker compose -f docker-compose.production.yml config
#    It also never contains a DSN with a password inside it: the app assembles
#    postgresql+asyncpg://user:password@host:port/db from AURON_DB_* at startup.

# 2. Production mode refuses to boot without secrets, and boots with them.
AURON_ENV=production uv run python -c "
from app.core.settings import Settings
Settings(auron_secret_key='', auron_jwt_secret='', auron_admin_password_hash='').validate_for_startup()"

# 3. The image's exact server command, with production settings, against a real database.
AURON_ENV=production uv run uvicorn app.main:app --host 127.0.0.1 --port 8001 \
  --proxy-headers --forwarded-allow-ips '*'
curl -s http://127.0.0.1:8001/api/health
# -> {"status":"ok",...} and Set-Cookie carries Secure; HttpOnly; SameSite=lax

# 4. The real frontend/nginx.conf in a running nginx 1.29, serving the real `npm run build`
#    output, proxying to that API over TLS with a self-signed certificate.
curl -skI https://localhost:18443/         # CSP, nosniff, X-Frame-Options, Cache-Control
curl -sk  https://localhost:18443/api/health

# 5. A browser through that nginx: login, create a workflow, watch the run stream, reach
#    a terminal status. 9/10 assertions passed, one of which was the test's own bug.
```

That run produced a real deliverable through the deployed path: six sources, a
`completed_with_findings` status, and 15 346 input / 1 830 output tokens. Screenshot:
`docs/phase7-deployed-run.png`.

The screenshot also catches a defect on its way out: the warnings panel reads
`planner validation detail: - objective_restated: Field required`, meaning the planner's
answer was thrown away and the default full plan ran instead. `Plan.objective_restated` was
the only required field and it is decoration — the researcher already falls back to the
objective — so one omitted key discarded a valid decision about which branches to run. It is
optional now, filled in from the objective when the model omits it. The screenshot is kept
as it was, because "the deployed path found a bug on the first try" is the reason to deploy
one.

### Known limitations of this release

- **Links use the hash.** Conversations, records and settings pages are addressable
  (`#/chat/<id>`, `#/record/<id>`, `#/providers`, `#/evals`) and back/forward work. A
  `#` was chosen over path routing on purpose: a hash needs no server rewrite rule, so the
  links already work behind any static host, including one that 404s on unknown paths.
- **One API process.** The rate limiter and event bus are in-process. Two containers behind
  the same nginx would double the effective limits and split the stream.
- **Migrations run on container start.** Fine for one instance; two starting at once would
  race for the Alembic lock.
- **Runs are not queued.** A restarted container fails what it was running. A job queue is a
  v2 concern.
