"""Unit tests for built-in SKILL.md loader, skill schemas, and smart sidebar titles."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.skill import SkillCreate
from app.services.skills import load_builtin_skills
from app.services.titles import is_placeholder_title, smart_title


def test_builtin_skills_load_cleanly():
    skills = load_builtin_skills()
    slugs = {skill.slug for skill in skills}
    assert {
        "executive-briefing",
        "tech-comparison",
        "claim-verification",
        "code-architect",
        "prd-writer",
    }.issubset(slugs)
    for skill in skills:
        assert skill.is_builtin is True
        assert skill.is_enabled is True
        assert len(skill.instructions) >= 20


def test_skill_create_validates_slug():
    valid = SkillCreate(
        slug="release-notes",
        name="Release Notes",
        description="Summarize changes cleanly.",
        default_mode="chat",
        instructions="Group changes by Highlights and Breaking Changes.",
    )
    assert valid.slug == "release-notes"

    with pytest.raises(ValidationError):
        SkillCreate(
            slug="Invalid Slug!",
            name="Bad",
            description="Bad slug test.",
            default_mode="chat",
            instructions="Some valid instructions text.",
        )


def test_placeholder_titles_and_smart_title():
    assert is_placeholder_title("hello") is True
    assert is_placeholder_title("Hi!") is True
    assert is_placeholder_title("thanks") is True
    assert is_placeholder_title("New chat") is True
    assert is_placeholder_title("Compare Postgres and SQLite") is False

    assert smart_title("hello") == "Quick Greeting"
    assert (
        smart_title("Can you please compare postgres and sqlite for a saas cli?")
        == "Compare postgres and sqlite for a SaaS CLI"
    )
    assert smart_title("/briefing summarize the api design").startswith("Summarize")
    assert "API" in smart_title("/briefing summarize the api design")
    long_title = smart_title("a " * 60, max_len=30)
    assert len(long_title) <= 31 and long_title.endswith("…")
