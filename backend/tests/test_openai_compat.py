"""OpenAI-compatible provider against a mock transport (plan 6.1). No network."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from pydantic import BaseModel

from app.providers.base import ErrorClass, ProviderError
from app.providers.openai_compat import OpenAICompatibleProvider

CONFIG_ID = uuid.uuid4()

API_KEY = "sk-placeholder-test-key"


def build(handler, **kwargs) -> OpenAICompatibleProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleProvider(
        config_id=CONFIG_ID,
        base_url="https://api.example.com/v1/",
        model_name="gpt-x",
        api_key=API_KEY,
        http_client=client,
        **kwargs,
    )


def chat_response(content: str = "hello") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "gpt-x-2024-01",
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 3},
        },
    )


async def test_successful_completion_maps_response_fields():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return chat_response("the answer")

    response = await build(handler).complete([{"role": "user", "content": "hi"}])

    assert seen["url"] == "https://api.example.com/v1/chat/completions"
    assert seen["auth"] == f"Bearer {API_KEY}"
    assert seen["body"]["model"] == "gpt-x"
    assert seen["body"]["messages"] == [{"role": "user", "content": "hi"}]

    assert response.text == "the answer"
    assert response.provider_type == "openai"
    assert response.provider_config_id == CONFIG_ID
    assert response.model_name == "gpt-x-2024-01"
    assert response.usage is not None
    assert response.usage.tokens_in == 11
    assert response.usage.tokens_out == 3
    assert response.finish_reason == "stop"
    assert response.latency_ms >= 0


async def test_schema_is_sent_as_json_schema_response_format():
    captured: dict[str, object] = {}

    class Report(BaseModel):
        title: str
        sections: list[str]

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return chat_response('{"title": "t", "sections": []}')

    await build(handler).complete([{"role": "user", "content": "hi"}], schema=Report)

    response_format = captured["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["name"] == "Report"
    assert "title" in response_format["json_schema"]["schema"]["properties"]


async def test_auth_failure_is_classified_and_not_retryable_for_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.error_class is ErrorClass.AUTH
    assert excinfo.value.fallback_allowed("connection_only") is False


async def test_a_tool_call_instead_of_content_is_named_not_shrugged_at():
    """Observed on a gateway that implements `response_format` by attaching its own tools.

    `content` is null, so the reply "looks" empty; the useful facts are that the model
    answered with a tool call at all, and which tool. Reporting "did not return valid
    JSON" sent the operator looking at the model instead of at their gateway.
    """

    class Report(BaseModel):
        title: str

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "agent-model",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "memory_search",
                                        "arguments": '{"query": "probe"}',
                                    },
                                }
                            ],
                        },
                    }
                ],
            },
        )

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}], schema=Report)

    assert excinfo.value.error_class is ErrorClass.SCHEMA_VALIDATION
    assert "tool call" in excinfo.value.message
    assert "memory_search" in (excinfo.value.detail or "")
    assert excinfo.value.fallback_allowed("connection_only") is False


async def test_server_error_is_connection_class():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="overloaded")

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.error_class is ErrorClass.CONNECTION
    assert excinfo.value.fallback_allowed("connection_only") is True


async def test_transport_failure_is_connection_class():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.error_class is ErrorClass.CONNECTION


async def test_malformed_payload_is_invalid_config():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.error_class is ErrorClass.INVALID_CONFIG


class Report(BaseModel):
    title: str


async def test_an_endpoint_that_rejects_response_format_is_asked_again_without_it():
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if "response_format" in body:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": (
                            "Expected the 'name' of a(n) 'json_schema' 'response_format' "
                            "to be non-empty."
                        )
                    }
                },
            )
        return chat_response('{"title": "t"}')

    provider = build(handler)
    response = await provider.complete([{"role": "user", "content": "hi"}], schema=Report)

    assert [("response_format" in body) for body in bodies] == [True, False]
    assert response.text == '{"title": "t"}'

    # The endpoint said no once; later calls must not pay a round trip to hear it again.
    await provider.complete([{"role": "user", "content": "hi"}], schema=Report)

    assert len(bodies) == 3
    assert "response_format" not in bodies[2]


async def test_a_400_that_is_not_about_response_format_still_fails():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "unknown model gpt-x"}})

    with pytest.raises(ProviderError) as excinfo:
        await build(handler).complete([{"role": "user", "content": "hi"}], schema=Report)

    assert excinfo.value.error_class is ErrorClass.INVALID_CONFIG


async def test_list_models_returns_ids():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": "gpt-x"}, {"id": "gpt-y"}]})

    assert await build(handler).list_models() == ["gpt-x", "gpt-y"]


async def test_health_treats_missing_model_endpoint_as_healthy():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    health = await build(handler).health()

    assert health.ok is True
    assert health.capabilities is not None
    assert health.capabilities.model_listing is False


async def test_health_reports_model_absent_from_list():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "some-other-model"}]})

    health = await build(handler).health()

    assert health.ok is False
    assert "gpt-x" in health.message
