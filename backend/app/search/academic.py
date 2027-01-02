"""Academic discovery connectors (OpenAlex & Crossref) with deduplication.

Never fabricates missing metadata and never raises uncaught transport errors to callers:
a provider outage returns a clear warning so the UI can show a degraded state honestly.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_USER_AGENT = "AuronAcademic/0.2 (+https://github.com/SorenOutis/auron)"
_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize_doi(doi: str | None) -> str | None:
    """Return a lowercase canonical DOI without URL/prefix wrappers, or None."""
    if not doi:
        return None
    cleaned = _DOI_PREFIX_RE.sub("", doi.strip()).strip().lower()
    if not cleaned or "/" not in cleaned:
        return None
    return cleaned[:255]


def normalize_title(title: str) -> str:
    """Lowercase alphanumeric single-spaced title key for deterministic matching."""
    return _NON_ALNUM_RE.sub(" ", title.lower()).strip()[:500]


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    """Rebuild abstract text from OpenAlex's ``abstract_inverted_index``."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return None
    positions: dict[int, str] = {}
    for token, indices in inverted_index.items():
        if not isinstance(indices, list):
            continue
        for pos in indices:
            if isinstance(pos, int) and pos >= 0:
                positions[pos] = token
    if not positions:
        return None
    return " ".join(positions[i] for i in sorted(positions))


@dataclass
class AcademicWorkCandidate:
    title: str
    authors: list[str] = field(default_factory=list)
    publication_year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    publisher: str | None = None
    work_type: str | None = None
    is_open_access: bool = False
    landing_page_url: str | None = None
    full_text_url: str | None = None
    provenance: dict[str, str] = field(default_factory=dict)

    @property
    def access_label(self) -> str:
        if self.is_open_access and self.full_text_url:
            return "open_access"
        if self.abstract:
            return "abstract_only"
        return "metadata_only"


def _first_author_last(authors: list[str]) -> str:
    if not authors:
        return ""
    parts = authors[0].strip().split()
    return _NON_ALNUM_RE.sub("", parts[-1].lower()) if parts else ""


def _merge_candidate(base: AcademicWorkCandidate, incoming: AcademicWorkCandidate) -> None:
    if not base.doi and incoming.doi:
        base.doi = incoming.doi
    if not base.authors and incoming.authors:
        base.authors = incoming.authors
    if base.publication_year is None and incoming.publication_year is not None:
        base.publication_year = incoming.publication_year
    if not base.venue and incoming.venue:
        base.venue = incoming.venue
    if not base.abstract and incoming.abstract:
        base.abstract = incoming.abstract
    if not base.publisher and incoming.publisher:
        base.publisher = incoming.publisher
    if not base.work_type and incoming.work_type:
        base.work_type = incoming.work_type
    if not base.is_open_access and incoming.is_open_access:
        base.is_open_access = True
    if not base.landing_page_url and incoming.landing_page_url:
        base.landing_page_url = incoming.landing_page_url
    if not base.full_text_url and incoming.full_text_url:
        base.full_text_url = incoming.full_text_url
    for provider, ext_id in incoming.provenance.items():
        base.provenance.setdefault(provider, ext_id)


def deduplicate_works(candidates: list[AcademicWorkCandidate]) -> list[AcademicWorkCandidate]:
    """Deduplicate by normalized DOI first, then (normalized_title, first_author, year)."""
    by_doi: dict[str, AcademicWorkCandidate] = {}
    by_key: dict[tuple[str, str, int | None], AcademicWorkCandidate] = {}
    result: list[AcademicWorkCandidate] = []

    for item in candidates:
        doi = normalize_doi(item.doi)
        item.doi = doi
        if doi and doi in by_doi:
            _merge_candidate(by_doi[doi], item)
            continue

        title_key = normalize_title(item.title)
        match_key = (title_key, _first_author_last(item.authors), item.publication_year)
        if title_key and match_key in by_key:
            existing = by_key[match_key]
            _merge_candidate(existing, item)
            if doi and doi not in by_doi:
                by_doi[doi] = existing
            continue

        if doi:
            by_doi[doi] = item
        if title_key:
            by_key[match_key] = item
        result.append(item)

    return result


def parse_openalex_work(raw: dict[str, Any]) -> AcademicWorkCandidate | None:
    title = (raw.get("title") or "").strip()
    if not title:
        return None
    authors: list[str] = []
    for auth in raw.get("authorships") or []:
        name = ((auth or {}).get("author") or {}).get("display_name")
        if name:
            authors.append(str(name).strip())
    primary_loc = raw.get("primary_location") or {}
    source = primary_loc.get("source") or {}
    oa = raw.get("open_access") or {}
    ext_id = str(raw.get("id") or "")
    return AcademicWorkCandidate(
        title=title,
        authors=authors,
        publication_year=raw.get("publication_year"),
        venue=source.get("display_name"),
        doi=normalize_doi(raw.get("doi")),
        abstract=reconstruct_openalex_abstract(raw.get("abstract_inverted_index")),
        publisher=source.get("host_organization_name"),
        work_type=raw.get("type"),
        is_open_access=bool(oa.get("is_oa")),
        landing_page_url=primary_loc.get("landing_page_url") or (
            f"https://doi.org/{normalize_doi(raw.get('doi'))}" if raw.get("doi") else None
        ),
        full_text_url=oa.get("oa_url") or primary_loc.get("pdf_url"),
        provenance={"openalex": ext_id} if ext_id else {"openalex": "search"},
    )


