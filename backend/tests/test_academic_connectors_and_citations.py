"""Offline unit tests for OpenAlex/Crossref connectors, deduplication, and APA 7."""

from __future__ import annotations

import httpx

from app.search.academic import (
    AcademicWorkCandidate,
    CrossrefConnector,
    OpenAlexConnector,
    deduplicate_works,
    normalize_doi,
    normalize_title,
    parse_crossref_work,
    parse_openalex_work,
    reconstruct_openalex_abstract,
    search_academic_works,
)
from app.services.citations import format_apa7


def test_normalize_doi_and_title() -> None:
    assert normalize_doi("https://doi.org/10.1000/XYZ123") == "10.1000/xyz123"
    assert normalize_doi("doi: 10.1000/ABC") == "10.1000/abc"
    assert normalize_doi("not-a-doi") is None
    assert normalize_doi(None) is None
    assert normalize_title("Water Quality: A Review!") == "water quality a review"


def test_reconstruct_openalex_abstract() -> None:
    idx = {"Nitrate": [0], "levels": [1], "rose": [2], "sharply.": [3]}
    assert reconstruct_openalex_abstract(idx) == "Nitrate levels rose sharply."
    assert reconstruct_openalex_abstract(None) is None
    assert reconstruct_openalex_abstract({}) is None


def test_parse_and_deduplicate_openalex_and_crossref() -> None:
    oa_raw = {
        "id": "https://openalex.org/W123",
        "title": "Solar Microgrids in Rural Areas",
        "doi": "https://doi.org/10.1234/solar.2025",
        "publication_year": 2025,
        "authorships": [{"author": {"display_name": "Maria Santos"}}],
        "primary_location": {
            "source": {"display_name": "Energy Policy"},
            "landing_page_url": "https://example.org/oa",
        },
        "open_access": {"is_oa": True, "oa_url": "https://example.org/paper.pdf"},
        "abstract_inverted_index": {"Clean": [0], "energy": [1], "works.": [2]},
    }
    cr_raw = {
        "DOI": "10.1234/SOLAR.2025",
        "title": ["Solar Microgrids in Rural Areas"],
        "author": [{"given": "Maria", "family": "Santos"}],
        "published-print": {"date-parts": [[2025]]},
        "container-title": ["Energy Policy"],
        "publisher": "Elsevier",
    }
    oa = parse_openalex_work(oa_raw)
    cr = parse_crossref_work(cr_raw)
    assert oa is not None and cr is not None
    assert oa.access_label == "open_access"
    assert cr.access_label == "metadata_only"

    merged = deduplicate_works([cr, oa])
    assert len(merged) == 1
    assert merged[0].abstract == "Clean energy works."
    assert merged[0].is_open_access is True
    assert set(merged[0].provenance.keys()) == {"crossref", "openalex"}


async def test_search_academic_works_degrades_gracefully_on_outage() -> None:
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="down")

    def ok_oa(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W1",
                        "title": "Climate Resilience Study",
                        "publication_year": 2024,
                        "authorships": [{"author": {"display_name": "Jose Rizal"}}],
                    }
                ]
            },
        )

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(ok_oa)) as oa_client,
        httpx.AsyncClient(transport=httpx.MockTransport(failing)) as cr_client,
    ):
        items, used, warnings = await search_academic_works(
            "climate resilience",
            openalex=OpenAlexConnector(http_client=oa_client),
            crossref=CrossrefConnector(http_client=cr_client),
        )
    assert len(items) == 1
    assert used == ["openalex"]
    assert len(warnings) == 1
    assert "Crossref" in warnings[0]


def test_format_apa7_complete_and_missing_warnings() -> None:
    complete = AcademicWorkCandidate(
        title="Testing APA Formatting",
        authors=["Juan Dela Cruz", "Maria Santos"],
        publication_year=2024,
        venue="Philippine Journal of Science",
        doi="10.5555/pjs.2024",
    )
    apa, warnings = format_apa7(complete)
    assert "Cruz, J. D., & Santos, M." in apa
    assert "(2024)." in apa
    assert "https://doi.org/10.5555/pjs.2024" in apa
    assert warnings == []

    sparse = AcademicWorkCandidate(title="Incomplete Record")
    sparse_apa, sparse_warnings = format_apa7(sparse)
    assert "(n.d.)." in sparse_apa
    assert "Missing author(s)" in sparse_warnings
    assert "Missing publication year" in sparse_warnings
    assert "Missing journal/venue" in sparse_warnings
    assert "Missing DOI and URL" in sparse_warnings
