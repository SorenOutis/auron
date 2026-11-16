"""Provider settings API against a live PostgreSQL (plan 9.5, 11, 14.3).

Mutations run inside a rolled-back transaction, so these tests are safe to run against
a developer's database.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from app.core.crypto import decrypt_secret
from app.core.settings import Settings
from app.db.models import ProviderConfig, User
from app.providers.base import ErrorClass, ProviderError
from app.providers.fake import FakeProvider
from app.schemas.provider import ProviderConfigCreate
from app.services import providers as service

pytestmark = pytest.mark.integration

OPENAI_PAYLOAD = {
    "provider_type": "openai",
    "display_name": "Primary API",
    "base_url": "https://api.example.com/v1",
    "model_name": "gpt-test",
    "api_key": "sk-placeholder-not-a-real-key-4f2a",
}


def ollama_payload(**overrides) -> dict:
    payload = {
        "provider_type": "ollama",
        "display_name": "Local Ollama",
        "base_url": "http://localhost:11434",
        "model_name": "qwen2.5:7b",
    }
    payload.update(overrides)
    return payload


async def test_create_returns_masked_key_and_stores_ciphertext(
    client: AsyncClient, db_session, settings_obj: Settings
):
    response = await client.post("/api/providers", json=OPENAI_PAYLOAD)

    assert response.status_code == 201
    body = response.json()
    assert body["api_key_masked"] == "***...4f2a"
    assert "sk-placeholder" not in response.text
    assert body["provider_type"] == "openai"
    assert body["fallback_eligible"] is False
    assert body["fallback_ineligible_reason"] == "not tested yet"

    stored = await db_session.get(ProviderConfig, uuid.UUID(body["id"]))
    assert stored is not None
    assert stored.encrypted_api_key is not None
    assert "sk-placeholder" not in stored.encrypted_api_key
    assert decrypt_secret(stored.encrypted_api_key, settings_obj) == OPENAI_PAYLOAD["api_key"]


async def test_create_openai_without_key_is_rejected(client: AsyncClient):
    payload = {k: v for k, v in OPENAI_PAYLOAD.items() if k != "api_key"}

    response = await client.post("/api/providers", json=payload)

    assert response.status_code == 422
    assert response.json()["error_code"] == "validation_error"


async def test_create_rejects_a_base_url_without_scheme(client: AsyncClient):
    response = await client.post(
        "/api/providers", json={**OPENAI_PAYLOAD, "base_url": "api.example.com/v1"}
    )

    assert response.status_code == 422


async def test_ollama_needs_no_api_key(client: AsyncClient):
    response = await client.post("/api/providers", json=ollama_payload())

    assert response.status_code == 201
    assert response.json()["api_key_masked"] is None


async def test_list_returns_only_the_callers_providers(
    client: AsyncClient, db_session, user: User, other_user: User, settings_obj: Settings
):
    await client.post("/api/providers", json=ollama_payload(display_name="Mine"))
    await service.create_provider(
        db_session,
        other_user.id,
        ProviderConfigCreate(**ollama_payload(display_name="Theirs")),
        settings_obj,
    )

    response = await client.get("/api/providers")

    assert response.status_code == 200
    names = [item["display_name"] for item in response.json()]
    assert names == ["Mine"]


async def test_another_users_provider_is_invisible(
    client: AsyncClient, db_session, other_user: User, settings_obj: Settings
):
    foreign = await service.create_provider(
        db_session,
        other_user.id,
        ProviderConfigCreate(**ollama_payload()),
        settings_obj,
    )

    response = await client.get(f"/api/providers/{foreign.id}")

    # 404 rather than 403: the API must not confirm that an id exists.
    assert response.status_code == 404
    assert response.json()["error_code"] == "not_found"


async def test_patch_updates_fields_and_keeps_the_key(client: AsyncClient):
    created = await client.post("/api/providers", json=OPENAI_PAYLOAD)
    provider_id = created.json()["id"]

    response = await client.patch(
        f"/api/providers/{provider_id}",
        json={"display_name": "Renamed", "temperature": 0.5, "max_retries": 3},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["display_name"] == "Renamed"
    assert body["api_key_masked"] == "***...4f2a"
    assert body["configuration_json"]["temperature"] == 0.5
    assert body["configuration_json"]["max_retries"] == 3


async def test_patch_can_clear_the_key(client: AsyncClient):
    created = await client.post("/api/providers", json=OPENAI_PAYLOAD)

    response = await client.patch(
        f"/api/providers/{created.json()['id']}", json={"clear_api_key": True}
    )

    assert response.status_code == 200
    assert response.json()["api_key_masked"] is None


async def test_only_one_provider_can_be_default(client: AsyncClient):
    first = await client.post(
        "/api/providers", json=ollama_payload(display_name="A", is_default=True)
    )
    second = await client.post(
        "/api/providers", json=ollama_payload(display_name="B", is_default=True)
    )

    listing = {
        item["display_name"]: item["is_default"]
        for item in (await client.get("/api/providers")).json()
    }

    assert first.status_code == 201 and second.status_code == 201
    assert listing == {"A": False, "B": True}


async def test_delete_removes_the_provider(client: AsyncClient):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]

    deleted = await client.delete(f"/api/providers/{provider_id}")

    assert deleted.status_code == 204
    assert (await client.get(f"/api/providers/{provider_id}")).status_code == 404


# --- connection test ------------------------------------------------------


async def test_connection_test_records_capabilities_and_eligibility(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]
    monkeypatch.setattr(
        service, "build_provider", lambda config, settings: FakeProvider(model_name="qwen2.5:7b")
    )

    response = await client.post(f"/api/providers/{provider_id}/test")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["structured_output_verified"] is True
    assert body["fallback_eligible"] is True
    assert body["fallback_ineligible_reason"] is None
    assert body["models"] == ["qwen2.5:7b"]

    persisted = (await client.get(f"/api/providers/{provider_id}")).json()
    assert persisted["fallback_eligible"] is True
    assert persisted["last_test_ok"] is True
    assert persisted["last_test_at"] is not None


async def test_connection_test_failure_is_persisted_not_swallowed(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]
    monkeypatch.setattr(
        service,
        "build_provider",
        lambda config, settings: FakeProvider(
            fail_with=ErrorClass.CONNECTION, fail_times=999
        ),
    )

    response = await client.post(f"/api/providers/{provider_id}/test")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["fallback_eligible"] is False

    persisted = (await client.get(f"/api/providers/{provider_id}")).json()
    assert persisted["last_test_ok"] is False
    assert persisted["last_test_error"]


async def test_an_edit_invalidates_a_previous_test_verdict(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]
    monkeypatch.setattr(service, "build_provider", lambda config, settings: FakeProvider())
    await client.post(f"/api/providers/{provider_id}/test")

    updated = await client.patch(f"/api/providers/{provider_id}", json={"model_name": "other:3b"})

    assert updated.json()["last_test_at"] is None
    assert updated.json()["fallback_eligible"] is False
    assert updated.json()["fallback_ineligible_reason"] == "not tested yet"


async def test_connection_tests_are_rate_limited(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]
    monkeypatch.setattr(service, "build_provider", lambda config, settings: FakeProvider())

    statuses = [
        (await client.post(f"/api/providers/{provider_id}/test")).status_code for _ in range(11)
    ]

    assert statuses[:10] == [200] * 10
    assert statuses[10] == 429


# --- model listing --------------------------------------------------------


async def test_models_endpoint_returns_the_provider_list(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]
    monkeypatch.setattr(service, "build_provider", lambda config, settings: FakeProvider())

    response = await client.get(f"/api/providers/{provider_id}/models")

    assert response.status_code == 200
    assert response.json() == ["fake-model"]


async def test_models_endpoint_maps_provider_errors_to_502(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    created = await client.post("/api/providers", json=ollama_payload())
    provider_id = created.json()["id"]

    class BrokenProvider:
        async def list_models(self) -> list[str]:
            raise ProviderError(ErrorClass.CONNECTION, "refused")

    monkeypatch.setattr(service, "build_provider", lambda config, settings: BrokenProvider())

    response = await client.get(f"/api/providers/{provider_id}/models")

    assert response.status_code == 502
    assert response.json()["error_code"] == "provider_connection"
