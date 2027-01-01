"""Built-in SKILL.md loader and custom skill CRUD service."""

from __future__ import annotations

import uuid
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuronError, ErrorCode, NotFoundError
from app.db.models.skill import Skill
from app.schemas.skill import SkillCreate, SkillMode, SkillOut, SkillUpdate

_BUILTIN_DIR = Path(__file__).resolve().parent.parent / "skills"
_VALID_MODES = frozenset({"auto", "chat", "research", "deep"})


def _parse_skill_md(raw: str) -> tuple[dict[str, str], str]:
    text = raw.replace("\r\n", "\n").strip()
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip()
    body = text[end + 5 :].strip()
    return meta, body


@lru_cache(maxsize=1)
def load_builtin_skills() -> list[SkillOut]:
    """Load version-controlled SKILL.md playbooks shipped with Auron."""
    if not _BUILTIN_DIR.is_dir():
        return []
    skills: list[SkillOut] = []
    for skill_file in sorted(_BUILTIN_DIR.glob("*/SKILL.md")):
        meta, body = _parse_skill_md(skill_file.read_text(encoding="utf-8"))
        slug = meta.get("slug") or skill_file.parent.name
        mode_raw = meta.get("default_mode", "auto")
        default_mode: SkillMode = mode_raw if mode_raw in _VALID_MODES else "auto"  # type: ignore[assignment]
        if not body:
            continue
        skills.append(
            SkillOut(
                id=None,
                slug=slug,
                name=meta.get("name") or slug.replace("-", " ").title(),
                description=meta.get("description") or f"Built-in {slug} skill.",
                default_mode=default_mode,
                instructions=body,
                is_enabled=True,
                is_builtin=True,
            )
        )
    return skills


async def list_skills(session: AsyncSession, user_id: uuid.UUID) -> list[SkillOut]:
    custom_rows = list(
        (
            await session.execute(
                select(Skill).where(Skill.user_id == user_id).order_by(Skill.name.asc())
            )
        )
        .scalars()
        .all()
    )
    custom = [
        SkillOut.model_validate(row).model_copy(update={"is_builtin": False})
        for row in custom_rows
    ]
    custom_slugs = {item.slug for item in custom}
    builtins = [item for item in load_builtin_skills() if item.slug not in custom_slugs]
    return [*builtins, *custom]


async def create_skill(
    session: AsyncSession, user_id: uuid.UUID, payload: SkillCreate
) -> SkillOut:
    skill = Skill(
        user_id=user_id,
        slug=payload.slug,
        name=payload.name,
        description=payload.description,
        default_mode=payload.default_mode,
        instructions=payload.instructions,
        is_enabled=payload.is_enabled,
    )
    session.add(skill)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AuronError(
            ErrorCode.CONFLICT,
            f"A skill with slug '{payload.slug}' already exists.",
            status_code=409,
        ) from None
    await session.refresh(skill)
    return SkillOut.model_validate(skill).model_copy(update={"is_builtin": False})


async def update_skill(
    session: AsyncSession, user_id: uuid.UUID, skill_id: uuid.UUID, payload: SkillUpdate
) -> SkillOut:
    skill = await session.get(Skill, skill_id)
    if skill is None or skill.user_id != user_id:
        raise NotFoundError("Skill not found")
    for field in ("name", "description", "default_mode", "instructions", "is_enabled"):
        value = getattr(payload, field)
        if value is not None:
            setattr(skill, field, value)
    await session.commit()
    await session.refresh(skill)
    return SkillOut.model_validate(skill).model_copy(update={"is_builtin": False})


async def delete_skill(
    session: AsyncSession, user_id: uuid.UUID, skill_id: uuid.UUID
) -> None:
    skill = await session.get(Skill, skill_id)
    if skill is None or skill.user_id != user_id:
        raise NotFoundError("Skill not found")
    await session.delete(skill)
    await session.commit()


async def resolve_skill(
    session: AsyncSession, user_id: uuid.UUID, slug: str | None
) -> SkillOut | None:
    """Resolve an enabled skill by slug (custom overrides built-in)."""
    if not slug:
        return None
    cleaned = slug.strip().lower()
    if not cleaned:
        return None
    custom = await session.scalar(
        select(Skill).where(Skill.user_id == user_id, Skill.slug == cleaned)
    )
    if custom is not None:
        if not custom.is_enabled:
            return None
        return SkillOut.model_validate(custom).model_copy(update={"is_builtin": False})
    for builtin in load_builtin_skills():
        if builtin.slug == cleaned:
            return builtin
    return None
