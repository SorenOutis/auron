# Changelog

All notable changes to Auron are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-09

The interface becomes a conversation rather than a dashboard: the run shows what it
actually did, a stalled run stops claiming to work, and every view is addressable. There
are no database changes.

### Added

- A thinking panel above each answer: the plan, the current step, elapsed time, tokens, and
  the parked state at the approval gate. It folds to a receipt when the run settles.
- A sources and usage rail beside the conversation (`xl` and up): turns, tokens in and out,
  the model serving it, and each source read once, with its preview a click away.
- Addressable views — `#/chat/<id>`, `#/record/<id>`, `#/providers`, `#/evals` — with
  working back and forward and a tab title that names the open conversation.
- A stall watchdog: a run that stops reporting progress is failed with the minutes it was
  silent, and the failure appears in the run's stream. The window is
  `AURON_RUN_STALL_SECONDS`, derived from twice the wall-clock budget and never under 30
  minutes.
- A welcome screen that names a provider whose last connection test failed instead of
  showing it as healthy.

### Changed

- The address bar is the navigation state. A deleted conversation is replaced out of the
  history rather than left as a dead link behind the back button.
- "Back to conversation" returns to the record's conversation instead of the dashboard.

### Fixed

- A run whose task died without a process restart no longer sits at "working" forever.

### Upgrade notes

- No database migrations since 0.1.0; this release needs no upgrade step.
- `AURON_RUN_STALL_SECONDS` only needs setting to override the derived window. `0` (the
  default) keeps twice the wall-clock budget, with a floor of 30 minutes.

## [0.1.0] - 2026-12-08

The first tagged release. The API and database schema are now covered by an explicit
upgrade contract: read the release notes before deploying over an existing database.

### Added

- A workflow workspace for objectives, instructions, provider selection, and follow-up
  runs in an ongoing conversation.
- The agent pipeline: orchestrator, research, analysis, writer, fact check, and reviewer,
  with per-step budgets, retries, fallback providers, and persisted run records.
- A human approval gate with draft hashes, approval records, revision notes, and a
  line-by-line diff of any revision requested after the decision.
- Live run monitoring over server-sent events, including replay for late subscribers,
  cancellation, and startup recovery for interrupted runs.
- Markdown, Word, PDF, and Excel exports of a completed deliverable and its sources.
- Provider management with encrypted credentials and a structured-output probe that
  decides fallback eligibility.
- An evaluation harness that runs fixed tasks against a real provider and records which
  model answered and how each task scored.
- A production Compose topology (PostgreSQL, API, nginx) with migrations applied on
  container start.

### Security

- Argon2 password hashing, JWT session cookies, CSRF protection, login rate limiting,
  and per-account daily token caps.
- Provider credentials encrypted with Fernet; API keys are never returned by the API.
- Prompt-injection framing for retrieved sources and secret redaction in logs.
- A partial unique index guarantees at most one active run per workflow, including a
  run parked at the approval gate.

### Changed

- GitHub Actions are pinned to commit SHAs, and Dependabot tracks the action, Python, and
  npm dependency sets weekly.
- CI enforces 89% total backend coverage, 90% for the workflow engine, and 85% for the
  workflow service.
- The frontend lints clean under oxlint; the single disabled rule is documented in
  `frontend/.oxlintrc.json`.

### Upgrade notes

- Back up the database before upgrading. Migrations are forward-only in practice.
- Migration `0009_one_active_run` fails duplicate live runs before it creates the
  one-active-run index. The newest run per workflow survives. Run the duplicate check in
  [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#upgrading-to-010) before deploying if the
  database may already contain concurrent runs.
- No deep links yet: navigation is component state, so refreshing returns to the
  dashboard. Known limitations are listed in
  [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#known-limitations-of-this-release).

[0.2.0]: https://github.com/SorenOutis/auron/releases/tag/v0.2.0
[0.1.0]: https://github.com/SorenOutis/auron/releases/tag/v0.1.0
