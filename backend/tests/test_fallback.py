"""Fallback routing (plan 6.3). These are the tests that make 'visible fallback' real."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import pytest

from app.providers.base import ErrorClass, ProviderError
from app.providers.fake import FakeProvider
from app.providers.resolver import ProviderResolver, ProviderSwitch


async def _no_sleep(_: float) -> None:
    return None


def build(
    primary: FakeProvider,
    fallback: FakeProvider | None = None,
    *,
    policy: str = "connection_only",
    max_retries: int = 2,
    on_switch: Callable[[ProviderSwitch], None] | None = None,
    sleep: Callable[[float], Awaitable[None]] = _no_sleep,
) -> ProviderResolver:
    return ProviderResolver(
        primary=primary,
        fallback=fallback,
        policy=policy,  # type: ignore[arg-type]
        max_retries=max_retries,
        backoff_base=0.0,
        on_switch=on_switch,
        sleep=sleep,
    )


MESSAGES = [{"role": "user", "content": "hi"}]


async def test_primary_success_records_no_switch():
    primary = FakeProvider(responses=["from primary"])
    switch_seen: list[ProviderSwitch] = []

    response, switch = await build(primary, on_switch=switch_seen.append).complete(MESSAGES)

    assert response.text == "from primary"
    assert switch is None
    assert switch_seen == []


async def test_connection_failure_falls_back_and_reports_switch():
    primary = FakeProvider(
        fail_with=ErrorClass.CONNECTION, fail_times=10, model_name="primary-model"
    )
    fallback = FakeProvider(responses=["from fallback"], model_name="fallback-model")
    switch_seen: list[ProviderSwitch] = []

    response, switch = await build(primary, fallback, on_switch=switch_seen.append).complete(
        MESSAGES
    )

    assert response.text == "from fallback"
    assert response.provider_type == "openai"
    assert switch is not None
    assert switch.reason is ErrorClass.CONNECTION
    assert switch.from_provider == "openai:primary-model"
    assert switch.to_provider == "openai:fallback-model"
    assert switch_seen == [switch]
    assert switch.as_metadata()["reason"] == "connection"


async def test_transient_failure_retries_primary_before_switching():
    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=1, responses=["recovered"])
    fallback = FakeProvider(responses=["should not be used"])

    response, switch = await build(primary, fallback, max_retries=2).complete(MESSAGES)

    assert response.text == "recovered"
    assert switch is None
    assert len(fallback.calls) == 0


async def test_retries_are_bounded():
    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=99)

    with pytest.raises(ProviderError):
        await build(primary, max_retries=1).complete(MESSAGES)

    assert len(primary.calls) == 2  # initial attempt + 1 retry


async def test_auth_error_never_falls_back():
    primary = FakeProvider(fail_with=ErrorClass.AUTH, fail_times=10)
    fallback = FakeProvider(responses=["nope"])

    with pytest.raises(ProviderError) as excinfo:
        await build(primary, fallback).complete(MESSAGES)

    assert excinfo.value.error_class is ErrorClass.AUTH
    assert fallback.calls == []


async def test_invalid_config_never_falls_back():
    primary = FakeProvider(fail_with=ErrorClass.INVALID_CONFIG, fail_times=10)
    fallback = FakeProvider()

    with pytest.raises(ProviderError):
        await build(primary, fallback).complete(MESSAGES)

    assert fallback.calls == []


async def test_schema_validation_never_falls_back():
    primary = FakeProvider(fail_with=ErrorClass.SCHEMA_VALIDATION, fail_times=10)
    fallback = FakeProvider()

    with pytest.raises(ProviderError):
        await build(primary, fallback, policy="retryable").complete(MESSAGES)

    assert fallback.calls == []


async def test_disabled_policy_suppresses_fallback():
    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=10)
    fallback = FakeProvider()

    with pytest.raises(ProviderError):
        await build(primary, fallback, policy="disabled").complete(MESSAGES)

    assert fallback.calls == []


async def test_rate_limit_falls_back_only_under_retryable_policy():
    primary = FakeProvider(fail_with=ErrorClass.RATE_LIMIT, fail_times=10)
    fallback = FakeProvider(responses=["ok"])

    with pytest.raises(ProviderError):
        await build(primary, fallback, policy="connection_only", max_retries=0).complete(MESSAGES)

    response, switch = await build(
        primary, fallback, policy="retryable", max_retries=0
    ).complete(MESSAGES)

    assert response.text == "ok"
    assert switch is not None
    assert switch.reason is ErrorClass.RATE_LIMIT


async def test_prompt_too_long_is_not_retried_but_switches_provider():
    """A prompt that did not fit will not fit on the second attempt either."""

    primary = FakeProvider(
        fail_with=ErrorClass.PROMPT_TOO_LONG,
        fail_times=10,
        fail_detail="Prompt too long (max 6000 characters).",
    )
    fallback = FakeProvider(responses=["from fallback"])

    response, switch = await build(primary, fallback, max_retries=2).complete(MESSAGES)

    assert response.text == "from fallback"
    assert len(primary.calls) == 1
    assert switch is not None
    assert switch.reason is ErrorClass.PROMPT_TOO_LONG


async def test_a_double_prompt_too_long_failure_keeps_the_upstream_sentence():
    body = "Prompt too long (max 6000 characters)."
    primary = FakeProvider(
        fail_with=ErrorClass.PROMPT_TOO_LONG, fail_times=10, fail_detail=body, model_name="p"
    )
    fallback = FakeProvider(
        fail_with=ErrorClass.PROMPT_TOO_LONG, fail_times=10, fail_detail=body, model_name="f"
    )

    with pytest.raises(ProviderError) as excinfo:
        await build(primary, fallback, max_retries=0).complete(MESSAGES)

    message = str(excinfo.value)
    assert "max 6000 characters" in message
    assert excinfo.value.fallback_attempted is True


async def test_failing_fallback_raises_with_both_reasons():
    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=10, model_name="p")
    fallback = FakeProvider(
        fail_with=ErrorClass.CONNECTION, fail_times=10, model_name="f"
    )

    with pytest.raises(ProviderError) as excinfo:
        await build(primary, fallback, max_retries=0).complete(MESSAGES)

    message = str(excinfo.value)
    assert "primary provider failed and the fallback also failed" in message
    assert excinfo.value.detail is not None
    assert "primary:" in excinfo.value.detail
    assert "fallback (openai:f)" in excinfo.value.detail


async def test_a_double_failure_carries_that_the_fallback_was_tried():
    """The engine cannot report what the resolver does not tell it.

    A run whose primary and fallback both failed used to look exactly like a run whose
    primary failed alone: the switch was only ever recorded on the success path.
    """
    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=10, model_name="p")
    fallback = FakeProvider(
        fail_with=ErrorClass.CONNECTION, fail_times=10, model_name="f"
    )

    with pytest.raises(ProviderError) as excinfo:
        await build(primary, fallback, max_retries=0).complete(MESSAGES)

    assert excinfo.value.fallback_attempted is True
    assert excinfo.value.fallback_reason == ErrorClass.CONNECTION.value


async def test_a_primary_only_failure_does_not_claim_a_fallback_attempt():
    primary = FakeProvider(fail_with=ErrorClass.AUTH, fail_times=10, model_name="p")
    fallback = FakeProvider(model_name="f")

    with pytest.raises(ProviderError) as excinfo:
        await build(primary, fallback, max_retries=0).complete(MESSAGES)

    assert excinfo.value.fallback_attempted is False
    assert excinfo.value.fallback_reason is None


async def test_schema_is_forwarded_to_the_fallback():
    from pydantic import BaseModel

    class Out(BaseModel):
        answer: str

    primary = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=10)
    fallback = FakeProvider()

    await build(primary, fallback, max_retries=0).complete(MESSAGES, schema=Out)

    assert fallback.calls[0]["schema"] == "Out"
