"""Ollama provider (plan 6.2).

Ollama has no JSON-schema response format, only ``format: "json"``. The schema is
therefore described in-prompt as well. This is exactly why fallback eligibility is
gated on a verified structured-output probe (plan 6.3): a local model that cannot
honour that instruction converts a recoverable outage into a failed run.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Sequence

import httpx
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
    classify_exception,
    classify_http_error,
    utcnow,
)


class OllamaProvider:
    provider_type: ProviderType = "ollama"

    def __init__(
        self,
        *,
        config_id: uuid.UUID | None,
        model_name: str,
        host: str = "http://localhost:11434",
        default_timeout_s: float = 120.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config_id = config_id
        self.model_name = model_name
        self.host = host.rstrip("/")
        self.default_timeout_s = default_timeout_s
        self._http = http_client
        self._owns_client = http_client is None
        self.structured_output_verified = False

    # --- plumbing ---------------------------------------------------------

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient()
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and self._owns_client:
            await self._http.aclose()
            self._http = None

    def _url(self, path: str) -> str:
        return f"{self.host}/{path.lstrip('/')}"

    # --- interface --------------------------------------------------------

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            structured_output=self.structured_output_verified,
            streaming=False,
            usage_reporting=True,
            model_listing=True,
        )

    def _with_schema_instruction(
        self, messages: Sequence[Message], schema: type[BaseModel]
    ) -> list[Message]:
        instruction = (
            "Respond with a single JSON object that validates against this JSON schema. "
            "No prose, no markdown fences.\n\n"
            + json.dumps(schema.model_json_schema(), indent=2)
        )
        prepared = [dict(message) for message in messages]
        if prepared and prepared[0].get("role") == "system":
            prepared[0] = {
                "role": "system",
                "content": f"{prepared[0]['content']}\n\n{instruction}",
            }
        else:
            prepared.insert(0, {"role": "system", "content": instruction})
        return prepared  # type: ignore[return-value]

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_s: float | None = None,
    ) -> ModelResponse:
        prepared = list(messages)
        payload: dict[str, object] = {
            "model": self.model_name,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if schema is not None:
            prepared = self._with_schema_instruction(prepared, schema)
            payload["format"] = "json"
        payload["messages"] = [dict(message) for message in prepared]

        started = time.perf_counter()
        try:
            response = await self._client().post(
                self._url("api/chat"),
                json=payload,
                timeout=timeout_s or self.default_timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 - classified immediately below
            raise classify_exception(exc, provider_type=self.provider_type) from exc
        latency_ms = int((time.perf_counter() - started) * 1000)

        if response.status_code == 404:
            raise ProviderError(
                ErrorClass.INVALID_CONFIG,
                f"Ollama does not have model '{self.model_name}'. "
                f"Run: ollama pull {self.model_name}",
                status_code=404,
                provider_type=self.provider_type,
                detail=response.text[:500],
            )
        if response.status_code >= 400:
            raise classify_http_error(
                response.status_code, response.text, provider_type=self.provider_type
            )

        try:
            data = response.json()
            text = data["message"]["content"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(
                ErrorClass.INVALID_CONFIG,
                "Ollama returned a payload without message.content",
                provider_type=self.provider_type,
                detail=response.text[:500],
            ) from exc

        return ModelResponse(
            text=text or "",
            provider_config_id=self.config_id,
            provider_type=self.provider_type,
            model_name=data.get("model") or self.model_name,
            usage=UsageInfo(
                tokens_in=data.get("prompt_eval_count"),
                tokens_out=data.get("eval_count"),
                cost_usd=None,
            ),
            finish_reason=data.get("done_reason"),
            latency_ms=latency_ms,
        )

    async def list_models(self) -> list[str]:
        try:
            response = await self._client().get(
                self._url("api/tags"), timeout=self.default_timeout_s
            )
        except Exception as exc:  # noqa: BLE001
            raise classify_exception(exc, provider_type=self.provider_type) from exc
        if response.status_code >= 400:
            raise classify_http_error(
                response.status_code, response.text, provider_type=self.provider_type
            )
        try:
            return [model["name"] for model in response.json().get("models", [])]
        except (KeyError, TypeError, ValueError):
            return []

    @staticmethod
    def _normalise(name: str) -> str:
        return name.split(":", 1)[0]

    async def health(self) -> ProviderHealth:
        started = time.perf_counter()
        try:
            models = await self.list_models()
        except ProviderError as exc:
            return ProviderHealth(
                ok=False,
                message=str(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
                capabilities=self.capabilities(),
                checked_at=utcnow(),
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        wanted = self._normalise(self.model_name)
        available = {self._normalise(model) for model in models}
        present = wanted in available
        return ProviderHealth(
            ok=present,
            message=(
                "Ollama reachable. Model is available."
                if present
                else f"Ollama reachable, but '{self.model_name}' is not pulled. "
                f"Available: {', '.join(sorted(available)) or 'none'}"
            ),
            latency_ms=latency_ms,
            capabilities=self.capabilities(),
            checked_at=utcnow(),
        )
