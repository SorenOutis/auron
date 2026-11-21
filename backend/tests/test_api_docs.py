"""`docs/API.md` is a promise; this test is what keeps it one.

A stale API document is worse than no document — it is confidently wrong. Nothing checked
this before, so the check is mechanical: every method+path the app serves must appear in the
document, and everything the document lists must exist. Parameter names are normalised
(`{id}` and `{run_id}` are the same thing to a reader), and an endpoint documented in prose
with a worked example counts, because `GET /api/health` is documented that way.

If this test fails after adding a route: document the route.
"""

from __future__ import annotations

import pathlib
import re

from app.main import create_app

DOC = pathlib.Path(__file__).parents[2] / "docs" / "API.md"

#: Endpoints documented in a section of their own rather than in a table row.
DOCUMENTED_IN_PROSE = {("GET", "/api/health")}

_METHODS = {"get", "post", "patch", "delete", "put"}
_ROW = re.compile(r"\|\s*`(GET|POST|PATCH|DELETE|PUT)`\s*\|\s*`([^`]+)`")


def _normalise(path: str) -> str:
    """`/api/runs/{run_id}` and `/api/runs/{id}?format=md` name the same route."""
    return re.sub(r"\{[^}]+\}", "{}", path.split("?")[0].replace("\\", ""))


def _served() -> set[tuple[str, str]]:
    spec = create_app().openapi()
    return {
        (method.upper(), _normalise(path))
        for path, operations in spec["paths"].items()
        for method in operations
        if method in _METHODS
    }


def _documented() -> set[tuple[str, str]]:
    text = DOC.read_text(encoding="utf-8")
    return {(method, _normalise(path)) for method, path in _ROW.findall(text)} | DOCUMENTED_IN_PROSE


def test_the_document_lists_nothing_the_app_does_not_serve():
    ghosts = sorted(_documented() - _served())
    assert not ghosts, f"docs/API.md describes routes that do not exist: {ghosts}"


def test_every_served_route_is_documented():
    missing = sorted(_served() - _documented())
    assert not missing, f"these routes are served but not in docs/API.md: {missing}"


def test_the_document_was_actually_parsed():
    """A regex that matches nothing would make both tests above pass by accident."""
    rows = _ROW.findall(DOC.read_text(encoding="utf-8"))
    assert len(rows) >= 20
