"""Search providers (plan 5.2)."""

from __future__ import annotations

from app.core.settings import Settings
from app.providers.base import ErrorClass
from app.search.base import SearchError, SearchProvider, SearchResult
from app.search.fake import CORPUS, FakeSearchProvider
from app.search.sanitize import DEFAULT_CONTENT_LIMIT, strip_html, truncate
from app.search.tavily import TavilySearchProvider

__all__ = [
    "CORPUS",
    "DEFAULT_CONTENT_LIMIT",
    "FakeSearchProvider",
    "SearchError",
    "SearchProvider",
    "SearchResult",
    "TavilySearchProvider",
    "build_search_provider",
    "strip_html",
    "truncate",
]


def build_search_provider(settings: Settings) -> SearchProvider:
    """Construct the configured search backend, or raise a classified error.

    Raising here rather than returning None keeps the failure at the boundary: the run
    records `search_unavailable` with the missing variable named, instead of the
    research step failing later with something vaguer.
    """
    if not settings.tavily_api_key.strip():
        raise SearchError(
            "TAVILY_API_KEY is not set, so the research step cannot retrieve sources",
            error_class=ErrorClass.INVALID_CONFIG,
        )
    return TavilySearchProvider(settings.tavily_api_key)
