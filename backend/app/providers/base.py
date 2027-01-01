"""The provider boundary (plan 6.0 / 6.3).

Every agent talks to this module and never to a vendor SDK. That is what makes the
fallback path, the fake provider, and per-step provider attribution possible: the
provider's identity, model, usage, and latency arrive on the same object as the text.

Error classification lives here too. Fallback decisions are made from an enumerated
class, never from a status code guessed at the call site, because "it returned 4xx so
try Ollama" is how a bad API key silently becomes a 40-minute local inference run.
"""

from __future__ import annotations

import ast
import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol, TypedDict, runtime_checkable

import httpx
from pydantic import BaseModel

from app.core.redaction import redact_text
from app.providers.rate_limit import parse_retry_delay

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
    PROMPT_TOO_LONG = "prompt_too_long"
    UNKNOWN = "unknown"


#: Classes that always justify a provider switch under any enabled policy.
#:
#: `prompt_too_long` is one of them: repeating the call cannot shrink the prompt, but a
#: different provider may have a window wide enough to accept it.
_FALLBACK_ALWAYS = frozenset({ErrorClass.CONNECTION, ErrorClass.PROMPT_TOO_LONG})
#: Classes that justify a switch only when the user opted into the "retryable" policy.
_FALLBACK_RETRYABLE = frozenset({ErrorClass.RATE_LIMIT, ErrorClass.QUOTA, ErrorClass.UNKNOWN})
#: Classes worth retrying on the *same* provider before giving up on it. A prompt that did
#: not fit will not fit on the second attempt either, so `prompt_too_long` is absent.
_RETRYABLE = frozenset({ErrorClass.CONNECTION, ErrorClass.RATE_LIMIT, ErrorClass.UNKNOWN})

#: How much of the upstream body follows the error message. A gateway's own sentence is
#: usually the only explanation in the record; keeping a few hundred characters means the
#: reason survives instead of ending at "Prompt too lo…".
_DETAIL_IN_MESSAGE_LIMIT = 400


def _one_line(text: str, limit: int = _DETAIL_IN_MESSAGE_LIMIT) -> str:
    """Flatten an upstream body to a single line, capped at `limit` characters."""
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3].rstrip() + "..."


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
        fallback_attempted: bool = False,
        fallback_reason: str | None = None,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message
        self.status_code = status_code
        self.provider_type = provider_type
        self.detail = detail
        # Set when the resolver asked the fallback and it failed too. Without this, a total
        # outage is indistinguishable from a primary-only one: the step never reaches the
        # success path that records the switch, so the operator is told the backup was
        # never tried while the engine had in fact already spent its quota.
        self.fallback_attempted = fallback_attempted
        self.fallback_reason = fallback_reason
        self.retry_after_s = retry_after_s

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
        if self.detail:
            # The upstream body is usually the only sentence that says *why*. Without it a
            # gateway's "Prompt too long (max 6000 characters)" 502 is recorded as a bare
            # connection failure and sends the reader looking at the wrong thing.
            parts.append(f"- {_one_line(redact_text(self.detail))}")
        return " ".join(parts)


_QUOTA_HINTS = ("insufficient_quota", "insufficient credit", "billing", "exceeded your quota")
_CONTENT_HINTS = ("content_filter", "content management policy", "safety system")
#: A request that does not fit is not an outage, even when the gateway dresses it as a 502.
#: Retrying it spends the same tokens to learn the same fact.
_PROMPT_LIMIT_HINTS = (
    "prompt too long",
    "prompt is too long",
    "context length",
    "context_length",
    "context window",
    "maximum context",
    "too many tokens",
    "input is too long",
    "request too large",
    "request is too large",
    "string too long",
)


