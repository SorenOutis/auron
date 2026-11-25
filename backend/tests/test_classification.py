"""Error classification drives fallback, so each row of the plan 6.3 table has a test."""

from __future__ import annotations

import httpx
import pytest

from app.providers.base import (
    ErrorClass,
    ProviderError,
    classify_exception,
    classify_http_error,
    verify_structured_output,
)
from app.providers.fake import FakeProvider


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, "", ErrorClass.AUTH),
        (403, "forbidden", ErrorClass.AUTH),
        (429, "slow down", ErrorClass.RATE_LIMIT),
        (404, "model not found", ErrorClass.INVALID_CONFIG),
        (400, "bad request", ErrorClass.INVALID_CONFIG),
        (408, "timeout", ErrorClass.CONNECTION),
        (500, "boom", ErrorClass.CONNECTION),
        (503, "unavailable", ErrorClass.CONNECTION),
        (402, "payment required", ErrorClass.QUOTA),
        (400, '{"error": {"code": "insufficient_quota"}}', ErrorClass.QUOTA),
        (400, '{"error": {"code": "content_filter"}}', ErrorClass.CONTENT_FILTER),
        (418, "teapot", ErrorClass.UNKNOWN),
        # A gateway that cannot fit the prompt often reports it as a 502; the body, not
        # the status, says what actually happened.
        (
            502,
            '{"error": {"message": "[502]: Prompt too long (max 6000 characters)."}}',
            ErrorClass.PROMPT_TOO_LONG,
        ),
        (400, '{"error": {"code": "context_length_exceeded"}}', ErrorClass.PROMPT_TOO_LONG),
    ],
)
def test_http_status_classification(status: int, body: str, expected: ErrorClass):
    error = classify_http_error(status, body, provider_type="openai")

    assert error.error_class is expected
    assert error.status_code == status


def test_quota_hint_wins_over_generic_429():
    error = classify_http_error(429, "You exceeded your quota", provider_type="openai")

    assert error.error_class is ErrorClass.QUOTA


@pytest.mark.parametrize(
    "exc",
    [
        httpx.ConnectError("refused"),
        httpx.ConnectTimeout("timeout"),
        httpx.ReadTimeout("read timeout"),
        httpx.RemoteProtocolError("disconnected"),
    ],
)
def test_transport_errors_are_connection_class(exc: Exception):
    assert classify_exception(exc, provider_type="ollama").error_class is ErrorClass.CONNECTION


@pytest.mark.parametrize(
    ("error_class", "policy", "allowed"),
    [
        (ErrorClass.CONNECTION, "connection_only", True),
        (ErrorClass.CONNECTION, "retryable", True),
        (ErrorClass.CONNECTION, "disabled", False),
        (ErrorClass.AUTH, "connection_only", False),
        (ErrorClass.AUTH, "retryable", False),
        (ErrorClass.AUTH, "disabled", False),
        (ErrorClass.INVALID_CONFIG, "retryable", False),
        (ErrorClass.SCHEMA_VALIDATION, "retryable", False),
        (ErrorClass.RATE_LIMIT, "connection_only", False),
        (ErrorClass.RATE_LIMIT, "retryable", True),
        (ErrorClass.QUOTA, "retryable", True),
        (ErrorClass.QUOTA, "connection_only", False),
        (ErrorClass.PROMPT_TOO_LONG, "connection_only", True),
        (ErrorClass.PROMPT_TOO_LONG, "retryable", True),
        (ErrorClass.PROMPT_TOO_LONG, "disabled", False),
    ],
)
def test_fallback_policy_matrix(error_class: ErrorClass, policy: str, allowed: bool):
    error = ProviderError(error_class, "test")

    assert error.fallback_allowed(policy) is allowed  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("error_class", "retryable"),
    [
        (ErrorClass.CONNECTION, True),
        (ErrorClass.RATE_LIMIT, True),
        (ErrorClass.AUTH, False),
        (ErrorClass.INVALID_CONFIG, False),
        (ErrorClass.SCHEMA_VALIDATION, False),
        # Retrying cannot shorten the prompt, so this class is never retried.
        (ErrorClass.PROMPT_TOO_LONG, False),
    ],
)
def test_retryability(error_class: ErrorClass, retryable: bool):
    assert ProviderError(error_class, "test").retryable is retryable


def test_a_prompt_limit_failure_carries_the_upstream_explanation():
    """The run record must say why, not just that a 502 happened."""

    error = classify_http_error(
        502, '{"error": {"message": "[502]: Prompt too long (max 6000 characters)."}}'
    )

    text = str(error)
    assert text.startswith("prompt_too_long: ")
    assert "the provider rejected the prompt as too long" in text
    assert "Prompt too long (max 6000 characters)" in text
    assert "\n" not in text


def test_the_surfaced_upstream_body_is_redacted():
    error = classify_http_error(502, "upstream said: bearer sk-abcdefghijklmnopqrstuvwxyz")

    assert "sk-abcdefghijklmnopqrstuvwxyz" not in str(error)
    assert "***REDACTED***" in str(error)


def test_the_surfaced_upstream_body_is_capped():
    error = classify_http_error(502, "unavailable " * 500)

    assert len(str(error)) <= 520


def test_every_error_class_maps_to_a_run_error_code():
    from app.core.errors import ErrorCode
    from app.workflows.engine import _PROVIDER_ERROR_CODES

    assert set(ErrorClass) == set(_PROVIDER_ERROR_CODES)
    assert all(isinstance(code, ErrorCode) for code in _PROVIDER_ERROR_CODES.values())


async def test_structured_output_probe_passes_on_valid_json():
    provider = FakeProvider(responses=['{"ok": true, "note": "probe"}'])

    assert (await verify_structured_output(provider)).verified is True
    assert provider.structured_output_verified is True


async def test_probe_explains_a_tool_call_instead_of_reporting_bad_json():
    """The gate is right to refuse; the operator needs to know it was a tool call."""

    class ToolCallingProvider:
        structured_output_verified = False

        async def complete(self, messages, *, schema=None, **kwargs):
            raise ProviderError(
                ErrorClass.SCHEMA_VALIDATION,
                "the model answered with a tool call instead of content",
                detail="tool=memory_search",
            )

    result = await verify_structured_output(ToolCallingProvider())

    assert result.verified is False
    assert "tool call" in (result.reason or "")
    assert "memory_search" in (result.reason or "")


async def test_structured_output_probe_fails_on_prose():
    provider = FakeProvider(responses=["Sure! Here is your JSON: ok"])

    assert (await verify_structured_output(provider)).verified is False
    assert provider.structured_output_verified is False


async def test_structured_output_probe_fails_on_unreachable_provider():
    provider = FakeProvider(fail_with=ErrorClass.CONNECTION, fail_times=10)

    assert (await verify_structured_output(provider)).verified is False
