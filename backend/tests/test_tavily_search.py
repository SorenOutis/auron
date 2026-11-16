"""Tavily search against a mock transport (plan 5.2). No network."""

from __future__ import annotations

import json

import httpx
import pytest

from app.providers.base import ErrorClass
from app.search.base import SearchError
from app.search.tavily import TavilySearchProvider


def build(handler, *, api_key: str = "tvly-test-key", **kwargs) -> TavilySearchProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TavilySearchProvider(api_key, client=client, **kwargs)


def json_response(payload, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, json=payload)


async def test_request_is_shaped_for_the_tavily_api():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("Authorization")
        seen["body"] = json.loads(request.content)
        return json_response({"results": []})

    await build(handler).search("nitrate in river water", limit=5)

    assert seen["url"] == "https://api.tavily.com/search"
    assert seen["auth"] == "Bearer tvly-test-key"
    assert seen["body"]["query"] == "nitrate in river water"
    assert seen["body"]["max_results"] == 5
    # Raw content would arrive as HTML and need a second parse; the extracted text is
    # the whole reason Tavily is the default.
    assert seen["body"]["include_raw_content"] is False


async def test_results_are_parsed_into_search_results():
    payload = {
        "results": [
            {
                "title": "Water report",
                "url": "https://example.org/report",
                "content": "Nitrate averaged 4.1 mg/L.",
            }
        ]
    }
    results = await build(lambda _: json_response(payload)).search("nitrate")

    assert len(results) == 1
    assert results[0].title == "Water report"
    assert results[0].url == "https://example.org/report"
    assert results[0].source_id is None  # assigned by Auron, not the provider
    assert results[0].content_truncated is False


async def test_html_in_extracted_content_is_stripped():
    payload = {
        "results": [
            {
                "title": "T",
                "url": "https://example.org/x",
                "content": "<p>Real text</p><script>bad()</script>",
            }
        ]
    }
    results = await build(lambda _: json_response(payload)).search("q")

    assert "Real text" in results[0].content
    assert "bad" not in results[0].content


async def test_long_content_is_truncated_and_flagged():
    payload = {
        "results": [
            {"title": "T", "url": "https://example.org/x", "content": "word " * 2000}
        ]
    }
    results = await build(lambda _: json_response(payload), content_limit=200).search("q")

    assert results[0].content_truncated is True
    assert len(results[0].content) <= 202


async def test_results_without_content_are_dropped():
    # A citation that cannot be read cannot be checked, so an empty result is not a
    # source. Admitting it would let the writer cite a page nobody can verify.
    payload = {
        "results": [
            {"title": "Empty", "url": "https://example.org/empty", "content": ""},
            {"title": "Real", "url": "https://example.org/real", "content": "Text."},
        ]
    }
    results = await build(lambda _: json_response(payload)).search("q")

    assert [result.url for result in results] == ["https://example.org/real"]


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (401, ErrorClass.AUTH),
        (403, ErrorClass.AUTH),
        (429, ErrorClass.RATE_LIMIT),
        (402, ErrorClass.QUOTA),
        (500, ErrorClass.CONNECTION),
        (503, ErrorClass.CONNECTION),
        (400, ErrorClass.INVALID_CONFIG),
    ],
)
async def test_http_failures_are_classified(status_code, expected):
    provider = build(lambda _: httpx.Response(status_code, text="upstream said no"))
    with pytest.raises(SearchError) as caught:
        await provider.search("q")

    assert caught.value.error_class is expected
    assert caught.value.status_code == status_code


async def test_transport_failure_is_a_connection_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(SearchError) as caught:
        await build(handler).search("q")

    assert caught.value.error_class is ErrorClass.CONNECTION
    assert caught.value.retryable is True


async def test_timeout_is_a_connection_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(SearchError) as caught:
        await build(handler).search("q")

    assert caught.value.error_class is ErrorClass.CONNECTION


async def test_non_json_body_is_reported_rather_than_swallowed():
    provider = build(lambda _: httpx.Response(200, text="<html>not json</html>"))
    with pytest.raises(SearchError) as caught:
        await provider.search("q")

    assert "not JSON" in str(caught.value)


def test_missing_api_key_refuses_to_construct():
    # The alternative is a provider that silently returns nothing, which reads in the UI
    # as an empty research step instead of a missing configuration.
    with pytest.raises(SearchError) as caught:
        TavilySearchProvider("   ")

    assert caught.value.error_class is ErrorClass.INVALID_CONFIG
    assert "TAVILY_API_KEY" in str(caught.value)


def test_build_search_provider_names_the_missing_variable():
    from app.core.settings import Settings
    from app.search import build_search_provider

    settings = Settings(_env_file=None, tavily_api_key="")
    with pytest.raises(SearchError) as caught:
        build_search_provider(settings)

    assert "TAVILY_API_KEY" in str(caught.value)


def test_build_search_provider_returns_tavily_when_configured():
    from app.core.settings import Settings
    from app.search import build_search_provider

    provider = build_search_provider(Settings(_env_file=None, tavily_api_key="tvly-x"))
    assert isinstance(provider, TavilySearchProvider)
