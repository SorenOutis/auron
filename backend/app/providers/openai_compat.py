"""OpenAI-compatible provider (plan 6.1).

Works against api.openai.com and against any endpoint that implements the same
``POST {base}/chat/completions`` shape. Deliberately does not assume every compatible
service implements ``response_format``: an endpoint that rejects the field outright gets
the same request again without it, the shape stays in the prompt, and the schema-repair
path in the agent layer still validates the reply.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence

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
from app.providers.rate_limit import (
    RateLimitPacer,
    default_pacer,
    estimate_messages_tokens,
)

logger = logging.getLogger(__name__)

#: A 400 that names one of these is the endpoint saying it cannot honour schema-constrained
#: decoding, not the request being wrong. Retrying without the field is the only way such an
#: endpoint can answer at all; the prompt already carries the shape for every agent step.
_STRUCTURED_FORMAT_REJECTIONS = ("response_format", "json_schema")


class OpenAICompatibleProvider:
    provider_type: ProviderType = "openai"

    def __init__(
        self,
        *,
        config_id: uuid.UUID | None,
        base_url: str,
        model_name: str,
        api_key: str | None = None,
        organization: str | None = None,
        default_timeout_s: float = 60.0,
        http_client: httpx.AsyncClient | None = None,
        pacer: RateLimitPacer | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.config_id = config_id
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self._api_key = api_key
        self.organization = organization
        self.default_timeout_s = default_timeout_s
        self._http = http_client
        self._owns_client = http_client is None
        self._pacer = pacer if pacer is not None else default_pacer
        self._sleep = sleep
        self.structured_output_verified = False
        #: Set once the endpoint has refused ``response_format``; asking again on every call
        #: would spend a round trip per step to learn the same thing.
        self._response_format_unsupported = False

    # --- plumbing ---------------------------------------------------------

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient()
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and self._owns_client:
            await self._http.aclose()
            self._http = None

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if self.organization:
            headers["OpenAI-Organization"] = self.organization
        return headers

    def _url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    async def _post(self, payload: dict[str, object], timeout_s: float | None) -> httpx.Response:
        try:
            return await self._client().post(
                self._url("chat/completions"),
                json=payload,
                headers=self._headers(),
                timeout=timeout_s or self.default_timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 - classified immediately below
            raise classify_exception(exc, provider_type=self.provider_type) from exc

    @staticmethod
    def _rejected_structured_format(response: httpx.Response) -> bool:
        """True when a 400 is the endpoint refusing ``response_format`` itself."""
        if response.status_code != 400:
            return False
        body = response.text.lower()
        return any(hint in body for hint in _STRUCTURED_FORMAT_REJECTIONS)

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
        payload: dict[str, object] = {
            "model": self.model_name,
            "messages": [dict(message) for message in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        asks_for_schema = schema is not None and not self._response_format_unsupported
        if schema is not None and asks_for_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                    "strict": False,
                },
            }

        bucket_key = (self.base_url, self.model_name)
        pace_delay = self._pacer.delay_before_call(bucket_key, estimate_messages_tokens(messages))
        if pace_delay > 0:
            logger.info(
                "pacing request to %s (%s) for %.2fs to avoid rate limit",
                self.base_url,
                self.model_name,
                pace_delay,
            )
            await self._sleep(pace_delay)

        started = time.perf_counter()
        response = await self._post(payload, timeout_s)
        if asks_for_schema and self._rejected_structured_format(response):
            self._response_format_unsupported = True
            logger.warning(
                "endpoint %s rejected response_format; asking for JSON in the prompt instead",
                self.base_url,
            )
            payload.pop("response_format", None)
            response = await self._post(payload, timeout_s)
        latency_ms = int((time.perf_counter() - started) * 1000)

        self._pacer.record_headers(bucket_key, response.headers)

        if response.status_code >= 400:
            raise classify_http_error(
                response.status_code,
                response.text,
                provider_type=self.provider_type,
                headers=response.headers,
            )

        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
            text = message.get("content") or ""
            if not text and message.get("tool_calls"):
                # Some gateways implement `response_format` by attaching their own tools
                # and letting the model pick one, so a schema request comes back as a tool
                # call with `content: null`. That is not a JSON failure to shrug at: the
                # caller asked for an object and got nothing, and the tool name is the only
                # clue pointing at the gateway's configuration.
                tool = (message["tool_calls"][0] or {}).get("function") or {}
                name = tool.get("name") or "unknown"
                raise ProviderError(
                    ErrorClass.SCHEMA_VALIDATION,
                    "the model answered with a tool call instead of content",
                    provider_type=self.provider_type,
                    detail=f"tool={name}",
                )
        except (KeyError, IndexError, ValueError) as exc:
            raise ProviderError(
                ErrorClass.INVALID_CONFIG,
                "provider returned a payload without choices[0].message.content",
                provider_type=self.provider_type,
                detail=response.text[:500],
            ) from exc

        usage_raw = data.get("usage") or {}
        return ModelResponse(
            text=text,
            provider_config_id=self.config_id,
            provider_type=self.provider_type,
            model_name=data.get("model") or self.model_name,
            usage=UsageInfo(
                tokens_in=usage_raw.get("prompt_tokens"),
                tokens_out=usage_raw.get("completion_tokens"),
                cost_usd=None,
            ),
            finish_reason=choice.get("finish_reason"),
            latency_ms=latency_ms,
        )

    async def list_models(self) -> list[str]:
        try:
            response = await self._client().get(
                self._url("models"),
                headers=self._headers(),
                timeout=self.default_timeout_s,
            )
        except Exception as exc:  # noqa: BLE001
            raise classify_exception(exc, provider_type=self.provider_type) from exc
        if response.status_code >= 400:
            raise classify_http_error(
                response.status_code, response.text, provider_type=self.provider_type
            )
        try:
            return [item["id"] for item in response.json().get("data", [])]
        except (KeyError, TypeError, ValueError):
            return []

    async def health(self) -> ProviderHealth:
        started = time.perf_counter()
        try:
            models = await self.list_models()
        except ProviderError as exc:
            # A missing /models endpoint is common on compatible services. It is a
            # capability gap, not an outage, so treat 404 as healthy-but-unlisted.
            if exc.status_code == 404:
                return ProviderHealth(
                    ok=True,
                    message="Connected. This endpoint does not expose a model list.",
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    capabilities=ProviderCapabilities(
                        structured_output=self.structured_output_verified,
                        streaming=False,
                        usage_reporting=True,
                        model_listing=False,
                    ),
                    checked_at=utcnow(),
                )
            return ProviderHealth(
                ok=False,
                message=str(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
                capabilities=self.capabilities(),
                checked_at=utcnow(),
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        present = self.model_name in models if models else False
        return ProviderHealth(
            ok=present or not models,
            message=(
                "Connected. Model is available."
                if present
                else f"Connected, but '{self.model_name}' was not in the model list."
            ),
            latency_ms=latency_ms,
            capabilities=self.capabilities(),
            checked_at=utcnow(),
        )
