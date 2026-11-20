"""Factories the workflow engine uses to obtain providers and a search tool.

They live behind a tiny registry so tests can substitute `FakeProvider` and
`FakeSearchProvider` without the production path knowing anything about testing. The
alternative — an environment flag that switches the product to fakes — is the kind of
seam that eventually ships enabled, and a run that silently produced fixture text would
be worse than one that fails.

Defaults are the real implementations. `set_factories()` is used by the test suite and
restored in teardown.
"""

from __future__ import annotations

from collections.abc import Callable

from app.core.settings import Settings
from app.db.models import ProviderConfig
from app.providers.base import ModelProvider
from app.search import build_search_provider
from app.search.base import SearchProvider
from app.services.providers import build_provider

ProviderFactory = Callable[[ProviderConfig, Settings], ModelProvider]
SearchFactory = Callable[[Settings], SearchProvider]

_provider_factory: ProviderFactory = build_provider
_search_factory: SearchFactory = build_search_provider


def get_provider_factory() -> ProviderFactory:
    return _provider_factory


def get_search_factory() -> SearchFactory:
    return _search_factory


#: Distinguishes "leave this one alone" from "restore the real one". Without it, a test
#: that only wanted to swap the model silently got the real search provider back — which
#: means a suite that is supposed to be offline quietly called Tavily on a machine that had
#: the key, and failed with `search_unavailable` on CI, where it did not.
_UNSET = object()


def set_factories(
    *,
    provider: ProviderFactory | None | object = _UNSET,
    search: SearchFactory | None | object = _UNSET,
) -> None:
    """Swap the builders a run uses.

    An omitted argument is left as it was; passing `None` explicitly restores the real
    implementation. `reset_factories()` restores both.
    """
    global _provider_factory, _search_factory
    if provider is not _UNSET:
        _provider_factory = provider or build_provider  # type: ignore[assignment]
    if search is not _UNSET:
        _search_factory = search or build_search_provider  # type: ignore[assignment]


def reset_factories() -> None:
    set_factories(provider=None, search=None)


def make_search_provider(settings: Settings) -> SearchProvider:
    return _search_factory(settings)


def make_provider(config: ProviderConfig, settings: Settings) -> ModelProvider:
    return _provider_factory(config, settings)
