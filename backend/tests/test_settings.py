"""Settings behaviour (plan 6.4): production must fail fast, development must not."""

from __future__ import annotations

import os

import pytest
from pydantic import ValidationError

from app.core.settings import Settings

SECRETS = {
    "auron_secret_key": "fernet-key-placeholder",
    "auron_jwt_secret": "jwt-secret-placeholder",
    "auron_admin_password_hash": "$argon2id$v=19$m=65536,t=3,p=4$hash",
}

_ENV_PREFIXES = ("AURON_", "MODEL_", "MAX_")
_ENV_EXACT = {"DATABASE_URL", "TAVILY_API_KEY", "FALLBACK_POLICY"}


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip application variables so these tests describe configuration, not the host.

    `_env_file=None` only disables .env reading; pydantic-settings still reads
    os.environ. That difference made CI fail: it exports AURON_SECRET_KEY and
    AURON_JWT_SECRET, so the production test found only the password hash missing and
    reported one variable instead of three.
    """
    for name in list(os.environ):
        if name.startswith(_ENV_PREFIXES) or name in _ENV_EXACT:
            monkeypatch.delenv(name, raising=False)


def build(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_development_starts_without_credentials():
    settings = build()

    assert settings.is_production is False
    settings.validate_for_startup()


def test_production_refuses_to_start_without_secrets():
    settings = build(auron_env="production")

    with pytest.raises(RuntimeError) as excinfo:
        settings.validate_for_startup()

    message = str(excinfo.value)
    assert "AURON_SECRET_KEY" in message
    assert "AURON_JWT_SECRET" in message
    assert "AURON_ADMIN_PASSWORD_HASH" in message


def test_production_starts_with_all_secrets():
    # A database credential is part of "all secrets": it left the DSN and became its own
    # variable in Phase 7, so a deployment can no longer forget it silently.
    settings = build(auron_env="production", postgres_password="secret", **SECRETS)

    settings.validate_for_startup()


def test_unknown_fallback_policy_is_rejected():
    with pytest.raises(ValidationError):
        build(fallback_policy="always")


def test_budget_defaults_match_the_plan():
    settings = build()

    assert settings.max_steps == 12
    assert settings.max_revision_rounds == 2
    assert settings.max_tokens_per_workflow == 200_000
    assert settings.fallback_policy == "connection_only"


def test_the_daily_spend_cap_reads_the_documented_variable(monkeypatch: pytest.MonkeyPatch):
    """A cap nobody can set is not a cap.

    `Settings` has no `env_prefix`, so the environment name is the field name upper-cased.
    Every document said `AURON_DAILY_TOKEN_CAP` while the field was `daily_token_cap`, which
    would have shipped a deployment guardrail that silently read nothing.
    """
    monkeypatch.setenv("AURON_DAILY_TOKEN_CAP", "4242")
    assert Settings(_env_file=None).auron_daily_token_cap == 4242

    monkeypatch.delenv("AURON_DAILY_TOKEN_CAP")
    assert Settings(_env_file=None).auron_daily_token_cap == 0


def test_the_stall_window_clears_the_run_budget():
    """A run may legitimately spend its whole wallclock budget inside one step, so the
    watchdog must not cut a slow run short. The floor keeps short budgets sensible."""
    assert build(max_wallclock_seconds=900).run_stall_seconds == 1800
    assert build(max_wallclock_seconds=7200).run_stall_seconds == 14_400
    assert build(auron_run_stall_seconds=300).run_stall_seconds == 300


def test_every_documented_variable_is_a_real_setting():
    """The template and the code must not drift apart.

    `.env.example` is the file a deployer copies. A variable in it that `Settings` never
    reads is worse than a missing one: it looks configured.
    """
    from pathlib import Path

    template = Path(__file__).resolve().parents[2] / ".env.example"
    documented = {
        line.split("=", 1)[0].strip()
        for line in template.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    }
    known = {name.upper() for name in Settings.model_fields}
    # Variables read by Compose or the shell rather than by the app itself.
    external = {"AURON_DB_USER", "AURON_DB_NAME"}
    unknown = documented - known - external
    assert unknown == set(), f"documented but never read: {sorted(unknown)}"


def test_the_dsn_is_assembled_from_parts_when_no_url_is_given():
    """A password belongs in a variable, not inside a URL.

    Supplying `AURON_DB_PASSWORD` rather than a full DSN keeps the credential out of any URL
    written in a config file — and a secret scanner is right to flag
    `postgresql://user:${PASSWORD}@host`, which is what this replaced.
    """
    settings = Settings(
        _env_file=None,
        auron_db_user="auron",
        postgres_password="secret",
        auron_db_host="db",
        auron_db_port=5432,
        auron_db_name="auron",
    )
    assert settings.database_url == "postgresql+asyncpg://auron:secret@db:5432/auron"


def test_a_generated_password_survives_the_dsn():
    """`openssl rand -hex` is safe, but a password a person chose may not be.

    `@` splits the host, `:` splits the port, `/` splits the database. All three must be
    percent-encoded or the connection fails with a message about the host.
    """
    from urllib.parse import unquote

    settings = Settings(_env_file=None, postgres_password="p@ss:word/1", auron_db_host="db")
    assert settings.database_url == "postgresql+asyncpg://auron:p%40ss%3Aword%2F1@db:5433/auron"
    assert unquote("p%40ss%3Aword%2F1") == "p@ss:word/1"


def test_an_explicit_url_wins_over_the_parts():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://someone@elsewhere:6000/other",
        postgres_password="ignored",
        auron_db_host="db",
    )
    assert settings.database_url == "postgresql+asyncpg://someone@elsewhere:6000/other"


def test_the_development_default_needs_no_password():
    # docker-compose.yml authenticates on loopback with trust, so the default DSN has none.
    assert Settings(_env_file=None).database_url == (
        "postgresql+asyncpg://auron@localhost:5433/auron"
    )

def test_production_refuses_a_database_without_a_credential():
    """The deployment supplies POSTGRES_PASSWORD rather than a DSN, so this must be checked.

    Before the DSN was assembled from parts, the password lived inside `DATABASE_URL` and
    was impossible to forget. Splitting it out — to keep a credential out of a URL in a
    config file — moves that responsibility here, where it can be tested.
    """
    settings = build(auron_env="production", **SECRETS)
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        settings.validate_for_startup()


def test_production_accepts_either_the_password_or_a_credentialed_dsn():
    with_password = build(auron_env="production", postgres_password="secret", **SECRETS)
    with_password.validate_for_startup()

    with_dsn = build(
        auron_env="production",
        database_url="postgresql+asyncpg://auron:secret@db:5432/auron",
        **SECRETS,
    )
    with_dsn.validate_for_startup()
