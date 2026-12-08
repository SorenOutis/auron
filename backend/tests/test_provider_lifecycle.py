"""Providers own HTTP clients; the resolver must release them."""

from __future__ import annotations

from app.providers.fake import FakeProvider
from app.providers.resolver import ProviderResolver


class CloseTrackingProvider(FakeProvider):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.close_calls = 0

    async def aclose(self) -> None:
        self.close_calls += 1


async def test_resolver_closes_both_providers_once():
    primary = CloseTrackingProvider()
    fallback = CloseTrackingProvider()
    resolver = ProviderResolver(primary=primary, fallback=fallback, max_retries=0)

    await resolver.aclose()

    assert primary.close_calls == 1
    assert fallback.close_calls == 1


async def test_resolver_tolerates_a_missing_fallback():
    primary = CloseTrackingProvider()
    resolver = ProviderResolver(primary=primary, max_retries=0)

    await resolver.aclose()

    assert primary.close_calls == 1
