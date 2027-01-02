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

    # Single author, URL fallback, 3 authors, 21+ authors, and empty title.
    url_only = AcademicWorkCandidate(
        title="Web Study",
        authors=["Plato", "Aristotle", "Socrates"],
        publication_year=2023,
        landing_page_url="https://example.org/study",
    )
    url_apa, url_warnings = format_apa7(url_only)
    assert "Plato, Aristotle, & Socrates" in url_apa
    assert "https://example.org/study" in url_apa
    assert "No DOI on record; using landing page URL" in url_warnings

    many = AcademicWorkCandidate(
        title="Large Consortium Paper",
        authors=[f"Author {i}" for i in range(25)],
        publication_year=2022,
        venue="Nature",
        doi="10.1000/nature.2022",
    )
    many_apa, _ = format_apa7(many)
    assert "..." in many_apa

    empty_title = AcademicWorkCandidate(title="")
    _, empty_warnings = format_apa7(empty_title)
    assert "Missing title" in empty_warnings


async def test_openalex_and_crossref_filters_and_doi_resolution() -> None:
    def oa_handler(request: httpx.Request) -> httpx.Response:
        flt = request.url.params["filter"]
        assert "from_publication_date:2020-01-01" in flt
        assert "to_publication_date:2025-12-31" in flt
        assert "is_oa:true" in flt
        return httpx.Response(200, json={"results": [{"title": ""}]})

    def cr_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/10.1000/missing"):
            return httpx.Response(404)
        if request.url.path.endswith("/10.1000/found"):
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1000/found",
                        "title": ["Found Study"],
                        "abstract": "<jats:p>Clean text</jats:p>",
                    }
                },
            )
        return httpx.Response(
            200,
            json={"message": {"items": [{"title": ["CR Hit"], "DOI": "10.1000/hit"}]}},
        )

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(oa_handler)) as oa_client,
        httpx.AsyncClient(transport=httpx.MockTransport(cr_handler)) as cr_client,
    ):
        oa = OpenAlexConnector(http_client=oa_client)
        assert await oa.search("test", year_from=2020, year_to=2025, open_access_only=True) == []

        cr = CrossrefConnector(http_client=cr_client)
        hits = await cr.search("test", year_from=2020, year_to=2025)
        assert len(hits) == 1
        assert await cr.resolve_doi("10.1000/missing") is None
        assert await cr.resolve_doi("invalid") is None
        found = await cr.resolve_doi("https://doi.org/10.1000/found")
        assert found is not None and found.abstract == "Clean text"


def test_deduplicate_merges_by_title_author_year_without_doi() -> None:
    a = AcademicWorkCandidate(
        title="Urban Heat Islands",
        authors=["Ana Cruz"],
        publication_year=2021,
        provenance={"openalex": "W1"},
    )
    b = AcademicWorkCandidate(
        title="urban heat islands!",
        authors=["Ana Cruz"],
        publication_year=2021,
        venue="Urban Climate",
        abstract="Summary text",
        publisher="Elsevier",
        work_type="article",
        is_open_access=True,
        landing_page_url="https://example.org",
        full_text_url="https://example.org/full.pdf",
        doi="10.9999/uhi.2021",
        provenance={"crossref": "10.9999/uhi.2021"},
    )
    merged = deduplicate_works([a, b])
    assert len(merged) == 1
    assert merged[0].doi == "10.9999/uhi.2021"
    assert merged[0].venue == "Urban Climate"
    assert merged[0].full_text_url == "https://example.org/full.pdf"
