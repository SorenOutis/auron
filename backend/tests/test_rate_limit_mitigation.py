"""Unit tests for Groq / OpenAI-compatible rate-limit mitigation."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.core.settings import Settings
from app.providers.base import (
    ErrorClass,
    ModelResponse,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    classify_http_error,
    utcnow,
)
from app.providers.openai_compat import OpenAICompatibleProvider
from app.providers.rate_limit import (
    MAX_PACING_WAIT_S,
    MAX_RETRY_WAIT_S,
    RateLimitPacer,
    compute_retry_delay,
    estimate_messages_tokens,
    parse_duration_seconds,
    parse_retry_delay,
)
from app.providers.resolver import ProviderResolver


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("5", 5.0),
        ("4.2", 4.2),
        (" 6s ", 6.0),
        ("450ms", 0.45),
        ("1m12.5s", 72.5),
        ("1h2m3s", 3723.0),
        ("0", 0.0),
        ("0s", 0.0),
        ("", None),
        (None, None),
        ("-3", None),
        ("not-a-duration", None),
        ("12x", None),
        ("inf", None),
        ("nan", None),
    ],
)
def test_parse_duration_seconds(raw: str | None, expected: float | None) -> None:
    result = parse_duration_seconds(raw)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_parse_retry_delay_precedence_and_body_fallback() -> None:
    # Retry-After takes precedence over reset headers and body.
    assert (
        parse_retry_delay(
            {
                "Retry-After": "7.5",
                "x-ratelimit-reset-tokens": "1m",
            },
            body="Please try again in 3.42s.",
        )
        == pytest.approx(7.5)
    )

    # Without Retry-After, take the max of token and request reset headers.
    assert (
        parse_retry_delay(
            {
                "X-RateLimit-Reset-Tokens": "1m12.5s",
                "X-RateLimit-Reset-Requests": "6s",
            }
        )
        == pytest.approx(72.5)
    )

    # Fallback to Groq error message body when headers are absent.
    assert (
        parse_retry_delay(
            {},
            body="Rate limit reached on tokens per minute (TPM). Please try again in 3.42s.",
        )
        == pytest.approx(3.42)
    )

    assert parse_retry_delay(None, "") is None
    assert parse_retry_delay({"Retry-After": "0"}, "") is None


def test_classify_http_error_attaches_retry_after_on_rate_limit() -> None:
    err = classify_http_error(
        429,
        "Please try again in 4.2s.",
        provider_type="openai",
        headers={"x-ratelimit-reset-tokens": "6.5s"},
    )
    assert err.error_class is ErrorClass.RATE_LIMIT
    assert err.retry_after_s == pytest.approx(6.5)

    # Non-rate-limit errors do not attach retry_after_s.
    auth_err = classify_http_error(
        401,
        "invalid api key",
        provider_type="openai",
        headers={"Retry-After": "10"},
    )
    assert auth_err.error_class is ErrorClass.AUTH
    assert auth_err.retry_after_s is None


def test_compute_retry_delay() -> None:
    rate_err = ProviderError(ErrorClass.RATE_LIMIT, "limited", retry_after_s=4.0)
    assert compute_retry_delay(rate_err, 0, jitter=0.2) == pytest.approx(4.2)
    assert compute_retry_delay(rate_err, 0, max_wait=3.0, jitter=0.2) == pytest.approx(3.0)

    huge_err = ProviderError(ErrorClass.RATE_LIMIT, "limited", retry_after_s=120.0)
    assert compute_retry_delay(huge_err, 0, jitter=0.2) == pytest.approx(MAX_RETRY_WAIT_S)

    plain_err = ProviderError(ErrorClass.CONNECTION, "timeout")
    assert compute_retry_delay(plain_err, 0, base_backoff=0.25) == pytest.approx(0.25)
    assert compute_retry_delay(plain_err, 2, base_backoff=0.25) == pytest.approx(1.0)


def test_estimate_messages_tokens() -> None:
    assert estimate_messages_tokens([]) == 64
    tokens = estimate_messages_tokens([{"role": "user", "content": "a" * 400}])
    assert tokens == 132


def test_rate_limit_pacer_tpm_rpm_and_eviction() -> None:
    pacer = RateLimitPacer(max_buckets=2)
    key = ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile")

    # Unknown bucket returns 0.
    assert pacer.delay_before_call(key, 500, now=100.0) == 0.0

    # Low remaining tokens triggers wait until reset (+ 0.15s buffer).
    pacer.record_headers(
        key,
        {
            "x-ratelimit-remaining-tokens": "100",
            "x-ratelimit-reset-tokens": "4.0s",
            "x-ratelimit-remaining-requests": "10",
            "x-ratelimit-reset-requests": "1.0s",
        },
        now=100.0,
    )
    assert pacer.delay_before_call(key, 500, now=101.0) == pytest.approx(3.15)
    # Small enough prompt does not wait.
    assert pacer.delay_before_call(key, 50, now=101.0) == 0.0
    # Once reset passes, delay drops to 0.
    assert pacer.delay_before_call(key, 500, now=105.0) == 0.0

    # Remaining requests == 0 triggers capped wait.
    pacer.record_headers(
        key,
        {
            "x-ratelimit-remaining-requests": "0",
            "x-ratelimit-reset-requests": "45s",
        },
        now=200.0,
    )
    assert pacer.delay_before_call(key, 10, now=200.0) == pytest.approx(MAX_PACING_WAIT_S)

    # Eviction caps bucket count.
    pacer.record_headers(("u2", "m2"), {"x-ratelimit-remaining-tokens": "1"}, now=200.0)
    pacer.record_headers(("u3", "m3"), {"x-ratelimit-remaining-tokens": "1"}, now=200.0)
    assert len(pacer._buckets) == 2
    assert key not in pacer._buckets

    pacer.clear()
    assert len(pacer._buckets) == 0


async def test_openai_compat_attaches_retry_after_and_paces_followup() -> None:
    calls = 0
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                200,
                headers={
                    "x-ratelimit-remaining-tokens": "10",
                    "x-ratelimit-reset-tokens": "2.0s",
                },
                json={
                    "model": "llama-3.3-70b-versatile",
                    "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 2},
                },
            )
        return httpx.Response(
            429,
            headers={"Retry-After": "5"},
            text=json.dumps({"error": {"message": "Rate limit reached. Please try again in 3s."}}),
        )

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    pacer = RateLimitPacer()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        config_id=uuid.uuid4(),
        base_url="https://api.groq.com/openai/v1",
        model_name="llama-3.3-70b-versatile",
        api_key="test-key",
        http_client=client,
        pacer=pacer,
        sleep=fake_sleep,
    )

    try:
        res = await provider.complete([{"role": "user", "content": "hi"}])
        assert res.text == "ok"
        assert slept == []

        with pytest.raises(ProviderError) as exc_info:
            await provider.complete([{"role": "user", "content": "second"}])

        assert exc_info.value.error_class is ErrorClass.RATE_LIMIT
        assert exc_info.value.retry_after_s == pytest.approx(5.0)
        # Proactive pacer slept before sending the second call because remaining tokens (10) < 64.
        assert len(slept) == 1
        assert 0.5 < slept[0] <= 2.2
    finally:
        await client.aclose()


class _StubProvider:
    def __init__(self, name: str, outcomes: list[ProviderError | str]) -> None:
        self.provider_type = "openai"
        self.model_name = name
        self.config_id = uuid.uuid4()
        self.structured_output_verified = True
        self._outcomes = list(outcomes)

    async def complete(self, messages, **kwargs) -> ModelResponse:
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, ProviderError):
            raise outcome
        return ModelResponse(
            text=outcome,
            provider_config_id=self.config_id,
            provider_type="openai",
            model_name=self.model_name,
        )

    async def list_models(self) -> list[str]:
        return [self.model_name]

    async def health(self) -> ProviderHealth:
        return ProviderHealth(
            ok=True,
            message="ok",
            capabilities=ProviderCapabilities(structured_output=True),
            checked_at=utcnow(),
        )

    async def aclose(self) -> None:
        return None


async def test_resolver_honors_retry_after_and_falls_back_on_429() -> None:
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    primary = _StubProvider(
        "groq-primary",
        [
            ProviderError(ErrorClass.RATE_LIMIT, "limited", status_code=429, retry_after_s=3.5),
            "recovered",
        ],
    )
    resolver = ProviderResolver(
        primary=primary,
        max_retries=1,
        backoff_base=0.1,
        sleep=fake_sleep,
    )
    response, switch = await resolver.complete([{"role": "user", "content": "hi"}])
    assert response.text == "recovered"
    assert switch is None
    assert len(slept) == 1
    assert 3.5 <= slept[0] <= 4.0

    # With policy="retryable", a 429 automatically switches to the fallback provider.
    exhausted_primary = _StubProvider(
        "groq-primary",
        [ProviderError(ErrorClass.RATE_LIMIT, "limited", status_code=429, retry_after_s=2.0)],
    )
    backup = _StubProvider("openrouter-backup", ["from-backup"])
    fallback_resolver = ProviderResolver(
        primary=exhausted_primary,
        fallback=backup,
        policy="retryable",
        max_retries=0,
        sleep=fake_sleep,
    )
    fb_response, fb_switch = await fallback_resolver.complete([{"role": "user", "content": "hi"}])
    assert fb_response.text == "from-backup"
    assert fb_switch is not None
    assert fb_switch.reason is ErrorClass.RATE_LIMIT


def test_default_fallback_policy_is_retryable() -> None:
    assert Settings().fallback_policy == "retryable"
