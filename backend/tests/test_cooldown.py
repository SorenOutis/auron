"""The memory of which endpoints just failed (see `providers/cooldown.py`).

A cooldown is a guess about the next minute, so the tests pin the arithmetic to a clock
rather than to sleep: what matters is when a host comes back, not how long a test takes.
"""

from __future__ import annotations

import pytest

from app.providers.base import ErrorClass
from app.providers.cooldown import ProviderCooldown, cooldown_seconds, host_of


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def test_host_of_ignores_case_and_the_api_path():
    assert host_of("https://Gateway.Example/v1") == "gateway.example"
    assert host_of("HTTPS://gateway.example/v1/") == "gateway.example"


def test_a_default_port_is_the_same_host():
    assert host_of("https://gateway.example:443/v1") == host_of("https://gateway.example/v1")
    assert host_of("http://localhost:8080/v1") == "localhost:8080"


def test_an_absent_base_url_has_no_host():
    assert host_of(None) is None
    assert host_of("") is None


def test_a_connection_failure_sidelines_the_host_until_the_clock_moves():
    clock = Clock()
    cooled = ProviderCooldown(clock=clock)

    assert cooled.record("gw.example", ErrorClass.CONNECTION) == 120.0
    assert cooled.reason("gw.example") is ErrorClass.CONNECTION

    clock.now += 119
    assert cooled.remaining("gw.example") == pytest.approx(1.0)

    clock.now += 2
    assert cooled.reason("gw.example") is None
    assert cooled.remaining("gw.example") == 0.0


def test_only_host_failures_sideline_a_host():
    """A 401 waits on a person and a long prompt is one prompt; neither is about the host."""

    cooled = ProviderCooldown()
    for error_class in (
        ErrorClass.AUTH,
        ErrorClass.INVALID_CONFIG,
        ErrorClass.PROMPT_TOO_LONG,
        ErrorClass.SCHEMA_VALIDATION,
        ErrorClass.CONTENT_FILTER,
    ):
        assert cooled.record("gw.example", error_class) is None
    assert cooled.reason("gw.example") is None


def test_a_quota_outlasts_a_rate_limit():
    quota = cooldown_seconds(ErrorClass.QUOTA)
    rate_limit = cooldown_seconds(ErrorClass.RATE_LIMIT)
    assert quota is not None and rate_limit is not None
    assert quota > rate_limit


def test_a_success_releases_a_host_early():
    cooled = ProviderCooldown()
    cooled.record("gw.example", ErrorClass.CONNECTION)

    cooled.forget("gw.example")

    assert cooled.reason("gw.example") is None


def test_forgetting_a_host_that_was_never_cooled_is_harmless():
    cooled = ProviderCooldown()
    cooled.forget("never.example")
    cooled.forget(None)
    assert cooled.remaining(None) == 0.0