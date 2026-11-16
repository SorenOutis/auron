"""Credential encryption at rest (plan 6.4)."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.core.crypto import (
    SecretDecryptionError,
    SecretKeyMissingError,
    decrypt_secret,
    encrypt_secret,
)
from app.core.settings import Settings

# Deliberately low entropy and obviously synthetic: it exercises the same code path as
# a real key without resembling a credential to a secret scanner.
PLAINTEXT = "sk-placeholder-not-a-real-key"


def settings(key: str = "") -> Settings:
    return Settings(_env_file=None, auron_secret_key=key)


def test_round_trip():
    key = Fernet.generate_key().decode()
    cfg = settings(key)

    token = encrypt_secret(PLAINTEXT, cfg)

    assert token is not None
    assert PLAINTEXT not in token
    assert decrypt_secret(token, cfg) == PLAINTEXT


def test_none_passes_through_for_providers_without_keys():
    cfg = settings(Fernet.generate_key().decode())

    assert encrypt_secret(None, cfg) is None
    assert decrypt_secret(None, cfg) is None


def test_encrypting_without_a_key_fails_with_actionable_message():
    with pytest.raises(SecretKeyMissingError) as excinfo:
        encrypt_secret("secret", settings(""))

    assert "AURON_SECRET_KEY" in str(excinfo.value)


def test_decrypting_with_a_different_key_fails_loudly():
    token = encrypt_secret(PLAINTEXT, settings(Fernet.generate_key().decode()))

    with pytest.raises(SecretDecryptionError):
        decrypt_secret(token, settings(Fernet.generate_key().decode()))


def test_tampered_ciphertext_fails_loudly():
    key = Fernet.generate_key().decode()
    cfg = settings(key)
    token = encrypt_secret(PLAINTEXT, cfg)
    assert token is not None

    with pytest.raises(SecretDecryptionError):
        decrypt_secret(token[:-4] + "AAAA", cfg)
