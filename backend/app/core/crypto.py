"""Credential encryption at rest (plan 6.4).

Fernet is authenticated encryption: a tampered or truncated token fails to decrypt
rather than silently producing a different key. Losing AURON_SECRET_KEY makes stored
credentials unrecoverable by design, which is why the settings UI exposes a
"re-enter API key" path instead of pretending otherwise.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.settings import Settings


class SecretKeyMissingError(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "AURON_SECRET_KEY is not set, so provider credentials cannot be encrypted. "
            'Generate one with: python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"'
        )


class SecretDecryptionError(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "Stored credential could not be decrypted. AURON_SECRET_KEY has changed "
            "or the value is corrupt; re-enter this provider's API key."
        )


@lru_cache(maxsize=4)
def _fernet(key: str) -> Fernet:
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_secret(plaintext: str | None, settings: Settings) -> str | None:
    if plaintext is None:
        return None
    if not settings.auron_secret_key:
        raise SecretKeyMissingError()
    return _fernet(settings.auron_secret_key).encrypt(plaintext.encode()).decode()


def decrypt_secret(token: str | None, settings: Settings) -> str | None:
    if token is None:
        return None
    if not settings.auron_secret_key:
        raise SecretKeyMissingError()
    try:
        return _fernet(settings.auron_secret_key).decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise SecretDecryptionError() from exc
