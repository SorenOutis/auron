"""The test seam between a run and the outside world.

`set_factories(provider=...)` used to restore the *real* search provider for anyone who did
not pass one too. That is the quietest kind of test bug: on a machine with a Tavily key the
suite made live search calls while claiming to be offline, and on CI — where the key is
absent — the same test failed with `search_unavailable` for a reason that had nothing to do
with what it asserted. Found in CI, on a test that had passed locally.

An omitted argument means "leave it alone"; `None` means "restore the real one".
"""

from __future__ import annotations

from app.core.settings import Settings
from app.workflows import runtime


def _fake_search(_settings: Settings) -> object:
    return object()


def _fake_provider(_settings: Settings) -> object:
    return object()


def test_swapping_the_provider_leaves_the_search_factory_alone():
    try:
        runtime.set_factories(search=_fake_search)
        runtime.set_factories(provider=_fake_provider)

        assert runtime.get_search_factory() is _fake_search
        assert runtime.get_provider_factory() is _fake_provider
    finally:
        runtime.reset_factories()


def test_an_explicit_none_restores_the_real_implementation():
    try:
        runtime.set_factories(provider=_fake_provider, search=_fake_search)

        runtime.set_factories(search=None)

        assert runtime.get_search_factory() is runtime.build_search_provider
        # The argument that was not mentioned is still the fake.
        assert runtime.get_provider_factory() is _fake_provider
    finally:
        runtime.reset_factories()


def test_reset_restores_both():
    try:
        runtime.set_factories(provider=_fake_provider, search=_fake_search)

        runtime.reset_factories()

        assert runtime.get_provider_factory() is runtime.build_provider
        assert runtime.get_search_factory() is runtime.build_search_provider
    finally:
        runtime.reset_factories()
