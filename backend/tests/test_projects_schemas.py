"""Offline unit tests for research project schemas (Phase 2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.schemas.project import ProjectCreate, ProjectUpdate


def test_project_create_defaults_and_validation() -> None:
    proj = ProjectCreate(title="  Solar Microgrid Study  ")
    assert proj.title == "Solar Microgrid Study"
    assert proj.project_type == "research"
    assert proj.stage == "exploring"
    assert proj.citation_style == "apa7"

    with pytest.raises(PydanticValidationError):
        ProjectCreate(title="   ")

    with pytest.raises(PydanticValidationError):
        ProjectCreate(title="Bad type", project_type="invalid")  # type: ignore[arg-type]

    with pytest.raises(PydanticValidationError):
        ProjectCreate(title="Bad stage", stage="unknown")  # type: ignore[arg-type]

    with pytest.raises(PydanticValidationError):
        ProjectCreate(title="Owner smuggle", user_id="123")  # type: ignore[call-arg]


def test_project_update_forbids_unknown_fields() -> None:
    upd = ProjectUpdate(stage="literature", keywords=["solar", "rural"])
    assert upd.stage == "literature"
    assert upd.keywords == ["solar", "rural"]

    with pytest.raises(PydanticValidationError):
        ProjectUpdate(status="archived")  # type: ignore[call-arg]
