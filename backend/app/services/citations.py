"""Deterministic APA 7 citation formatter (Phase 4).

Flags missing bibliographic fields honestly instead of fabricating authors, years,
venues, or DOIs.
"""

from __future__ import annotations

from typing import Any


def _format_author_apa(full_name: str) -> str:
    parts = [p for p in full_name.strip().split() if p]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    surname = parts[-1]
    initials = " ".join(f"{p[0].upper()}." for p in parts[:-1] if p[0].isalpha())
    return f"{surname}, {initials}" if initials else surname


def format_authors_apa7(authors: list[str]) -> str:
    formatted = [_format_author_apa(a) for a in authors if a and a.strip()]
    formatted = [a for a in formatted if a]
    if not formatted:
        return ""
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]}, & {formatted[1]}"
    if len(formatted) <= 20:
        return ", ".join(formatted[:-1]) + f", & {formatted[-1]}"
    return ", ".join(formatted[:19]) + f", ... {formatted[-1]}"


def format_apa7(work: Any) -> tuple[str, list[str]]:
    """Return ``(apa7_reference, missing_field_warnings)`` for an ``AcademicWork``."""
    warnings: list[str] = []
    authors_raw = list(getattr(work, "authors_json", None) or getattr(work, "authors", None) or [])
    authors_str = format_authors_apa7(authors_raw)
    if not authors_str:
        warnings.append("Missing author(s)")

    year = getattr(work, "publication_year", None)
    year_str = f"({year})." if year else "(n.d.)."
    if not year:
        warnings.append("Missing publication year")

    title = (getattr(work, "title", None) or "").strip().rstrip(".")
    title_str = f"{title}." if title else ""
    if not title:
        warnings.append("Missing title")

    venue = (getattr(work, "venue", None) or "").strip().rstrip(".")
    venue_str = f"{venue}." if venue else ""
    if not venue:
        warnings.append("Missing journal/venue")

    doi = (getattr(work, "normalized_doi", None) or getattr(work, "doi", None) or "").strip()
    url = (getattr(work, "landing_page_url", None) or "").strip()
    if doi:
        locator = f"https://doi.org/{doi}"
    elif url:
        locator = url
        warnings.append("No DOI on record; using landing page URL")
    else:
        locator = ""
        warnings.append("Missing DOI and URL")

    parts = [p for p in (authors_str, year_str, title_str, venue_str, locator) if p]
    return " ".join(parts), warnings
