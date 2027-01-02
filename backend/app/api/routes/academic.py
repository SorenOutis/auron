"""Academic discovery, library, literature matrix, and APA 7 citation routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.core.errors import NotFoundError, ValidationError
from app.schemas.academic import (
    AcademicSearchResponse,
    AcademicWorkCandidateOut,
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
from app.search.academic import CrossrefConnector, normalize_doi, search_academic_works
from app.services import academic as service

router = APIRouter(prefix="/api", tags=["academic"])


@router.get("/academic/search", response_model=AcademicSearchResponse)
async def academic_search(
    _: CurrentUser,
    q: Annotated[str, Query(min_length=2, max_length=300)],
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
    year_from: Annotated[int | None, Query(ge=1000, le=2100)] = None,
    year_to: Annotated[int | None, Query(ge=1000, le=2100)] = None,
    open_access_only: Annotated[bool, Query()] = False,
) -> AcademicSearchResponse:
    items, providers_used, warnings = await search_academic_works(
        q.strip(),
        limit=limit,
        year_from=year_from,
        year_to=year_to,
        open_access_only=open_access_only,
    )
    return AcademicSearchResponse(
        query=q.strip(),
        items=[
            AcademicWorkCandidateOut(
                title=item.title,
                authors=item.authors,
                publication_year=item.publication_year,
                venue=item.venue,
                doi=item.doi,
                abstract=item.abstract,
                publisher=item.publisher,
                work_type=item.work_type,
                is_open_access=item.is_open_access,
                landing_page_url=item.landing_page_url,
                full_text_url=item.full_text_url,
                provenance=item.provenance,
                access_label=item.access_label,
            )
            for item in items
        ],
        providers_used=providers_used,
        warnings=warnings,
    )


@router.get("/academic/works/resolve-doi", response_model=AcademicWorkCandidateOut)
async def resolve_doi(
    _: CurrentUser,
    doi: Annotated[str, Query(min_length=3, max_length=300)],
) -> AcademicWorkCandidateOut:
    normalized = normalize_doi(doi)
    if not normalized:
        raise ValidationError("DOI is malformed.")
    connector = CrossrefConnector()
    item = await connector.resolve_doi(normalized)
    if item is None:
        raise NotFoundError("DOI could not be resolved via Crossref.")
    return AcademicWorkCandidateOut(
        title=item.title,
        authors=item.authors,
        publication_year=item.publication_year,
        venue=item.venue,
        doi=item.doi,
        abstract=item.abstract,
        publisher=item.publisher,
        work_type=item.work_type,
        is_open_access=item.is_open_access,
        landing_page_url=item.landing_page_url,
        full_text_url=item.full_text_url,
        provenance=item.provenance,
        access_label=item.access_label,
    )


@router.get("/library/sources", response_model=list[LibrarySourceOut])
async def list_library_sources(user: CurrentUser, session: DbSession) -> list[LibrarySourceOut]:
    return await service.list_library_sources(session, user.id)


@router.post(
    "/library/sources",
    response_model=LibrarySourceOut,
    status_code=status.HTTP_201_CREATED,
)
async def save_library_source(
    payload: LibrarySourceCreate, user: CurrentUser, session: DbSession
) -> LibrarySourceOut:
    return await service.save_library_source(session, user.id, payload)


@router.patch("/library/sources/{source_id}", response_model=LibrarySourceOut)
async def update_library_source(
    source_id: uuid.UUID,
    payload: LibrarySourceUpdate,
    user: CurrentUser,
    session: DbSession,
) -> LibrarySourceOut:
    return await service.update_library_source(session, user.id, source_id, payload)


@router.delete("/library/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_library_source(
    source_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> Response:
    await service.delete_library_source(session, user.id, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/sources", response_model=list[ProjectSourceOut])
async def list_project_sources(
    project_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[ProjectSourceOut]:
    return await service.list_project_sources(session, user.id, project_id)


@router.post(
    "/projects/{project_id}/sources",
    response_model=ProjectSourceOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_project_source(
    project_id: uuid.UUID,
    payload: ProjectSourceCreate,
    user: CurrentUser,
    session: DbSession,
) -> ProjectSourceOut:
    return await service.add_project_source(session, user.id, project_id, payload)


@router.delete(
    "/projects/{project_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_project_source(
    project_id: uuid.UUID,
    source_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> Response:
    await service.remove_project_source(session, user.id, project_id, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/literature-matrix", response_model=list[MatrixEntryOut])
async def list_matrix_entries(
    project_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[MatrixEntryOut]:
    return await service.list_matrix_entries(session, user.id, project_id)


@router.post(
    "/projects/{project_id}/literature-matrix",
    response_model=MatrixEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def upsert_matrix_entry(
    project_id: uuid.UUID,
    payload: MatrixEntryCreate,
    user: CurrentUser,
    session: DbSession,
) -> MatrixEntryOut:
    return await service.upsert_matrix_entry(session, user.id, project_id, payload)


@router.patch("/literature-matrix/{entry_id}", response_model=MatrixEntryOut)
async def update_matrix_entry(
    entry_id: uuid.UUID,
    payload: MatrixEntryUpdate,
    user: CurrentUser,
    session: DbSession,
) -> MatrixEntryOut:
    return await service.update_matrix_entry(session, user.id, entry_id, payload)


@router.delete("/literature-matrix/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_matrix_entry(
    entry_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> Response:
    await service.delete_matrix_entry(session, user.id, entry_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/citations", response_model=list[CitationEntryOut])
async def list_project_citations(
    project_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[CitationEntryOut]:
    return await service.list_project_citations(session, user.id, project_id)
