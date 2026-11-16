"""Provider configuration contracts (plan 6, 9.5, 11).

API keys are `SecretStr` on the way in so an accidental log line or traceback renders
``**********`` instead of the credential. They leave only as a masked suffix.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

ProviderType = Literal["openai", "ollama"]


class ProviderConfigCreate(BaseModel):
    provider_type: ProviderType
    display_name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    model_name: str = Field(min_length=1, max_length=200)
    api_key: SecretStr | None = None
    is_enabled: bool = True
    is_default: bool = False
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    timeout_s: float | None = Field(default=None, gt=0.0, le=600.0)
    max_retries: int | None = Field(default=None, ge=0, le=5)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return cleaned

    @field_validator("display_name", "model_name")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned

    @model_validator(mode="after")
    def require_key_for_openai(self) -> ProviderConfigCreate:
        # Ollama needs no credential; an OpenAI-compatible endpoint is useless without
        # one, and failing here is far cheaper than failing at the first workflow.
        if self.provider_type == "openai" and (
            self.api_key is None or not self.api_key.get_secret_value().strip()
        ):
            raise ValueError("an OpenAI-compatible provider requires an api_key")
        return self

    def configuration(self) -> dict[str, Any]:
        """Only non-secret settings are persisted in configuration_json."""
        return {
            key: value
            for key, value in {
                "temperature": self.temperature,
                "timeout_s": self.timeout_s,
                "max_retries": self.max_retries,
            }.items()
            if value is not None
        }


class ProviderConfigUpdate(BaseModel):
    """Every field optional; omitted means unchanged.

    `api_key` is tri-state: omitted keeps the stored key, a value replaces it, and
    `clear_api_key=True` removes it (needed when switching a config to Ollama).
    """

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    base_url: str | None = Field(default=None, min_length=1, max_length=500)
    model_name: str | None = Field(default=None, min_length=1, max_length=200)
    api_key: SecretStr | None = None
    clear_api_key: bool = False
    is_enabled: bool | None = None
    is_default: bool | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    timeout_s: float | None = Field(default=None, gt=0.0, le=600.0)
    max_retries: int | None = Field(default=None, ge=0, le=5)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return cleaned


class ProviderCapabilitiesOut(BaseModel):
    structured_output: bool = False
    streaming: bool = False
    usage_reporting: bool = False
    model_listing: bool = False


class ProviderConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider_type: ProviderType
    display_name: str
    base_url: str
    model_name: str
    api_key_masked: str | None
    configuration_json: dict[str, Any]
    is_enabled: bool
    is_default: bool
    last_test_at: datetime | None
    last_test_ok: bool | None
    last_test_error: str | None
    last_test_capabilities: ProviderCapabilitiesOut | None
    # Plan 6.3: a provider may serve as a fallback only when its structured output has
    # been verified. Exposed so the UI can explain why a provider is ineligible.
    fallback_eligible: bool
    fallback_ineligible_reason: str | None
    created_at: datetime
    updated_at: datetime


class ProviderTestResult(BaseModel):
    ok: bool
    message: str
    latency_ms: int | None
    capabilities: ProviderCapabilitiesOut | None
    structured_output_verified: bool
    fallback_eligible: bool
    fallback_ineligible_reason: str | None
    model_listing_ok: bool
    models: list[str] = []
