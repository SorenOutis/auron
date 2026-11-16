"""Redaction is the last line of defence for plan 6.4. It gets its own tests."""

from __future__ import annotations

from app.core.redaction import REDACTED, is_sensitive_key, mask_secret, redact, redact_text


def test_redacts_sensitive_keys_at_any_depth():
    payload = {
        "provider": "openai",
        "api_key": "sk-live-abcdefghijklmnop",
        "nested": {"authorization": "Bearer abc", "model": "gpt-4o-mini"},
        "steps": [{"name": "research", "secret": "hunter2", "tokens": 12}],
    }

    cleaned = redact(payload)

    assert cleaned["api_key"] == REDACTED
    assert cleaned["nested"]["authorization"] == REDACTED
    assert cleaned["steps"][0]["secret"] == REDACTED
    assert cleaned["provider"] == "openai"
    assert cleaned["nested"]["model"] == "gpt-4o-mini"
    assert cleaned["steps"][0]["tokens"] == 12


def test_redaction_does_not_mutate_the_original():
    payload = {"api_key": "sk-live-abcdefghijklmnop"}

    redact(payload)

    assert payload["api_key"] == "sk-live-abcdefghijklmnop"


def test_redacts_tokens_embedded_in_free_text():
    text = "calling with Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig now"

    cleaned = redact_text(text)

    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert REDACTED in cleaned


def test_is_sensitive_key_matching():
    assert is_sensitive_key("X-Api-Key")
    assert is_sensitive_key("refresh_token")
    assert is_sensitive_key("PASSWORD")
    assert not is_sensitive_key("model_name")
    assert not is_sensitive_key("tokens_out")


def test_mask_secret_keeps_only_a_suffix():
    masked = mask_secret("sk-proj-0123456789abcdef4f2a")

    assert masked == "***...4f2a"
    assert "0123456789" not in masked


def test_short_secrets_are_fully_masked():
    assert mask_secret("abc12345") == REDACTED
    assert mask_secret(None) is None
