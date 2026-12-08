# Changelog

All notable changes to Auron are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-08

The first tagged release. The API and database schema are now covered by an explicit
upgrade contract: read the release notes before deploying over an existing database.

### Added

- A workflow workspace for objectives, instructions, provider selection, and follow-up
  runs in an ongoing conversation.
- The agent pipeline: orchestrator, research, analysis, writer, fact check, and reviewer,
  with per-step budgets, retries, fallback providers, and persisted run records.
- A human approval gate with draft hashes, approval records, revision notes, and a
  line-by-line diff of what changed since the previous draft round.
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

[0.1.0]: https://github.com/SorenOutis/auron/releases/tag/v0.1.0
