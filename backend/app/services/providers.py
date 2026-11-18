"""Provider configuration service (plan 6, 9.5, 10).

Ownership is enforced here rather than in the routes: every lookup takes a `user_id`
and raises `NotFoundError` (not `ForbiddenError`) when the row belongs to someone else,
so the API cannot be used to enumerate other people's provider ids.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import SecretDecryptionError, decrypt_secret, encrypt_secret
from app.core.errors import NotFoundError
from app.core.redaction import mask_secret
from app.core.settings import Settings
from app.db.models import ProviderConfig
from app.providers.base import (
    ModelProvider,
    ProviderCapabilities,
    ProviderError,
    verify_structured_output,
)
from app.providers.ollama import OllamaProvider
from app.providers.openai_compat import OpenAICompatibleProvider
from app.schemas.provider import (
    ProviderCapabilitiesOut,
    ProviderConfigCreate,
    ProviderConfigOut,
    ProviderConfigUpdate,
    ProviderTestResult,
)

FALLBACK_INELIGIBLE_UNTESTED = "not tested yet"
FALLBACK_INELIGIBLE_NO_STRUCTURED_OUTPUT = (
    "this model did not produce valid JSON for a schema during its connection test, "
    "so falling back to it could corrupt a run"
)


# --- lookups --------------------------------------------------------------


async def list_providers(session: AsyncSession, user_id: uuid.UUID) -> list[ProviderConfig]:
    result = await session.execute(
        select(ProviderConfig)
        .where(ProviderConfig.user_id == user_id)
        .order_by(ProviderConfig.is_default.desc(), ProviderConfig.created_at)
    )
    return list(result.scalars().all())


async def get_provider(
    session: AsyncSession, user_id: uuid.UUID, provider_id: uuid.UUID
) -> ProviderConfig:
    config = await session.get(ProviderConfig, provider_id)
    if config is None or config.user_id != user_id:
        raise NotFoundError("Provider configuration not found")
    return config


# --- writes ---------------------------------------------------------------


async def _clear_other_defaults(
    session: AsyncSession, user_id: uuid.UUID, keep_id: uuid.UUID | None = None
) -> None:
    """`uq_provider_configs_default_per_user` allows one default per user.

    Clearing must happen in the same transaction as the promotion, or the unique index
    rejects the write.
    """
    result = await session.execute(
        select(ProviderConfig).where(
            ProviderConfig.user_id == user_id, ProviderConfig.is_default.is_(True)
        )
    )
    for other in result.scalars().all():
        if keep_id is None or other.id != keep_id:
            other.is_default = False


async def create_provider(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: ProviderConfigCreate,
    settings: Settings,
) -> ProviderConfig:
    if payload.is_default:
        await _clear_other_defaults(session, user_id)

    config = ProviderConfig(
        user_id=user_id,
        provider_type=payload.provider_type,
        display_name=payload.display_name,
        base_url=payload.base_url,
        model_name=payload.model_name,
        encrypted_api_key=_encrypt(payload, settings),
        configuration_json=payload.configuration(),
        is_enabled=payload.is_enabled,
        is_default=payload.is_default,
    )
    session.add(config)
    await session.commit()
    await session.refresh(config)
    return config


async def update_provider(
    session: AsyncSession,
    config: ProviderConfig,
    payload: ProviderConfigUpdate,
    settings: Settings,
) -> ProviderConfig:
    if payload.display_name is not None:
        config.display_name = payload.display_name
    if payload.base_url is not None:
        config.base_url = payload.base_url
    if payload.model_name is not None:
        config.model_name = payload.model_name
    if payload.is_enabled is not None:
        config.is_enabled = payload.is_enabled

    if payload.is_default is not None:
        if payload.is_default:
            await _clear_other_defaults(session, config.user_id, keep_id=config.id)
        config.is_default = payload.is_default

    configuration = dict(config.configuration_json or {})
    for key in ("temperature", "timeout_s", "max_retries"):
        value = getattr(payload, key)
        if value is not None:
            configuration[key] = value
    config.configuration_json = configuration

    if payload.clear_api_key:
        config.encrypted_api_key = None
    elif payload.api_key is not None:
        secret = payload.api_key.get_secret_value().strip()
        config.encrypted_api_key = encrypt_secret(secret, settings) if secret else None

    # Any edit invalidates the previous capability verdict: the model or endpoint may
    # have changed, and a stale "structured output works" would be a lie.
    config.last_test_at = None
    config.last_test_ok = None
    config.last_test_error = None
    config.last_test_capabilities_json = None

    await session.commit()
    await session.refresh(config)
    return config


async def delete_provider(session: AsyncSession, config: ProviderConfig) -> None:
    await session.delete(config)
    await session.commit()


# --- provider construction ------------------------------------------------


def _encrypt(payload: ProviderConfigCreate, settings: Settings) -> str | None:
    if payload.api_key is None:
        return None
    secret = payload.api_key.get_secret_value().strip()
    return encrypt_secret(secret, settings) if secret else None


def build_provider(config: ProviderConfig, settings: Settings) -> ModelProvider:
    """Construct a provider from a stored configuration, decrypting the key at the edge.

    This is the only place a plaintext credential exists in memory, and it is scoped to
    the lifetime of one request.
    """
    configuration: dict[str, Any] = config.configuration_json or {}
    default_timeout = 120.0 if config.provider_type == "ollama" else 60.0
    timeout_s = float(configuration.get("timeout_s") or default_timeout)

    if config.provider_type == "ollama":
        return OllamaProvider(
            config_id=config.id,
            model_name=config.model_name,
            host=config.base_url,
            default_timeout_s=timeout_s,
        )

    api_key = decrypt_secret(config.encrypted_api_key, settings)
    provider = OpenAICompatibleProvider(
        config_id=config.id,
        base_url=config.base_url,
        model_name=config.model_name,
        api_key=api_key,
        default_timeout_s=timeout_s,
    )
    return provider


async def run_connection_test(config: ProviderConfig, settings: Settings) -> ProviderTestResult:
    """Health check plus the structured-output probe (plan 6.3 / 9.5)."""
    provider = build_provider(config, settings)

    health = await provider.health()
    models: list[str] = []
    model_listing_ok = False
    try:
        models = await provider.list_models()
        model_listing_ok = True
    except ProviderError:
        models = []

    try:
        probe = await verify_structured_output(provider)
    finally:
        closer = getattr(provider, "aclose", None)
        if closer is not None:
            await closer()

    structured_ok = probe.verified
    reported = provider.capabilities()
    capabilities = ProviderCapabilities(
        structured_output=structured_ok,
        streaming=reported.streaming,
        usage_reporting=reported.usage_reporting,
        model_listing=model_listing_ok,
    )

    ok = health.ok and structured_ok
    eligible, reason = eligibility(capabilities)

    if not health.ok:
        message = health.message
    elif not structured_ok:
        message = (
            f"Connected, but the model did not return valid JSON for a schema: "
            f"{probe.reason or 'reason unknown'}. "
            "It cannot serve as a fallback; consider a larger instruct model."
        )
    else:
        message = health.message

    return ProviderTestResult(
        ok=ok,
        message=message,
        latency_ms=health.latency_ms,
        capabilities=ProviderCapabilitiesOut(**capabilities.model_dump()),
        structured_output_verified=structured_ok,
        fallback_eligible=eligible,
        fallback_ineligible_reason=reason,
        model_listing_ok=model_listing_ok,
        models=models,
    )


def eligibility(capabilities: ProviderCapabilities) -> tuple[bool, str | None]:
    if capabilities.structured_output:
        return True, None
    return False, FALLBACK_INELIGIBLE_NO_STRUCTURED_OUTPUT


def record_test_result(config: ProviderConfig, result: ProviderTestResult, tested_at) -> None:
    config.last_test_at = tested_at
    config.last_test_ok = result.ok
    config.last_test_error = None if result.ok else result.message
    config.last_test_capabilities_json = (
        result.capabilities.model_dump() if result.capabilities is not None else None
    )


# --- serialisation --------------------------------------------------------


def _masked_key(config: ProviderConfig, settings: Settings) -> str | None:
    if not config.encrypted_api_key:
        return None
    try:
        return mask_secret(decrypt_secret(config.encrypted_api_key, settings))
    except SecretDecryptionError:
        # Never raise on read: a rotated AURON_SECRET_KEY should surface as "re-enter
        # this key", not as a 500 that makes the settings page unusable.
        return "***"


def _stored_eligibility(config: ProviderConfig) -> tuple[bool, str | None]:
    capabilities = config.last_test_capabilities_json
    if capabilities is None:
        return False, FALLBACK_INELIGIBLE_UNTESTED
    if capabilities.get("structured_output") is True:
        return True, None
    return False, FALLBACK_INELIGIBLE_NO_STRUCTURED_OUTPUT


def serialize_provider(config: ProviderConfig, settings: Settings) -> ProviderConfigOut:
    eligible, reason = _stored_eligibility(config)
    capabilities = (
        ProviderCapabilitiesOut(**config.last_test_capabilities_json)
        if config.last_test_capabilities_json
        else None
    )
    return ProviderConfigOut(
        id=config.id,
        provider_type=config.provider_type,  # type: ignore[arg-type]
        display_name=config.display_name,
        base_url=config.base_url,
        model_name=config.model_name,
        api_key_masked=_masked_key(config, settings),
        configuration_json=config.configuration_json or {},
        is_enabled=config.is_enabled,
        is_default=config.is_default,
        last_test_at=config.last_test_at,
        last_test_ok=config.last_test_ok,
        last_test_error=config.last_test_error,
        last_test_capabilities=capabilities,
        fallback_eligible=eligible,
        fallback_ineligible_reason=reason,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )
