# Auron — Phase 0 Audit Baseline

**Audited commit:** `ee817bc` (`origin/main`, post PR #55 and PR #56)  
**Branch created:** `feat/phase0-1-student-identity`  
**Date:** 2027-01-02

## 1. Repository Map (Observed)

### Backend (`backend/app/`)
- **Entrypoint:** `app/main.py` — FastAPI app factory, CORS, `X-Request-ID` middleware, `AuronError` & `RequestValidationError` handlers, lifespan seed + orphan recovery + watchdog task.
- **Routers mounted:**
  - `api/routes/health.py` — liveness/readiness
  - `api/routes/auth.py` — `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`
  - `api/routes/providers.py` — `/api/providers*` (currently gated only by `CurrentUser`)
  - `api/routes/workflows.py` — `/api/workflows*`, `POST /api/workflows/{id}/run`
  - `api/routes/runs.py` — `/api/runs*`, SSE `/events`, cancel, approval, export
  - `api/routes/skills.py` — `/api/skills*`
  - `api/routes/evals.py` — `/api/evals*`
- **SQLAlchemy models (`app/db/models/`):**
  - `user.py`: `User` (`id`, `name`, `email`, `password_hash`, `token_version`, `created_at`, `updated_at`) — no `role`, `status`, or `email_verified_at`.
  - `provider_config.py`: `ProviderConfig` (owned per `user_id`, Fernet `encrypted_api_key`).
  - `workflow.py`: `Workflow`, `WorkflowRun`, `WorkflowStep`, `WorkflowSource`, `AgentEvent`, `WorkflowReview`, `WorkflowApproval`.
  - `skill.py`: `Skill` (5 built-in `SKILL.md` skills + user skills).
  - `eval_report.py`: `EvalReport`.
- **Alembic migrations (`backend/alembic/versions/`):**
  - Head: `0011_skills.py` (`0001_initial` → `0011_skills`).
- **Providers & search:**
  - `providers/base.py`, `openai_compat.py`, `ollama.py`, `fake.py`, `rate_limit.py`, `resolver.py`.
  - `search/base.py`, `tavily.py`, `sanitize.py`, `fake.py`.
- **Workflows & agents:**
  - `workflows/engine.py` (LangGraph fixed graph), `planning.py`, `events.py`, `runtime.py`, `states.py`, `draft_diff.py`.
  - `agents/orchestrator.py`, `researcher.py`, `analyst.py`, `writer.py`, `fact_checker.py`, `reviewer.py`, `common.py`.
- **Services:** `users.py`, `providers.py`, `workflows.py`, `watchdog.py`, `skills.py`, `titles.py`, `evals.py`, `export*.py`.

### Frontend (`frontend/src/`)
- **Routing:** `lib/router.ts` (hash-based router) + `App.tsx`.
- **Auth:** `features/auth/AuthContext.tsx`, `LoginPage.tsx` (sign-in only; no registration or password reset).
- **Pages:** `DashboardPage.tsx`, `WorkflowPage.tsx`, `ProviderSettingsPage.tsx`, `SkillsPage.tsx`, `EvalsPage.tsx`.
- **Shell & UI:** `components/AppShell.tsx`, `CommandPalette.tsx`, `ThemeSwitch.tsx`, `Markdown.tsx`, `chat/*`, `artifacts/*`, `sources/*`.

## 2. Baseline Verification Results
- **Frontend (`npm test`):** `17 passed (17)` test files, `133 passed (133)` tests (`8.18s`).
- **Backend (`uv run ruff check app tests`):** `All checks passed!`.
- **Backend (`uv run pytest -m "not integration" -q`):** recorded in `IMPLEMENTATION_LOG.md`.

## 3. Gaps vs. Student-First Specification
| Spec Area | Observed on `ee817bc` | Severity | Planned Action |
|---|---|---|---|
| Public student registration | Not implemented; single seeded user only | P0 | Phase 1: `POST /api/auth/register` with `role='student'` enforced |
| Email verification & password reset | Not implemented | P0 | Phase 1: `auth_tokens` table + hashed single-use tokens + email service |
| Roles (`student` / `admin`) & account status | No `role`, `status`, or `email_verified_at` on `users` | P0 | Phase 1: migration `0012_student_identity_and_roles.py` + `AdminUser` / `VerifiedUser` deps |
| Provider key isolation | Any authenticated user can call `/api/providers*` | P0 | Phase 1: restrict `/api/providers*` to `AdminUser`; fallback to platform admin providers when running student workflows |
| Internal admin panel | No admin overview, user status management, or audit log | P1 | Phase 1: React `/admin` page + `/api/admin/*` routes + `audit_events` table |
| Research projects & context | Workflows have no `project_id` | P1 | Phase 2 |
| Academic connectors (OpenAlex/Crossref/Semantic Scholar) | Only Tavily web search | P1 | Phase 3 |
| Durable Redis worker queue | Runs execute via `asyncio.create_task` in API process | P1 | Phase 5 |
| Document ingestion & RAG | Not implemented | P1 | Phase 5 |

## 4. Additive Migration Plan (Phase 1)
- Revision `0012_student_identity_and_roles` (revises `0011_skills`):
  1. Add `role` (`'student'` default, CHECK `IN ('student', 'admin')`), `status` (`'active'` default, CHECK `IN ('pending_verification', 'active', 'suspended')`), and nullable `email_verified_at` to `users`.
  2. Backfill existing seeded account(s) to `role='admin'`, `status='active'`, `email_verified_at = COALESCE(email_verified_at, CURRENT_TIMESTAMP)`.
  3. Create `auth_tokens`, `student_profiles`, and `audit_events` tables with indexes and foreign keys.
