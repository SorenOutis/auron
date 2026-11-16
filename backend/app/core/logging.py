"""Logging with request correlation and redaction (plan 6.4).

The redaction filter is installed on the root handler, so a developer who writes
``logger.info("calling %s", headers)`` cannot leak an Authorization header even if they
never think about it. That is the point of putting it here rather than in each call site.
"""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

from app.core.redaction import redact_text

_request_id: ContextVar[str] = ContextVar("request_id", default="-")

LOG_FORMAT = "%(asctime)s %(levelname)-8s [%(request_id)s] %(name)s: %(message)s"


def set_request_id(value: str | None = None) -> str:
    request_id = value or uuid.uuid4().hex[:12]
    _request_id.set(request_id)
    return request_id


def get_request_id() -> str:
    return _request_id.get()


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id.get()
        return True


class RedactionFilter(logging.Filter):
    """Redacts the fully formatted message, including interpolated arguments.

    The record is only mutated when redaction actually changed something, and when it
    does, ``args`` is cleared alongside ``msg``. Replacing ``msg`` with an interpolated
    string while leaving ``args`` populated breaks every later formatting pass: the
    second handler formats ``msg % args`` on text that no longer contains a
    placeholder and raises "not all arguments converted". Logging swallows that
    exception, so the line simply disappears.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken format string must not kill logging
            return True
        redacted = redact_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactionFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # httpx logs full request URLs at INFO on some paths; keep its noise down.
    logging.getLogger("httpx").setLevel(logging.WARNING)