def classify_http_error(
    status_code: int,
    body: str = "",
    *,
    provider_type: ProviderType | None = None,
    headers: Mapping[str, str] | None = None,
) -> ProviderError:
    """Map an HTTP failure to an ErrorClass. Order matters: quota hints before 429."""
    lowered = (body or "").lower()

    if any(hint in lowered for hint in _CONTENT_HINTS):
        error_class = ErrorClass.CONTENT_FILTER
    elif any(hint in lowered for hint in _PROMPT_LIMIT_HINTS):
        error_class = ErrorClass.PROMPT_TOO_LONG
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

    message = (
        "the provider rejected the prompt as too long"
        if error_class is ErrorClass.PROMPT_TOO_LONG
        else f"provider returned HTTP {status_code}"
    )
    retry_after_s = (
        parse_retry_delay(headers, body) if error_class is ErrorClass.RATE_LIMIT else None
    )
    return ProviderError(
        error_class,
        message,
        status_code=status_code,
        provider_type=provider_type,
        detail=(body or "")[:500],
        retry_after_s=retry_after_s,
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

    async def aclose(self) -> None: ...

    def capabilities(self) -> ProviderCapabilities: ...


@dataclass(frozen=True)
class StructuredProbeResult:
    """The verdict, and the reason for it in words a person can act on.

    A bare boolean was enough to gate fallback, but it made every failure read the
    same: "the model did not return valid JSON for a schema". A model that answered
    by calling its gateway's own `memory_search` tool did not fail to produce JSON —
    it failed to answer at all, and the fix for that is different.
    """

    verified: bool
    reason: str | None = None


_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
_JSON_LITERAL_RE = re.compile(r"([:,\[]\s*)(true|false|null)\b")
_JSON_LITERAL_MAP = {"true": "True", "false": "False", "null": "None"}


def _parse_python_dict_fallback(candidate: str) -> dict[str, Any] | None:
    """Safely parse a Python-style single-quoted dict emitted by a flaky model."""
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end <= start:
        return None
    snippet = candidate[start : end + 1]
    normalized = _JSON_LITERAL_RE.sub(
        lambda m: f"{m.group(1)}{_JSON_LITERAL_MAP[m.group(2)]}", snippet
    )
    try:
        parsed = ast.literal_eval(normalized)
    except (SyntaxError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def extract_json_object(text: str) -> Any:
    """Extract a JSON object from a model reply, tolerating think blocks, fences, and drift."""
    candidate = _THINK_BLOCK_RE.sub("", text).strip()
    if "</think>" in candidate.lower():
        candidate = re.split(r"</think>", candidate, maxsplit=1, flags=re.I)[-1].strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate)
        candidate = re.sub(r"\s*```$", "", candidate)
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as first_error:
        decoder = json.JSONDecoder()
        idx = candidate.find("{")
        while idx != -1:
            try:
                parsed, _ = decoder.raw_decode(candidate, idx)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
            idx = candidate.find("{", idx + 1)

        fallback = _parse_python_dict_fallback(candidate)
        if fallback is not None:
            return fallback
        raise first_error


async def verify_structured_output(provider: ModelProvider) -> StructuredProbeResult:
    """Round-trip a real schema. Records the result and explains any failure.

    Callers use this to gate fallback eligibility; it deliberately swallows errors
    and reports a verdict rather than propagating, because "cannot verify" and
    "verified as unsupported" have the same consequence: do not fall back here.
    """
    try:
        response = await provider.complete(
            [
                {
                    "role": "user",
                    "content": 'Reply with ONLY the JSON object {"ok": true, "note": "probe"}.',
                }
            ],
            schema=StructuredOutputProbe,
            temperature=0.0,
            # Generous headroom for reasoning/thinking models that spend internal tokens
            # before emitting the final JSON content; non-reasoning models still stop early.
            max_tokens=1024,
        )
        if not (response.text or "").strip():
            provider.structured_output_verified = False
            return StructuredProbeResult(
                verified=False,
                reason=(
                    "the model returned empty content "
                    "(it may have exhausted max_tokens reasoning)"
                ),
            )
        parsed = StructuredOutputProbe.model_validate(extract_json_object(response.text))
        provider.structured_output_verified = parsed.ok is True
        if provider.structured_output_verified:
            return StructuredProbeResult(verified=True)
        reason = 'the model returned JSON, but not the object it was asked for'
    except ProviderError as exc:
        reason = exc.message if not exc.detail else f"{exc.message} ({exc.detail})"
    except json.JSONDecodeError:
        reason = "the reply was not JSON"
    except Exception as exc:  # noqa: BLE001 - anything else is still just "not verified"
        reason = f"{type(exc).__name__}: {exc}"
    provider.structured_output_verified = False
    return StructuredProbeResult(verified=False, reason=reason)


def utcnow() -> datetime:
    return datetime.now(UTC)
