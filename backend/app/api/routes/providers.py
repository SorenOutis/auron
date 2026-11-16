"""Provider configuration routes (plan 9.5, 11)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.core.errors import AuronError, ErrorCode
from app.core.ratelimit import SlidingWindowLimiter
from app.db.models import User
from app.providers.base import ErrorClass, ProviderError
from app.schemas.provider import (
    ProviderConfigCreate,
    ProviderConfigOut,
    ProviderConfigUpdate,
    ProviderTestResult,
)
from app.services import providers as service

router = APIRouter(prefix="/api/providers", tags=["providers"])

# Plan 11: provider tests reach the network, so they are rate limited per user.
# In-memory and per-process; documented in core/ratelimit.py.
test_limiter = SlidingWindowLimiter(limit=10, window_s=60.0)


def _limit_provider_tests(user: User) -> None:
    test_limiter.check(str(user.id))


@router.get("", response_model=list[ProviderConfigOut])
async def list_providers(
    user: CurrentUser, session: DbSession, settings: AppSettings
) -> list[ProviderConfigOut]:
    configs = await service.list_providers(session, user.id)
    return [service.serialize_provider(config, settings) for config in configs]


@router.post("", response_model=ProviderConfigOut, status_code=status.HTTP_201_CREATED)
async def create_provider(
    payload: ProviderConfigCreate, user: CurrentUser, session: DbSession, settings: AppSettings
) -> ProviderConfigOut:
    config = await service.create_provider(session, user.id, payload, settings)
    return service.serialize_provider(config, settings)


@router.get("/{provider_id}", response_model=ProviderConfigOut)
async def get_provider(
    provider_id: uuid.UUID, user: CurrentUser, session: DbSession, settings: AppSettings
) -> ProviderConfigOut:
    config = await service.get_provider(session, user.id, provider_id)
    return service.serialize_provider(config, settings)


@router.patch("/{provider_id}", response_model=ProviderConfigOut)
async def update_provider(
    provider_id: uuid.UUID,
    payload: ProviderConfigUpdate,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> ProviderConfigOut:
    config = await service.get_provider(session, user.id, provider_id)
    updated = await service.update_provider(session, config, payload, settings)
    return service.serialize_provider(updated, settings)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(
    provider_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> Response:
    config = await service.get_provider(session, user.id, provider_id)
    await service.delete_provider(session, config)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{provider_id}/test", response_model=ProviderTestResult)
async def test_provider(
    provider_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    settings: AppSettings,
) -> ProviderTestResult:
    """Connection test plus structured-output probe; the verdict is persisted."""
    _limit_provider_tests(user)
    config = await service.get_provider(session, user.id, provider_id)

    result = await service.run_connection_test(config, settings)
    service.record_test_result(config, result, datetime.now(UTC))
    await session.commit()

    return result


@router.get("/{provider_id}/models", response_model=list[str])
async def list_models(
    provider_id: uuid.UUID, user: CurrentUser, session: DbSession, settings: AppSettings
) -> list[str]:
    config = await service.get_provider(session, user.id, provider_id)
    provider = service.build_provider(config, settings)
    try:
        return await provider.list_models()
    except ProviderError as exc:
        raise AuronError(
            ErrorCode.PROVIDER_CONNECTION
            if exc.error_class is ErrorClass.CONNECTION
            else ErrorCode.PROVIDER_INVALID_CONFIG,
            str(exc),
            status_code=502,
            details={"provider_error_class": exc.error_class.value},
        ) from exc
    finally:
        closer = getattr(provider, "aclose", None)
        if closer is not None:
            await closer()
