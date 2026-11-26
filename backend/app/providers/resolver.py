"""Primary/fallback routing (plan 6.3).

The resolver is the only place that decides to switch providers. Keeping that decision
in one small, tested object is what makes "fallback is visible and logged" true rather
than aspirational: every switch produces a ProviderSwitch that the caller must record.

It also decides to *not* try a primary. A host that failed a minute ago is very likely to
fail again, and the fallback is the whole point of paying for one: see `cooldown.py`.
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
from app.providers.cooldown import ProviderCooldown


@dataclass(frozen=True)
class ProviderSwitch:
    """Recorded on the step, the run summary, and the event stream."""

    from_provider: str
    to_provider: str
    reason: ErrorClass
    primary_error: str
    attempts: int
    #: True when the primary was not called at all because its endpoint was still cooling
    #: down. Without it, "0 attempt(s)" reads like a bug rather than a decision.
    skipped: bool = False

    def as_metadata(self) -> dict[str, object]:
        return {
            "from_provider": self.from_provider,
            "to_provider": self.to_provider,
            "reason": self.reason.value,
            "primary_error": self.primary_error,
            "attempts": self.attempts,
            "skipped": self.skipped,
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
    #: Endpoint identities. Two providers behind one gateway share a host, and therefore
    #: share a failure: cooling the host covers both routes at once.
    primary_host: str | None = None
    fallback_host: str | None = None
    #: Left `None` in unit tests and in the eval judge: no memory means every call is
    #: decided on its own, which is exactly what those callers want.
    cooldowns: ProviderCooldown | None = None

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

        Retries apply only to the primary. The fallback gets a single attempt: if it is
        also down, the run should fail visibly rather than spend twice the tokens and
        twice the wallclock discovering the same fact.
        """
        kwargs = {
            "schema": schema,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout_s": timeout_s,
        }

        primary_error: ProviderError | None = None
        attempts = 0

        skipped = self._cool_primary()
        if skipped is not None:
            primary_error = skipped
        else:
            for attempt in range(self.max_retries + 1):
                attempts += 1
                try:
                    response = await self.primary.complete(messages, **kwargs)
                except ProviderError as exc:
                    primary_error = exc
                    if exc.retryable and attempt < self.max_retries:
                        await self.sleep(self.backoff_base * (2**attempt))
                        continue
                    break
                self._forget(self.primary_host)
                return response, None

        if primary_error is None:  # pragma: no cover - the branch always assigns
            raise ProviderError(ErrorClass.UNKNOWN, "primary provider produced no response")

        self._remember(self.primary_host, primary_error.error_class)

        if self.fallback is None or not primary_error.fallback_allowed(self.policy):
            raise primary_error


        try:
            response = await self.fallback.complete(messages, **kwargs)
        except ProviderError as fallback_error:
            self._remember(self.fallback_host, fallback_error.error_class)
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

        self._forget(self.fallback_host)

        switch = ProviderSwitch(
            from_provider=self._label(self.primary),
            to_provider=self._label(self.fallback),
            reason=primary_error.error_class,
            primary_error=str(primary_error),
            attempts=attempts,
            skipped=skipped is not None,
        )
        if self.on_switch is not None:
            self.on_switch(switch)
        return response, switch

    def _cooling(self, host: str | None) -> ErrorClass | None:
        if self.cooldowns is None:
            return None
        return self.cooldowns.reason(host)

    def _cool_primary(self) -> ProviderError | None:
        """Skip a primary whose endpoint just failed, when a free fallback can take it.

        Skipping is never allowed to turn a recoverable step into a failure: it happens
        only when a fallback is configured, the policy permits the switch, and the
        fallback is not itself sidelined. The fallback is never skipped: it is the last
        resort, the run fails without it, and its one HTTP call buys an honest record.
        """
        if self.fallback is None:
            return None
        cooled = self._cooling(self.primary_host)
        if cooled is None or self._cooling(self.fallback_host) is not None:
            return None
        seconds = self.cooldowns.remaining(self.primary_host) if self.cooldowns else 0.0
        error = ProviderError(
            cooled,
            f"the primary endpoint is cooling down for another {seconds:.0f}s after "
            f"{cooled.value}, so it was skipped",
            provider_type=self.primary.provider_type,
        )
        if not error.fallback_allowed(self.policy):
            return None
        return error

    def _remember(self, host: str | None, error_class: ErrorClass) -> None:
        if self.cooldowns is not None and host is not None:
            self.cooldowns.record(host, error_class)

    def _forget(self, host: str | None) -> None:
        if self.cooldowns is not None:
            self.cooldowns.forget(host)

    @staticmethod
    def _label(provider: ModelProvider) -> str:
        return f"{provider.provider_type}:{provider.model_name}"