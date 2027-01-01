"""Minimal email delivery abstraction for verification and password-reset messages.

The default ``LogEmailSender`` records that a message was queued without leaking raw
tokens into production logs. A real SMTP or API adapter can implement ``EmailSender``
later without changing the auth service.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text_body: str
    purpose: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class LogEmailSender:
    """Development/default sender that logs delivery metadata only (never secrets)."""

    async def send(self, message: EmailMessage) -> None:
        logger.info("Email queued: purpose=%s recipient=%s", message.purpose, message.to)


default_email_sender: EmailSender = LogEmailSender()
