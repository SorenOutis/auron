"""Ollama provider against a mock transport (plan 6.2). No network."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from pydantic import BaseModel

from app.providers.base import ErrorClass, ProviderError
from app.providers.ollama import OllamaProvider

CONFIG_ID = uuid.uuid4()


def build(handler, **kwargs) -> OllamaProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OllamaProvider(
        config_id=CONFIG_ID,
        model_name="llama3.2",
        host="http://localhost:11434/",
        http_client=client,
        **kwargs,
    )


def chat_response(content: str = "local answer") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "llama3.2",
            "message": {"role": "assistant", "content": content},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 24,
            "eval_count": 8,
        },
    )


async def test_successful_completion_maps_response_fields():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return chat_response("local answer")

    response = await build(handler).complete([{"role": "user", "content": "hi"}])

    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["model"] == "llama3.2"
    assert seen["body"]["stream"] is False
    assert "format" not in seen["body"]

    assert response.text == "local answer"
    assert response.provider_type == "ollama"
    assert response.usage is not None
    assert response.usage.tokens_in == 24
    assert response.usage.tokens_out == 8


async def test_schema_uses_json_format_and_describes_the_schema_in_prompt():
    captured: dict[str, object] = {}

    class Finding(BaseModel):
        claim: str
        supported: bool

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return chat_response('{"claim": "c", "supported": true}')

    await build(handler).complete([{"role": "user", "content": "hi"}], schema=Finding)

    assert captured["format"] == "json"
    messages = captured["messages"]
    assert messages[0]["role"] == "system"
    assert "supported" in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "hi"}


async def test_existing_system_message_is_reused_not_duplicated():
    captured: dict[str, object] = {}

    class Out(BaseModel):
        ok: bool

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return chat_response('{"ok": true}')

    await build(handler).complete(
        [{"role": "system", "content": "You are a researcher."}, {"role": "user", "content": "hi"}],
        schema=Out,
    )

    messages = captured["messages"]
    assert sum(1 for message in messages if message["role"] == "system") == 1
    assert "You are a researcher." in messages[0]["content"]
    assert "JSON schema" in messages[0]["content"]


async def test_missing_model_is_invalid_config_with_actionable_message():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'llama3.2' not found"})

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.error_class is ErrorClass.INVALID_CONFIG
    assert "ollama pull llama3.2" in excinfo.value.message


async def test_unreachable_host_is_connection_class():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.error_class is ErrorClass.CONNECTION
    assert excinfo.value.fallback_allowed("connection_only") is True


async def test_list_models_reads_api_tags():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={"models": [{"name": "llama3.2:latest"}, {"name": "qwen2.5:7b"}]},
        )

    assert await build(handler).list_models() == ["llama3.2:latest", "qwen2.5:7b"]


async def test_health_matches_model_ignoring_tag():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]})

    health = await build(handler).health()

    assert health.ok is True


async def test_health_reports_missing_model_with_available_list():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]})

    health = await build(handler).health()

    assert health.ok is False
    assert "qwen2.5" in health.message


async def test_health_reports_unreachable_service():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    health = await build(handler).health()

    assert health.ok is False
    assert "transport error" in health.message
