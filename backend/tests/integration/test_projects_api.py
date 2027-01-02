"""Live-PostgreSQL integration tests for Phase 2 research projects & owner isolation."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.db.models import User

pytestmark = pytest.mark.integration


async def test_project_crud_archive_and_overview(client: AsyncClient) -> None:
    created = await client.post(
        "/api/projects",
        json={
            "title": "Water Quality Thesis",
            "topic": "Nitrate runoff in rural watersheds",
            "field": "Environmental Science",
            "project_type": "thesis",
            "stage": "planning",
            "research_questions": ["How do seasonal rains affect nitrate levels?"],
            "keywords": ["nitrate", "water"],
        },
    )
    assert created.status_code == 201
    proj = created.json()
    project_id = proj["id"]
    assert proj["status"] == "active"
    assert proj["project_type"] == "thesis"

    # Attach a workflow to the project and verify filtered listing.
    wf = await client.post(
        "/api/workflows",
        json={
            "title": "Literature check",
            "objective": "Review nitrate runoff literature from the past five years.",
            "project_id": project_id,
        },
    )
    assert wf.status_code == 201
    assert wf.json()["project_id"] == project_id

    listed_wf = await client.get(f"/api/workflows?project_id={project_id}")
    assert listed_wf.status_code == 200
    assert any(item["id"] == wf.json()["id"] for item in listed_wf.json()["items"])

    # Update & overview.
    updated = await client.patch(f"/api/projects/{project_id}", json={"stage": "literature"})
    assert updated.status_code == 200
    assert updated.json()["stage"] == "literature"

    overview = await client.get(f"/api/projects/{project_id}/overview")
    assert overview.status_code == 200
    assert overview.json()["workflow_count"] == 1

    # Archive hides from default list, include_archived=true reveals it.
    archived = await client.post(f"/api/projects/{project_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    active_list = await client.get("/api/projects")
    assert all(p["id"] != project_id for p in active_list.json())

    all_list = await client.get("/api/projects?include_archived=true")
    assert any(p["id"] == project_id for p in all_list.json())

    # Delete removes project; workflow remains intact with project_id=None after SET NULL.
    deleted = await client.delete(f"/api/projects/{project_id}")
    assert deleted.status_code == 204
    assert (await client.get(f"/api/projects/{project_id}")).status_code == 404


async def test_project_owner_isolation_returns_404(
    client: AsyncClient, other_user: User
) -> None:
    created = await client.post("/api/projects", json={"title": "Private Project"})
    assert created.status_code == 201
    project_id = created.json()["id"]

    app = client._transport.app  # type: ignore[attr-defined]
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: other_user
    try:
        assert (await client.get(f"/api/projects/{project_id}")).status_code == 404
        assert (
            await client.patch(f"/api/projects/{project_id}", json={"title": "Stolen"})
        ).status_code == 404
        assert (await client.post(f"/api/projects/{project_id}/archive")).status_code == 404
        assert (await client.get(f"/api/projects/{project_id}/overview")).status_code == 404
        assert (await client.delete(f"/api/projects/{project_id}")).status_code == 404

        # Cannot attach a workflow to another user's project.
        wf = await client.post(
            "/api/workflows",
            json={"title": "Sneaky chat", "project_id": project_id},
        )
        assert wf.status_code == 404
    finally:
        if previous is not None:
            app.dependency_overrides[get_current_user] = previous
