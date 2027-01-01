"""Research document, upload, chunk search, and version history routes (Phases 5-6)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.schemas.documents import (
    DocumentChunkMatchOut,
    DocumentCreate,
    DocumentDetailOut,
    DocumentOut,
    DocumentUploadRequest,
    DocumentVersionCreate,
    DocumentVersionOut,
)
from app.services import documents as service

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
async def list_project_documents(
    project_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[DocumentOut]:
    rows = await service.list_project_documents(session, user.id, project_id)
    return [DocumentOut.model_validate(row) for row in rows]


@router.post(
    "/projects/{project_id}/documents",
    response_model=DocumentDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_manuscript(
    project_id: uuid.UUID,
    payload: DocumentCreate,
    user: CurrentUser,
    session: DbSession,
) -> DocumentDetailOut:
    doc = await service.create_manuscript(session, user.id, project_id, payload)
    return DocumentDetailOut.model_validate(doc)


@router.post(
    "/projects/{project_id}/documents/upload",
    response_model=DocumentDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    project_id: uuid.UUID,
    payload: DocumentUploadRequest,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> DocumentDetailOut:
    doc = await service.upload_document(session, user.id, project_id, payload, settings)
    return DocumentDetailOut.model_validate(doc)


@router.get(
    "/projects/{project_id}/documents/search",
    response_model=list[DocumentChunkMatchOut],
)
async def search_project_documents(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    q: Annotated[str, Query(min_length=2, max_length=300)],
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> list[DocumentChunkMatchOut]:
    return await service.search_project_chunks(session, user.id, project_id, q, limit=limit)


@router.get("/documents/{document_id}", response_model=DocumentDetailOut)
async def get_document(
    document_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> DocumentDetailOut:
    doc = await service.get_document(session, user.id, document_id)
    return DocumentDetailOut.model_validate(doc)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> Response:
    await service.delete_document(session, user.id, document_id, settings)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/documents/{document_id}/versions", response_model=list[DocumentVersionOut])
async def list_versions(
    document_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[DocumentVersionOut]:
    rows = await service.list_versions(session, user.id, document_id)
    return [DocumentVersionOut.model_validate(row) for row in rows]


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentVersionOut,
    status_code=status.HTTP_201_CREATED,
)
async def save_version(
    document_id: uuid.UUID,
    payload: DocumentVersionCreate,
    user: CurrentUser,
    session: DbSession,
) -> DocumentVersionOut:
    version = await service.save_version(session, user.id, document_id, payload)
    return DocumentVersionOut.model_validate(version)


@router.post(
    "/documents/{document_id}/restore/{version_id}",
    response_model=DocumentVersionOut,
)
async def restore_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> DocumentVersionOut:
    version = await service.restore_version(session, user.id, document_id, version_id)
    return DocumentVersionOut.model_validate(version)
