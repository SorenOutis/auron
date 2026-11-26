"""Model providers: the boundary between agents and vendor APIs (plan 6)."""

from app.providers.base import (
    ErrorClass,
    FallbackPolicy,
    Message,
    ModelProvider,
    ModelResponse,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    ProviderType,
    StructuredOutputProbe,
    UsageInfo,
    classify_exception,
    classify_http_error,
    verify_structured_output,
)
from app.providers.cooldown import COOLDOWNS, ProviderCooldown, host_of
from app.providers.fake import FakeProvider
from app.providers.ollama import OllamaProvider
from app.providers.openai_compat import OpenAICompatibleProvider
from app.providers.resolver import ProviderResolver, ProviderSwitch

__all__ = [
    "COOLDOWNS",
    "ErrorClass",
    "FallbackPolicy",
    "FakeProvider",
    "Message",
    "ModelProvider",
    "ModelResponse",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "ProviderCapabilities",
    "ProviderCooldown",
    "ProviderError",
    "ProviderHealth",
    "ProviderResolver",
    "ProviderSwitch",
    "ProviderType",
    "StructuredOutputProbe",
    "UsageInfo",
    "classify_exception",
    "classify_http_error",
    "host_of",
    "verify_structured_output",
]
