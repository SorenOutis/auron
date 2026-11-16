"""Settings behaviour (plan 6.4): production must fail fast, development must not."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.settings import Settings

SECRETS = {
    "auron_secret_key": "fernet-key-placeholder",
    "auron_jwt_secret": "jwt-secret-placeholder",
    "auron_admin_password_hash": "$argon2id$v=19$m=65536,t=3,p=4$hash",
}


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
    settings = build(auron_env="production", **SECRETS)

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
