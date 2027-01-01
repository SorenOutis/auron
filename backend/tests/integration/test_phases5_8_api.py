"""Live-PostgreSQL integration tests for Phases 5-8 documents, stats, defense & integrity."""

from __future__ import annotations

import base64

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.db.models import User

pytestmark = pytest.mark.integration


async def test_documents_versions_search_stats_defense_and_integrity(client: AsyncClient) -> None:
    proj = (await client.post("/api/projects", json={"title": "Capstone Study"})).json()
    project_id = proj["id"]

    # Add a source to verify integrity & defense grounding.
    await client.post(
        f"/api/projects/{project_id}/sources",
        json={
            "work": {
                "title": "Rural Energy Transitions",
                "authors": ["Maria Santos"],
                "publication_year": 2024,
                "venue": "Energy Policy",
                "doi": "10.1234/energy.2024",
            }
        },
    )

    # Create manuscript + save version + restore version.
    doc = await client.post(
        f"/api/projects/{project_id}/documents",
        json={"title": "Chapter 1", "content": "Solar adoption improves rural resilience."},
    )
    assert doc.status_code == 201
    doc_id = doc.json()["id"]

    v2 = await client.post(
        f"/api/documents/{doc_id}/versions",
        json={"content": "Revised draft citing Santos (2024) on solar microgrids.", "note": "v2"},
    )
    assert v2.status_code == 201
    assert v2.json()["version_number"] == 2

    versions = (await client.get(f"/api/documents/{doc_id}/versions")).json()
    assert len(versions) == 2
    v1_id = versions[-1]["id"]

    restored = await client.post(f"/api/documents/{doc_id}/restore/{v1_id}")
    assert restored.status_code == 200
    assert restored.json()["version_number"] == 3

    # Scoped passage search.
    hits = (
        await client.get(f"/api/projects/{project_id}/documents/search?q=solar+resilience")
    ).json()
    assert len(hits) >= 1
    assert hits[0]["document_id"] == doc_id

    # Upload CSV dataset, preview, and run deterministic analysis.
    csv_b64 = base64.b64encode(b"group,score\nA,10\nA,12\nB,20\nB,22\n").decode("ascii")
    ds = await client.post(
        f"/api/projects/{project_id}/documents/upload",
        json={"filename": "scores.csv", "content_base64": csv_b64},
    )
    assert ds.status_code == 201
    ds_id = ds.json()["id"]

    preview = await client.get(f"/api/datasets/{ds_id}/preview")
    assert preview.status_code == 200
    assert preview.json()["row_count"] == 4

    analysis = await client.post(
        f"/api/datasets/{ds_id}/analyze",
        json={"method": "descriptive", "columns": ["score"]},
    )
    assert analysis.status_code == 201
    assert analysis.json()["result_json"]["columns"]["score"]["mean"] == 16.0

    # Defense session lifecycle.
    defense = await client.post(
        f"/api/projects/{project_id}/defense-sessions",
        json={"document_id": doc_id, "question_count": 3},
    )
    assert defense.status_code == 201
    def_id = defense.json()["id"]
    assert len(defense.json()["questions_json"]) == 3

    answered = await client.post(
        f"/api/defense-sessions/{def_id}/answer",
        json={"question_index": 0, "answer": "This study addresses energy resilience using data."},
    )
    assert answered.status_code == 200
    assert len(answered.json()["answers_json"]) == 1

    finished = await client.post(f"/api/defense-sessions/{def_id}/finish")
    assert finished.status_code == 200
    assert finished.json()["status"] == "finished"
    assert finished.json()["summary_json"]["questions_answered"] == 1

    # Integrity report.
    integrity = await client.get(
        f"/api/projects/{project_id}/integrity-check?document_id={doc_id}"
    )
    assert integrity.status_code == 200
    assert "not a plagiarism" in integrity.json()["disclaimer"].lower()

    # Delete document cleanly.
    assert (await client.delete(f"/api/documents/{ds_id}")).status_code == 204


async def test_phases5_8_cross_user_isolation(client: AsyncClient, other_user: User) -> None:
    proj = (await client.post("/api/projects", json={"title": "Secret Project"})).json()
    doc = (
        await client.post(
            f"/api/projects/{proj['id']}/documents",
            json={"title": "Private Draft", "content": "Confidential text"},
        )
    ).json()
    def_s = (
        await client.post(
            f"/api/projects/{proj['id']}/defense-sessions",
            json={"question_count": 3},
        )
    ).json()

    app = client._transport.app  # type: ignore[attr-defined]
    prev = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: other_user
    try:
        assert (await client.get(f"/api/documents/{doc['id']}")).status_code == 404
        assert (await client.delete(f"/api/documents/{doc['id']}")).status_code == 404
        assert (await client.get(f"/api/defense-sessions/{def_s['id']}")).status_code == 404
        assert (
            await client.get(f"/api/projects/{proj['id']}/documents/search?q=confidential")
        ).status_code == 404
        assert (await client.get(f"/api/projects/{proj['id']}/integrity-check")).status_code == 404
    finally:
        if prev is not None:
            app.dependency_overrides[get_current_user] = prev
