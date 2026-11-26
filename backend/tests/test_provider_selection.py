"""Which configured provider is asked to back up the primary (plan 6.3).

Two provider rows behind one aggregator are one route, so eligibility alone is not enough
to pick a fallback: it has to be somewhere else.
"""

from __future__ import annotations

import uuid

from app.db.models import ProviderConfig
from app.services.workflows import _pick_fallback


def config(host: str) -> ProviderConfig:
    return ProviderConfig(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        provider_type="openai",
        display_name=host,
        base_url=f"https://{host}/v1",
        model_name="a-model",
        is_enabled=True,
        last_test_ok=True,
        last_test_capabilities_json={"structured_output": True},
    )


def test_an_independent_fallback_wins_over_one_behind_the_same_gateway():
    primary = config("gateway.example")
    same_gateway = config("gateway.example")
    independent = config("elsewhere.example")

    assert _pick_fallback([same_gateway, independent], same_gateway, primary) is independent


def test_the_explicit_fallback_wins_when_it_is_independent():
    primary = config("gateway.example")
    other = config("first.example")
    explicit = config("second.example")

    assert _pick_fallback([other, explicit], explicit, primary) is explicit


def test_the_explicit_fallback_is_still_used_when_it_is_all_there_is():
    primary = config("gateway.example")
    same_gateway = config("gateway.example")

    assert _pick_fallback([same_gateway], same_gateway, primary) is same_gateway


def test_an_unset_fallback_still_prefers_another_host():
    primary = config("gateway.example")
    same_gateway = config("gateway.example")
    independent = config("elsewhere.example")

    assert _pick_fallback([same_gateway, independent], None, primary) is independent


def test_no_eligible_provider_means_no_fallback():
    assert _pick_fallback([], None, config("gateway.example")) is None