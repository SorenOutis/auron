"""Tavily search (plan 5.2).

Tavily is the default because one call returns ranked results **with extracted page
content**, which removes a separate fetch-and-parse step and its failure modes.

The API key is required. When it is missing this provider refuses to construct, and the
run fails with `search_unavailable` naming the missing variable — an honest failure
beats a research step that quietly invents its sources.
"""

from __future__ import annotations

import httpx

from app.providers.base import ErrorClass
from app.search.base import SearchError, SearchResult
from app.search.sanitize import DEFAULT_CONTENT_LIMIT, strip_html, truncate

TAVILY_ENDPOINT = "https://api.tavily.com/search"


class TavilySearchProvider:
    def __init__(
        self,
        api_key: str,
        *,
        endpoint: str = TAVILY_ENDPOINT,
        timeout_s: float = 30.0,
        search_depth: str = "basic",
        content_limit: int = DEFAULT_CONTENT_LIMIT,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key.strip():
            raise SearchError(
                "TAVILY_API_KEY is not set, so the research step has no way to retrieve sources",
                error_class=ErrorClass.INVALID_CONFIG,
            )
        self._api_key = api_key.strip()
        self._endpoint = endpoint
        self._timeout_s = timeout_s
        self._search_depth = search_depth
        self._content_limit = content_limit
        self._client = client

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        payload = {
            "query": query,
            "max_results": max(1, min(limit, 20)),
            "search_depth": self._search_depth,
            "include_answer": False,
            "include_raw_content": False,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            if self._client is not None:
                response = await self._client.post(
                    self._endpoint, json=payload, headers=headers, timeout=self._timeout_s
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout_s) as client:
                    response = await client.post(self._endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise SearchError(
                f"search request timed out after {self._timeout_s:g}s",
                error_class=ErrorClass.CONNECTION,
            ) from exc
        except httpx.TransportError as exc:
            raise SearchError(
                f"could not reach the search API ({type(exc).__name__})",
                error_class=ErrorClass.CONNECTION,
            ) from exc

        if response.status_code >= 400:
            raise _classify(response)

        try:
            body = response.json()
        except ValueError as exc:
            raise SearchError(
                "search API returned a body that is not JSON",
                error_class=ErrorClass.UNKNOWN,
                detail=response.text[:300],
            ) from exc

        results: list[SearchResult] = []
        for item in body.get("results", []):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or url or "Untitled source").strip()
            content = strip_html(str(item.get("content") or ""))
            if not content:
                # A result with no extracted text is a citation that cannot be
                # checked, so it is not admitted as a source at all.
                continue
            content, truncated = truncate(content, self._content_limit)
            results.append(
                SearchResult(
                    title=title[:500],
                    url=url[:2000],
                    content=content,
                    # Recorded rather than silently applied: the run should say that
                    # it read fewer characters than the page held.
                    content_truncated=truncated,
                )
            )
        return results


def _classify(response: httpx.Response) -> SearchError:
    status = response.status_code
    detail = response.text[:300]
    if status in (401, 403):
        error_class = ErrorClass.AUTH
        message = "search API rejected the credential"
    elif status == 429:
        error_class = ErrorClass.RATE_LIMIT
        message = "search API rate limit exceeded"
    elif status == 402:
        error_class = ErrorClass.QUOTA
        message = "search API quota exhausted"
    elif status >= 500:
        error_class = ErrorClass.CONNECTION
        message = f"search API failed with HTTP {status}"
    else:
        error_class = ErrorClass.INVALID_CONFIG
        message = f"search API rejected the request with HTTP {status}"
    return SearchError(message, error_class=error_class, status_code=status, detail=detail)
