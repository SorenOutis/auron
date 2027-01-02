"""Academic library, project sources, literature matrix, and citations service."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, ValidationError
from app.db.models import (
    AcademicWork,
    LibrarySource,
    LiteratureMatrixEntry,
    ProjectSource,
)
from app.schemas.academic import (
    AcademicWorkInput,
    AcademicWorkOut,
    CitationEntryOut,
    LibrarySourceCreate,
    LibrarySourceOut,
    LibrarySourceUpdate,
    MatrixEntryCreate,
    MatrixEntryOut,
    MatrixEntryUpdate,
    ProjectSourceCreate,
    ProjectSourceOut,
)
from app.search.academic import normalize_doi, normalize_title
from app.services.citations import format_apa7
from app.services.projects import get_project


async def upsert_academic_work(session: AsyncSession, payload: AcademicWorkInput) -> AcademicWork:
    doi = normalize_doi(payload.doi)
    norm_title = normalize_title(payload.title)

    existing: AcademicWork | None = None
    if doi:
        existing = (
            await session.execute(select(AcademicWork).where(AcademicWork.normalized_doi == doi))
        ).scalar_one_or_none()
    if existing is None and norm_title:
        stmt = select(AcademicWork).where(AcademicWork.normalized_title == norm_title)
        if payload.publication_year is not None:
            stmt = stmt.where(AcademicWork.publication_year == payload.publication_year)
        existing = (await session.execute(stmt)).scalars().first()

    if existing is not None:
        if not existing.abstract and payload.abstract:
            existing.abstract = payload.abstract
        if not existing.venue and payload.venue:
            existing.venue = payload.venue
        if not existing.authors_json and payload.authors:
            existing.authors_json = payload.authors
        if not existing.is_open_access and payload.is_open_access:
            existing.is_open_access = True
        if not existing.full_text_url and payload.full_text_url:
            existing.full_text_url = payload.full_text_url
        merged_prov = dict(existing.provenance_json or {})
        for k, v in (payload.provenance or {}).items():
            merged_prov.setdefault(k, v)
        existing.provenance_json = merged_prov
        await session.flush()
        return existing

    work = AcademicWork(
        normalized_doi=doi,
        title=payload.title.strip(),
        normalized_title=norm_title or payload.title.strip().lower()[:500],
        authors_json=[a.strip() for a in payload.authors if a.strip()],
        publication_year=payload.publication_year,
        venue=payload.venue.strip() if payload.venue else None,
        abstract=payload.abstract.strip() if payload.abstract else None,
        publisher=payload.publisher.strip() if payload.publisher else None,
        work_type=payload.work_type.strip() if payload.work_type else None,
        is_open_access=payload.is_open_access,
        landing_page_url=payload.landing_page_url.strip() if payload.landing_page_url else None,
        full_text_url=payload.full_text_url.strip() if payload.full_text_url else None,
        provenance_json=dict(payload.provenance or {}),
    )
    session.add(work)
    await session.flush()
    return work


# --- personal library -----------------------------------------------------


def _serialize_library_source(row: LibrarySource, work: AcademicWork) -> LibrarySourceOut:
    return LibrarySourceOut(
        id=row.id,
        work=AcademicWorkOut.from_work(work),
        reading_status=row.reading_status,
        notes=row.notes,
        tags=list(row.tags_json or []),
        saved_at=row.saved_at,
        updated_at=row.updated_at,
    )


async def list_library_sources(
    session: AsyncSession, user_id: uuid.UUID
) -> list[LibrarySourceOut]:
    rows = await session.execute(
        select(LibrarySource, AcademicWork)
        .join(AcademicWork, LibrarySource.work_id == AcademicWork.id)
        .where(LibrarySource.user_id == user_id)
        .order_by(LibrarySource.updated_at.desc())
    )
    return [_serialize_library_source(src, work) for src, work in rows.all()]


async def save_library_source(
    session: AsyncSession, user_id: uuid.UUID, payload: LibrarySourceCreate
) -> LibrarySourceOut:
    work = await upsert_academic_work(session, payload.work)
    existing = (
        await session.execute(
            select(LibrarySource).where(
                LibrarySource.user_id == user_id, LibrarySource.work_id == work.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return _serialize_library_source(existing, work)

    row = LibrarySource(
        user_id=user_id,
        work_id=work.id,
        reading_status=payload.reading_status,
        notes=payload.notes.strip() if payload.notes else None,
        tags_json=[t.strip() for t in payload.tags if t.strip()],
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _serialize_library_source(row, work)


async def update_library_source(
    session: AsyncSession,
    user_id: uuid.UUID,
    source_id: uuid.UUID,
    payload: LibrarySourceUpdate,
) -> LibrarySourceOut:
    row = await session.get(LibrarySource, source_id)
    if row is None or row.user_id != user_id:
        raise NotFoundError("Library source not found")
    data = payload.model_dump(exclude_unset=True)
    if "reading_status" in data and data["reading_status"] is not None:
        row.reading_status = data["reading_status"]
    if "notes" in data:
        row.notes = data["notes"].strip() if data["notes"] else None
    if "tags" in data and data["tags"] is not None:
        row.tags_json = [t.strip() for t in data["tags"] if t.strip()]
    await session.commit()
    await session.refresh(row)
    work = await session.get(AcademicWork, row.work_id)
    assert work is not None
    return _serialize_library_source(row, work)


async def delete_library_source(
    session: AsyncSession, user_id: uuid.UUID, source_id: uuid.UUID
) -> None:
    row = await session.get(LibrarySource, source_id)
    if row is None or row.user_id != user_id:
        raise NotFoundError("Library source not found")
    await session.delete(row)
    await session.commit()


# --- project sources ------------------------------------------------------


async def list_project_sources(
    session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID
) -> list[ProjectSourceOut]:
    await get_project(session, user_id, project_id)
    rows = await session.execute(
        select(ProjectSource, AcademicWork)
        .join(AcademicWork, ProjectSource.work_id == AcademicWork.id)
        .where(ProjectSource.project_id == project_id)
        .order_by(ProjectSource.saved_at.desc())
    )
    return [
        ProjectSourceOut(
            id=ps.id,
            project_id=ps.project_id,
            work=AcademicWorkOut.from_work(work),
            saved_at=ps.saved_at,
        )
        for ps, work in rows.all()
    ]


async def add_project_source(
    session: AsyncSession,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectSourceCreate,
) -> ProjectSourceOut:
    await get_project(session, user_id, project_id)
    if payload.work_id is not None:
        work = await session.get(AcademicWork, payload.work_id)
        if work is None:
            raise NotFoundError("Academic work not found")
    elif payload.work is not None:
        work = await upsert_academic_work(session, payload.work)
    else:
        raise ValidationError("Provide either work_id or work metadata.")

    existing = (
        await session.execute(
            select(ProjectSource).where(
                ProjectSource.project_id == project_id, ProjectSource.work_id == work.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return ProjectSourceOut(
            id=existing.id,
            project_id=existing.project_id,
            work=AcademicWorkOut.from_work(work),
            saved_at=existing.saved_at,
        )

    ps = ProjectSource(project_id=project_id, work_id=work.id, added_by_user_id=user_id)
    session.add(ps)
    await session.commit()
    await session.refresh(ps)
    return ProjectSourceOut(
        id=ps.id,
        project_id=ps.project_id,
        work=AcademicWorkOut.from_work(work),
        saved_at=ps.saved_at,
    )


async def remove_project_source(
    session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID, source_id: uuid.UUID
) -> None:
    await get_project(session, user_id, project_id)
    row = await session.get(ProjectSource, source_id)
    if row is None or row.project_id != project_id:
        raise NotFoundError("Project source not found")
    await session.delete(row)
    await session.commit()


# --- literature matrix ----------------------------------------------------


def _serialize_matrix_entry(entry: LiteratureMatrixEntry, work: AcademicWork) -> MatrixEntryOut:
    return MatrixEntryOut(
        id=entry.id,
        project_id=entry.project_id,
        work=AcademicWorkOut.from_work(work),
        theme=entry.theme,
        design=entry.design,
        sample=entry.sample,
        variables=entry.variables,
        method=entry.method,
        findings=entry.findings,
        limitations=entry.limitations,
        relevance=entry.relevance,
        evidence_excerpt=entry.evidence_excerpt,
        updated_at=entry.updated_at,
    )


async def list_matrix_entries(
    session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID
) -> list[MatrixEntryOut]:
    await get_project(session, user_id, project_id)
    rows = await session.execute(
        select(LiteratureMatrixEntry, AcademicWork)
        .join(AcademicWork, LiteratureMatrixEntry.work_id == AcademicWork.id)
        .where(
            LiteratureMatrixEntry.project_id == project_id,
            LiteratureMatrixEntry.user_id == user_id,
        )
        .order_by(LiteratureMatrixEntry.updated_at.desc())
    )
    return [_serialize_matrix_entry(entry, work) for entry, work in rows.all()]


async def upsert_matrix_entry(
    session: AsyncSession,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: MatrixEntryCreate,
) -> MatrixEntryOut:
    await get_project(session, user_id, project_id)
    work = await session.get(AcademicWork, payload.work_id)
    if work is None:
        raise NotFoundError("Academic work not found")

    existing = (
        await session.execute(
            select(LiteratureMatrixEntry).where(
                LiteratureMatrixEntry.project_id == project_id,
                LiteratureMatrixEntry.work_id == work.id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = LiteratureMatrixEntry(project_id=project_id, work_id=work.id, user_id=user_id)
        session.add(existing)

    for field in (
        "theme",
        "design",
        "sample",
        "variables",
        "method",
        "findings",
        "limitations",
        "relevance",
        "evidence_excerpt",
    ):
        val = getattr(payload, field)
        setattr(existing, field, val.strip() if isinstance(val, str) and val.strip() else None)

    await session.commit()
    await session.refresh(existing)
    return _serialize_matrix_entry(existing, work)


async def update_matrix_entry(
    session: AsyncSession,
    user_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: MatrixEntryUpdate,
) -> MatrixEntryOut:
    entry = await session.get(LiteratureMatrixEntry, entry_id)
    if entry is None or entry.user_id != user_id:
        raise NotFoundError("Literature matrix entry not found")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(entry, field, val.strip() if isinstance(val, str) and val.strip() else None)
    await session.commit()
    await session.refresh(entry)
    work = await session.get(AcademicWork, entry.work_id)
    assert work is not None
    return _serialize_matrix_entry(entry, work)


async def delete_matrix_entry(
    session: AsyncSession, user_id: uuid.UUID, entry_id: uuid.UUID
) -> None:
    entry = await session.get(LiteratureMatrixEntry, entry_id)
    if entry is None or entry.user_id != user_id:
        raise NotFoundError("Literature matrix entry not found")
    await session.delete(entry)
    await session.commit()


# --- APA 7 citations ------------------------------------------------------


async def list_project_citations(
    session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID
) -> list[CitationEntryOut]:
    await get_project(session, user_id, project_id)
    rows = await session.execute(
        select(AcademicWork)
        .join(ProjectSource, ProjectSource.work_id == AcademicWork.id)
        .where(ProjectSource.project_id == project_id)
        .order_by(AcademicWork.title.asc())
    )
    items: list[CitationEntryOut] = []
    for work in rows.scalars().all():
        apa7, warnings = format_apa7(work)
        items.append(
            CitationEntryOut(work_id=work.id, title=work.title, apa7=apa7, warnings=warnings)
        )
    return items
