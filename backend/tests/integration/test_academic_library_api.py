"""Live-PostgreSQL integration tests for Phase 3/4 library, matrix, and citations."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.db.models import User

pytestmark = pytest.mark.integration

_SAMPLE_WORK = {
    "title": "Nitrate Mitigation in Rural Watersheds",
    "authors": ["Elena Reyes", "Mark Villanueva"],
    "publication_year": 2025,
    "venue": "Journal of Hydrology",
    "doi": "https://doi.org/10.1000/hydro.2025.001",
    "abstract": "Buffer strips reduced nitrate runoff by 34% across twelve sites.",
    "is_open_access": True,
    "full_text_url": "https://example.org/hydro.pdf",
    "provenance": {"openalex": "https://openalex.org/W999"},
}


async def test_library_project_sources_matrix_and_citations_flow(client: AsyncClient) -> None:
    proj_res = await client.post("/api/projects", json={"title": "Watershed Study"})
    assert proj_res.status_code == 201
    project_id = proj_res.json()["id"]

    saved = await client.post(
        "/api/library/sources",
        json={"work": _SAMPLE_WORK, "reading_status": "reading", "notes": "Key baseline paper"},
    )
    assert saved.status_code == 201
    lib_id = saved.json()["id"]
    work_id = saved.json()["work"]["id"]
    assert saved.json()["work"]["doi"] == "10.1000/hydro.2025.001"

    updated = await client.patch(
        f"/api/library/sources/{lib_id}", json={"reading_status": "reviewed"}
    )
    assert updated.status_code == 200
    assert updated.json()["reading_status"] == "reviewed"

    # Attach to project.
    attached = await client.post(f"/api/projects/{project_id}/sources", json={"work_id": work_id})
    assert attached.status_code == 201
    proj_src_id = attached.json()["id"]

    # Create literature matrix entry.
    matrix = await client.post(
        f"/api/projects/{project_id}/literature-matrix",
        json={
            "work_id": work_id,
            "theme": "Buffer strips",
            "findings": "34% nitrate reduction",
            "limitations": "Single growing season",
        },
    )
    assert matrix.status_code == 201
    entry_id = matrix.json()["id"]

    patched = await client.patch(
        f"/api/literature-matrix/{entry_id}", json={"design": "Quasi-experimental"}
    )
    assert patched.status_code == 200
    assert patched.json()["design"] == "Quasi-experimental"

    # APA 7 citations.
    citations = await client.get(f"/api/projects/{project_id}/citations")
    assert citations.status_code == 200
    assert len(citations.json()) == 1
    assert "Reyes, E." in citations.json()[0]["apa7"]
    assert "https://doi.org/10.1000/hydro.2025.001" in citations.json()[0]["apa7"]

    # List endpoints, duplicate saves, and project source metadata creation.
    assert len((await client.get("/api/library/sources")).json()) == 1
    dup_saved = await client.post("/api/library/sources", json={"work": _SAMPLE_WORK})
    assert dup_saved.status_code == 201
    assert dup_saved.json()["id"] == lib_id

    proj_sources = await client.get(f"/api/projects/{project_id}/sources")
    assert len(proj_sources.json()) == 1
    dup_attached = await client.post(
        f"/api/projects/{project_id}/sources", json={"work_id": work_id}
    )
    assert dup_attached.status_code == 201
    assert dup_attached.json()["id"] == proj_src_id

    assert len((await client.get(f"/api/projects/{project_id}/literature-matrix")).json()) == 1

    # Add a second source directly via work metadata (upsert path).
    via_work = await client.post(
        f"/api/projects/{project_id}/sources",
        json={
            "work": {
                "title": _SAMPLE_WORK["title"],
                "publication_year": 2025,
                "abstract": "Updated abstract",
                "venue": "Journal of Hydrology",
                "provenance": {"crossref": "10.1000/hydro.2025.001"},
            }
        },
    )
    assert via_work.status_code == 201

    # Cleanup endpoints.
    assert (await client.delete(f"/api/literature-matrix/{entry_id}")).status_code == 204
    assert (
        await client.delete(f"/api/projects/{project_id}/sources/{proj_src_id}")
    ).status_code == 204
    assert (await client.delete(f"/api/library/sources/{lib_id}")).status_code == 204


async def test_library_and_matrix_owner_isolation(
    client: AsyncClient, other_user: User
) -> None:
    proj_res = await client.post("/api/projects", json={"title": "Private Lit Project"})
    project_id = proj_res.json()["id"]
    saved = await client.post("/api/library/sources", json={"work": _SAMPLE_WORK})
    lib_id = saved.json()["id"]
    work_id = saved.json()["work"]["id"]
    matrix = await client.post(
        f"/api/projects/{project_id}/literature-matrix",
        json={"work_id": work_id, "theme": "Private"},
    )
    entry_id = matrix.json()["id"]

    app = client._transport.app  # type: ignore[attr-defined]
    prev = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: other_user
    try:
        assert (
            await client.patch(f"/api/library/sources/{lib_id}", json={"notes": "hack"})
        ).status_code == 404
        assert (await client.delete(f"/api/library/sources/{lib_id}")).status_code == 404
        assert (
            await client.patch(f"/api/literature-matrix/{entry_id}", json={"theme": "hack"})
        ).status_code == 404
        assert (await client.delete(f"/api/literature-matrix/{entry_id}")).status_code == 404
        assert (await client.get(f"/api/projects/{project_id}/citations")).status_code == 404
    finally:
        if prev is not None:
            app.dependency_overrides[get_current_user] = prev
