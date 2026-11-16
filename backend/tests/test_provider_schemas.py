"""Provider configuration validation and fallback eligibility (plan 6.3, 9.5)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.providers.base import ProviderCapabilities
from app.schemas.provider import ProviderConfigCreate, ProviderConfigUpdate
from app.services.providers import eligibility


def openai(**overrides) -> ProviderConfigCreate:
    payload = {
        "provider_type": "openai",
        "display_name": "Primary",
        "base_url": "https://api.example.com/v1",
        "model_name": "gpt-test",
        "api_key": "sk-placeholder-not-a-real-key",
    }
    payload.update(overrides)
    return ProviderConfigCreate(**payload)


def test_openai_requires_an_api_key():
    with pytest.raises(ValidationError) as excinfo:
        openai(api_key=None)

    assert "api_key" in str(excinfo.value)


def test_blank_api_key_counts_as_missing():
    with pytest.raises(ValidationError):
        openai(api_key="   ")


def test_ollama_needs_no_api_key():
    config = ProviderConfigCreate(
        provider_type="ollama",
        display_name="Local",
        base_url="http://localhost:11434",
        model_name="qwen2.5:7b",
    )

    assert config.api_key is None


@pytest.mark.parametrize("bad_url", ["api.example.com", "ftp://example.com", "  "])
def test_base_url_requires_http_scheme(bad_url: str):
    with pytest.raises(ValidationError):
        openai(base_url=bad_url)


def test_base_url_trailing_slash_is_normalised():
    assert openai(base_url="https://api.example.com/v1/").base_url == "https://api.example.com/v1"


def test_configuration_omits_unset_values_and_never_includes_the_key():
    config = openai(temperature=0.1)

    assert config.configuration() == {"temperature": 0.1}
    assert "api_key" not in config.configuration()


def test_update_is_fully_optional():
    assert ProviderConfigUpdate().clear_api_key is False


def test_update_validates_base_url_when_present():
    with pytest.raises(ValidationError):
        ProviderConfigUpdate(base_url="example.com")


def test_eligibility_requires_a_verified_structured_output():
    verified = ProviderCapabilities(structured_output=True)
    unverified = ProviderCapabilities(structured_output=False)

    assert eligibility(verified) == (True, None)
    eligible, reason = eligibility(unverified)
    assert eligible is False
    assert reason is not None and "JSON" in reason
