import uuid

import pytest
from cryptography.fernet import Fernet

from app.core.crypto import encrypt_secret
from app.core.settings import Settings
from app.db.models import ProviderConfig
from app.services.providers import build_provider

"""The provider factory is the seam between a stored row and a step's attribution.

Every integration test swaps `runtime._provider_factory` for a fake, which means this
wiring has no coverage from the end-to-end suite: attribution can be dropped here and
every run still looks correct. A regression test here was added after a mutation check
showed exactly that — setting `config_id` to None in this function left all 36
integration tests passing.
"""


def _settings() -> Settings:
    # Generated per test so no key material appears in the source at all.
    return Settings(
        _env_file=None,
        auron_secret_key=Fernet.generate_key().decode(),
        auron_jwt_secret="b" * 44,
    )


def _config(provider_type: str) -> ProviderConfig:
    config = ProviderConfig(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        display_name="Test provider",
        provider_type=provider_type,
        base_url="http://127.0.0.1:11434"
        if provider_type == "ollama"
        else "https://api.example.invalid/v1",
        model_name="test-model",
        encrypted_api_key=None,
        configuration_json={},
    )
    return config


@pytest.mark.parametrize("provider_type", ["ollama", "openai"])
def test_build_provider_carries_the_row_id(provider_type: str):
    settings = _settings()
    config = _config(provider_type)

    if provider_type != "ollama":
        config.encrypted_api_key = encrypt_secret("sk-test-key", settings)

    provider = build_provider(config, settings)

    # Without this, every step records provider_config_id=NULL and the run report cannot
    # say which stored configuration produced it.
    assert provider.config_id == config.id
    assert provider.model_name == "test-model"
