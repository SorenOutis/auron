"""Primary/fallback routing (plan 6.3).

The resolver is the only place that decides to switch providers. Keeping that decision
in one small, tested object is what makes "fallback is visible and logged" true rather
than aspirational: every switch produces a ProviderSwitch that the caller must record.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.providers.base import (
    ErrorClass,
    FallbackPolicy,
    Message,
    ModelProvider,
    ModelResponse,
    ProviderError,
)
from app.providers.rate_limit import compute_retry_delay


@dataclass(frozen=True)
class ProviderSwitch:
    """Recorded on the step, the run summary, and the event stream."""

    from_provider: str
    to_provider: str
    reason: ErrorClass
    primary_error: str
    attempts: int

    def as_metadata(self) -> dict[str, object]:
        return {
            "from_provider": self.from_provider,
            "to_provider": self.to_provider,
            "reason": self.reason.value,
            "primary_error": self.primary_error,
            "attempts": self.attempts,
        }


@dataclass
class ProviderResolver:
    primary: ModelProvider
    fallback: ModelProvider | None = None
    policy: FallbackPolicy = "connection_only"
    max_retries: int = 2
    backoff_base: float = 0.25
    on_switch: Callable[[ProviderSwitch], None] | None = None
    sleep: Callable[[float], Awaitable[None]] = field(default=asyncio.sleep)

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_s: float | None = None,
    ) -> tuple[ModelResponse, ProviderSwitch | None]:
        """Return the response plus a switch record, or raise the classified error.

        Retries apply only to the primary. The fallback gets a single attempt: if it
        is also down, the run should fail visibly rather than spend twice the tokens
        and twice the wallclock discovering the same fact.
        """
        kwargs = {
            "schema": schema,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout_s": timeout_s,
        }

        primary_error: ProviderError | None = None
        attempts = 0

        for attempt in range(self.max_retries + 1):
            attempts += 1
            try:
                return await self.primary.complete(messages, **kwargs), None
            except ProviderError as exc:
                primary_error = exc
                if exc.retryable and attempt < self.max_retries:
                    await self.sleep(
                        compute_retry_delay(exc, attempt, base_backoff=self.backoff_base)
                    )
                    continue
                break

        if primary_error is None:  # pragma: no cover - loop always assigns on failure
            raise ProviderError(ErrorClass.UNKNOWN, "primary provider produced no response")

        if self.fallback is None or not primary_error.fallback_allowed(self.policy):
            raise primary_error

        try:
            response = await self.fallback.complete(messages, **kwargs)
        except ProviderError as fallback_error:
            raise ProviderError(
                fallback_error.error_class,
                "primary provider failed and the fallback also failed",
                status_code=fallback_error.status_code,
                provider_type=fallback_error.provider_type,
                detail=(
                    f"primary: {primary_error}; "
                    f"fallback ({self._label(self.fallback)}): {fallback_error}"
                ),
                fallback_attempted=True,
                fallback_reason=primary_error.error_class.value,
            ) from fallback_error

        switch = ProviderSwitch(
            from_provider=self._label(self.primary),
            to_provider=self._label(self.fallback),
            reason=primary_error.error_class,
            primary_error=str(primary_error),
            attempts=attempts,
        )
        if self.on_switch is not None:
            self.on_switch(switch)
        return response, switch

    async def aclose(self) -> None:
        """Release both providers' HTTP clients, once each.

        Providers own connection pools. A run builds a fresh resolver and the engine
        never sees the clients, so without this the pools survive until garbage
        collection. Closing is idempotent in both provider implementations.
        """
        closed: set[int] = set()
        for provider in (self.primary, self.fallback):
            if provider is None or id(provider) in closed:
                continue
            closed.add(id(provider))
            await provider.aclose()

    @staticmethod
    def _label(provider: ModelProvider) -> str:
        return f"{provider.provider_type}:{provider.model_name}"