def parse_crossref_work(raw: dict[str, Any]) -> AcademicWorkCandidate | None:
    titles = raw.get("title") or []
    title = str(titles[0]).strip() if titles else ""
    if not title:
        return None
    authors: list[str] = []
    for author in raw.get("author") or []:
        given = str((author or {}).get("given") or "").strip()
        family = str((author or {}).get("family") or "").strip()
        full = f"{given} {family}".strip()
        if full:
            authors.append(full)
    year: int | None = None
    for date_key in ("published-print", "published-online", "issued", "created"):
        parts = ((raw.get(date_key) or {}).get("date-parts") or [[]])[0]
        if parts and isinstance(parts[0], int):
            year = parts[0]
            break
    containers = raw.get("container-title") or []
    venue = str(containers[0]).strip() if containers else None
    doi = normalize_doi(raw.get("DOI"))
    raw_abstract = raw.get("abstract")
    abstract = (
        re.sub(r"<[^>]+>", "", str(raw_abstract)).strip() if raw_abstract else None
    )
    return AcademicWorkCandidate(
        title=title,
        authors=authors,
        publication_year=year,
        venue=venue,
        doi=doi,
        abstract=abstract or None,
        publisher=raw.get("publisher"),
        work_type=raw.get("type"),
        is_open_access=False,
        landing_page_url=raw.get("URL") or (f"https://doi.org/{doi}" if doi else None),
        full_text_url=None,
        provenance={"crossref": doi or "search"},
    )


class OpenAlexConnector:
    BASE_URL = "https://api.openalex.org/works"

    def __init__(self, http_client: httpx.AsyncClient | None = None, timeout_s: float = 12.0):
        self._client = http_client
        self._timeout_s = timeout_s

    async def search(
        self,
        query: str,
        *,
        limit: int = 10,
        year_from: int | None = None,
        year_to: int | None = None,
        open_access_only: bool = False,
    ) -> list[AcademicWorkCandidate]:
        params: dict[str, Any] = {"search": query, "per-page": min(max(limit, 1), 25)}
        filters: list[str] = []
        if year_from is not None:
            filters.append(f"from_publication_date:{year_from}-01-01")
        if year_to is not None:
            filters.append(f"to_publication_date:{year_to}-12-31")
        if open_access_only:
            filters.append("is_oa:true")
        if filters:
            params["filter"] = ",".join(filters)

        headers = {"User-Agent": _USER_AGENT}
        if self._client is not None:
            resp = await self._client.get(
                self.BASE_URL, params=params, headers=headers, timeout=self._timeout_s
            )
        else:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    self.BASE_URL, params=params, headers=headers, timeout=self._timeout_s
                )
        resp.raise_for_status()
        data = resp.json()
        parsed = [parse_openalex_work(item) for item in data.get("results") or []]
        return [item for item in parsed if item is not None]


class CrossrefConnector:
    BASE_URL = "https://api.crossref.org/works"

    def __init__(self, http_client: httpx.AsyncClient | None = None, timeout_s: float = 12.0):
        self._client = http_client
        self._timeout_s = timeout_s

    async def search(
        self,
        query: str,
        *,
        limit: int = 10,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[AcademicWorkCandidate]:
        params: dict[str, Any] = {"query": query, "rows": min(max(limit, 1), 25)}
        filters: list[str] = []
        if year_from is not None:
            filters.append(f"from-pub-date:{year_from}")
        if year_to is not None:
            filters.append(f"until-pub-date:{year_to}")
        if filters:
            params["filter"] = ",".join(filters)

        headers = {"User-Agent": _USER_AGENT}
        if self._client is not None:
            resp = await self._client.get(
                self.BASE_URL, params=params, headers=headers, timeout=self._timeout_s
            )
        else:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    self.BASE_URL, params=params, headers=headers, timeout=self._timeout_s
                )
        resp.raise_for_status()
        message = (resp.json() or {}).get("message") or {}
        parsed = [parse_crossref_work(item) for item in message.get("items") or []]
        return [item for item in parsed if item is not None]

    async def resolve_doi(self, doi: str) -> AcademicWorkCandidate | None:
        normalized = normalize_doi(doi)
        if not normalized:
            return None
        url = f"{self.BASE_URL}/{normalized}"
        headers = {"User-Agent": _USER_AGENT}
        if self._client is not None:
            resp = await self._client.get(url, headers=headers, timeout=self._timeout_s)
        else:
            async with httpx.AsyncClient() as client:
                resp = await client.get(url, headers=headers, timeout=self._timeout_s)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        message = (resp.json() or {}).get("message") or {}
        return parse_crossref_work(message)


async def search_academic_works(
    query: str,
    *,
    limit: int = 10,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access_only: bool = False,
    openalex: OpenAlexConnector | None = None,
    crossref: CrossrefConnector | None = None,
) -> tuple[list[AcademicWorkCandidate], list[str], list[str]]:
    """Query OpenAlex and Crossref with graceful degradation.

    Returns ``(deduplicated_results, providers_used, warnings)``.
    """
    oa = openalex or OpenAlexConnector()
    cr = crossref or CrossrefConnector()
    combined: list[AcademicWorkCandidate] = []
    providers_used: list[str] = []
    warnings: list[str] = []

    try:
        oa_results = await oa.search(
            query,
            limit=limit,
            year_from=year_from,
            year_to=year_to,
            open_access_only=open_access_only,
        )
        combined.extend(oa_results)
        providers_used.append("openalex")
    except Exception as exc:  # noqa: BLE001
        logger.warning("OpenAlex search failed: %s", exc)
        warnings.append("OpenAlex is temporarily unavailable; showing remaining sources.")

    if not open_access_only:
        try:
            cr_results = await cr.search(
                query,
                limit=limit,
                year_from=year_from,
                year_to=year_to,
            )
            combined.extend(cr_results)
            providers_used.append("crossref")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Crossref search failed: %s", exc)
            warnings.append("Crossref is temporarily unavailable; showing remaining sources.")

    return deduplicate_works(combined)[:limit], providers_used, warnings
