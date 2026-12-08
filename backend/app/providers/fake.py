"""In-memory fake provider (plan 14.1).

Every unit and integration test uses this. No test may reach a real API: a suite that
depends on the network is a suite that fails for reasons unrelated to the code, and
a fallback test that needs a genuine outage is a fallback test nobody runs.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from app.providers.base import (
    ErrorClass,
    Message,
    ModelResponse,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    ProviderType,
    UsageInfo,
    utcnow,
)


class FakeProvider:
    """Returns queued responses and can inject classified failures."""

    def __init__(
        self,
        *,
        config_id: uuid.UUID | None = None,
        provider_type: ProviderType = "openai",
        model_name: str = "fake-model",
        responses: list[str] | None = None,
        fail_with: ErrorClass | None = None,
        fail_times: int = 0,
        fail_detail: str | None = None,
        latency_ms: int = 1,
    ) -> None:
        self.config_id = config_id
        self.provider_type = provider_type
        self.model_name = model_name
        self.structured_output_verified = False
        self.responses: list[str] = list(responses or [])
        self.fail_with = fail_with
        self.fail_times = fail_times
        self.fail_detail = fail_detail
        self.latency_ms = latency_ms
        self.calls: list[dict[str, Any]] = []

    # --- interface --------------------------------------------------------

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            structured_output=self.structured_output_verified,
            streaming=False,
            usage_reporting=True,
            model_listing=True,
        )

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_s: float | None = None,
    ) -> ModelResponse:
        self.calls.append(
            {
                "messages": [dict(message) for message in messages],
                "schema": schema.__name__ if schema else None,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        )

        if self.fail_times > 0:
            self.fail_times -= 1
            raise ProviderError(
                self.fail_with or ErrorClass.CONNECTION,
                "injected provider failure",
                provider_type=self.provider_type,
                detail=self.fail_detail,
            )

        text = self.responses.pop(0) if self.responses else self._default_text(schema)
        return ModelResponse(
            text=text,
            provider_config_id=self.config_id,
            provider_type=self.provider_type,
            model_name=self.model_name,
            usage=UsageInfo(tokens_in=10, tokens_out=20, cost_usd=0.0),
            finish_reason="stop",
            latency_ms=self.latency_ms,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(
            ok=self.fail_times == 0,
            message="fake provider",
            latency_ms=0,
            capabilities=self.capabilities(),
            checked_at=utcnow(),
        )

    async def list_models(self) -> list[str]:
        return [self.model_name]

    async def aclose(self) -> None:
        """No HTTP client to release; present so the protocol stays honest."""

    # --- helpers ----------------------------------------------------------

    @staticmethod
    def _default_text(schema: type[BaseModel] | None) -> str:
        """Build a plausible instance from a JSON schema so probe calls validate."""
        if schema is None:
            return "fake response"
        properties = schema.model_json_schema().get("properties", {})
        stub: dict[str, Any] = {}
        for name, prop in properties.items():
            stub[name] = _stub_value(prop)
        return json.dumps(stub)


def _stub_value(prop: dict[str, Any]) -> Any:
    """Pick a type from an optional anyOf, else map the JSON type to a value."""
    if "anyOf" in prop:
        for option in prop["anyOf"]:
            if option.get("type") != "null":
                return _stub_value(option)
        return None
    match prop.get("type"):
        case "boolean":
            return True
        case "integer":
            return 0
        case "number":
            return 0.0
        case "array":
            return []
        case "object":
            return {}
        case _:
            return "fake"
