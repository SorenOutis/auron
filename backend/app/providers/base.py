"""The provider boundary (plan 6.0 / 6.3).

Every agent talks to this module and never to a vendor SDK. That is what makes the
fallback path, the fake provider, and per-step provider attribution possible: the
provider's identity, model, usage, and latency arrive on the same object as the text.

Error classification lives here too. Fallback decisions are made from an enumerated
class, never from a status code guessed at the call site, because "it returned 4xx so
try Ollama" is how a bad API key silently becomes a 40-minute local inference run.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal, Protocol, TypedDict, runtime_checkable

import httpx
from pydantic import BaseModel

ProviderType = Literal["openai", "ollama"]
FallbackPolicy = Literal["disabled", "connection_only", "retryable"]


class ErrorClass(StrEnum):
    CONNECTION = "connection"
    RATE_LIMIT = "rate_limit"
    AUTH = "auth"
    INVALID_CONFIG = "invalid_config"
    QUOTA = "quota"
    SCHEMA_VALIDATION = "schema_validation"
    CONTENT_FILTER = "content_filter"
    UNKNOWN = "unknown"


#: Classes that always justify a provider switch under any enabled policy.
_FALLBACK_ALWAYS = frozenset({ErrorClass.CONNECTION})
#: Classes that justify a switch only when the user opted into the "retryable" policy.
_FALLBACK_RETRYABLE = frozenset({ErrorClass.RATE_LIMIT, ErrorClass.QUOTA, ErrorClass.UNKNOWN})
#: Classes worth retrying on the *same* provider before giving up on it.
_RETRYABLE = frozenset({ErrorClass.CONNECTION, ErrorClass.RATE_LIMIT, ErrorClass.UNKNOWN})


class Message(TypedDict):
    role: str
    content: str


class UsageInfo(BaseModel):
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None


class ModelResponse(BaseModel):
    text: str
    #: The provider row that answered. A UUID because provider_configs.id is one — this
    #: used to be an int placeholder, which silently dropped attribution on every step.
    provider_config_id: uuid.UUID | None
    provider_type: ProviderType
    model_name: str
    usage: UsageInfo | None = None
    finish_reason: str | None = None
    latency_ms: int = 0


class ProviderCapabilities(BaseModel):
    structured_output: bool = False
    streaming: bool = False
    usage_reporting: bool = False
    model_listing: bool = False


class ProviderHealth(BaseModel):
    ok: bool
    message: str
    latency_ms: int | None = None
    capabilities: ProviderCapabilities | None = None
    checked_at: datetime


class ProviderError(Exception):
    """A classified provider failure. The class, not the message, drives routing."""

    def __init__(
        self,
        error_class: ErrorClass,
        message: str,
        *,
        status_code: int | None = None,
        provider_type: ProviderType | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message
        self.status_code = status_code
        self.provider_type = provider_type
        self.detail = detail

    @property
    def retryable(self) -> bool:
        return self.error_class in _RETRYABLE

    def fallback_allowed(self, policy: FallbackPolicy) -> bool:
        if policy == "disabled":
            return False
        if self.error_class in _FALLBACK_ALWAYS:
            return True
        if policy == "retryable":
            return self.error_class in _FALLBACK_RETRYABLE
        return False

    def __str__(self) -> str:
        parts = [f"{self.error_class.value}: {self.message}"]
        if self.status_code is not None:
            parts.append(f"(status {self.status_code})")
        return " ".join(parts)


_QUOTA_HINTS = ("insufficient_quota", "insufficient credit", "billing", "exceeded your quota")
_CONTENT_HINTS = ("content_filter", "content management policy", "safety system")


def classify_http_error(
    status_code: int,
    body: str = "",
    *,
    provider_type: ProviderType | None = None,
) -> ProviderError:
    """Map an HTTP failure to an ErrorClass. Order matters: quota hints before 429."""
    lowered = (body or "").lower()

    if any(hint in lowered for hint in _CONTENT_HINTS):
        error_class = ErrorClass.CONTENT_FILTER
    elif any(hint in lowered for hint in _QUOTA_HINTS) or status_code == 402:
        error_class = ErrorClass.QUOTA
    elif status_code in (401, 403):
        error_class = ErrorClass.AUTH
    elif status_code == 429:
        error_class = ErrorClass.RATE_LIMIT
    elif status_code in (400, 404, 405, 422):
        error_class = ErrorClass.INVALID_CONFIG
    elif status_code == 408 or status_code >= 500:
        error_class = ErrorClass.CONNECTION
    else:
        error_class = ErrorClass.UNKNOWN

    return ProviderError(
        error_class,
        f"provider returned HTTP {status_code}",
        status_code=status_code,
        provider_type=provider_type,
        detail=(body or "")[:500],
    )


def classify_exception(
    exc: Exception, *, provider_type: ProviderType | None = None
) -> ProviderError:
    """Map transport-level exceptions to CONNECTION. Anything else is UNKNOWN."""
    if isinstance(exc, httpx.TimeoutException):
        return ProviderError(
            ErrorClass.CONNECTION,
            f"request timed out ({type(exc).__name__})",
            provider_type=provider_type,
        )
    if isinstance(exc, httpx.TransportError):
        return ProviderError(
            ErrorClass.CONNECTION,
            f"transport error ({type(exc).__name__})",
            provider_type=provider_type,
        )
    return ProviderError(
        ErrorClass.UNKNOWN,
        f"unexpected provider error ({type(exc).__name__}): {exc}",
        provider_type=provider_type,
    )


class StructuredOutputProbe(BaseModel):
    """Tiny schema used to verify a provider can emit valid JSON for a schema.

    Plan 6.3: a provider may only serve as a fallback if this round-trip succeeds.
    """

    ok: bool
    note: str | None = None


@runtime_checkable
class ModelProvider(Protocol):
    provider_type: ProviderType
    model_name: str
    config_id: uuid.UUID | None
    structured_output_verified: bool

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_s: float = 60.0,
    ) -> ModelResponse: ...

    async def health(self) -> ProviderHealth: ...

    async def list_models(self) -> list[str]: ...

    def capabilities(self) -> ProviderCapabilities: ...


async def verify_structured_output(provider: ModelProvider) -> bool:
    """Round-trip a real schema. Returns False on any failure, and records the result.

    Callers use this to gate fallback eligibility; it deliberately swallows errors
    and reports a boolean rather than propagating, because "cannot verify" and
    "verified as unsupported" have the same consequence: do not fall back here.
    """
    try:
        response = await provider.complete(
            [
                {
                    "role": "user",
                    "content": 'Reply with the JSON object {"ok": true, "note": "probe"}.',
                }
            ],
            schema=StructuredOutputProbe,
            temperature=0.0,
            max_tokens=64,
        )
        parsed = StructuredOutputProbe.model_validate(json.loads(response.text))
        provider.structured_output_verified = parsed.ok is True
    except Exception:  # noqa: BLE001 - verification failure is a boolean, not an error path
        provider.structured_output_verified = False
    return provider.structured_output_verified


def utcnow() -> datetime:
    return datetime.now(UTC)
