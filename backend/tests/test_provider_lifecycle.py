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


async def test_verify_structured_output_tolerates_think_blocks_and_fences():
    from app.providers.base import verify_structured_output

    captured: dict[str, int] = {}

    class ReasoningFake(FakeProvider):
        async def complete(self, messages, **kwargs):
            captured["max_tokens"] = kwargs["max_tokens"]
            return await super().complete(messages, **kwargs)

    provider = ReasoningFake(
        responses=['<think>checking schema</think>\n```json\n{"ok": true, "note": "probe"}\n```']
    )
    result = await verify_structured_output(provider)

    assert result.verified is True
    assert provider.structured_output_verified is True
    assert captured["max_tokens"] >= 512


async def test_verify_structured_output_reports_empty_content():
    from app.providers.base import verify_structured_output

    provider = FakeProvider(responses=[""])
    result = await verify_structured_output(provider)

    assert result.verified is False
    assert "empty content" in (result.reason or "")
