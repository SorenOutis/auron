"""Log filters (plan 6.4 / 13). Logging failures are silent, so they need tests."""

from __future__ import annotations

import logging

from app.core.logging import (
    LOG_FORMAT,
    RedactionFilter,
    RequestIdFilter,
    get_request_id,
    set_request_id,
)
from app.core.redaction import REDACTED


def make_record(msg: str, args: tuple = ()) -> logging.LogRecord:
    return logging.LogRecord("test", logging.INFO, __file__, 1, msg, args, None)


def test_filter_leaves_ordinary_records_reformattable():
    """A record must survive a second formatting pass, one per handler.

    Regression: replacing msg with interpolated text while keeping args made the
    second pass raise "not all arguments converted", which logging swallows, so the
    line vanished from the log entirely.
    """
    record = make_record("Seeded account created for %s", ("admin@auron.local",))
    RedactionFilter().filter(record)
    RequestIdFilter().filter(record)
    formatter = logging.Formatter(LOG_FORMAT)

    first = formatter.format(record)
    second = formatter.format(record)

    assert "Seeded account created for admin@auron.local" in first
    assert first == second


def test_secrets_interpolated_as_arguments_are_redacted():
    record = make_record("calling provider with %s", ("Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",))

    RedactionFilter().filter(record)

    message = record.getMessage()
    assert REDACTED in message
    assert "eyJhbGciOiJIUzI1NiJ9" not in message


def test_records_without_placeholders_still_format_after_redaction():
    record = make_record("api key sk-live-abcdefghijklmnop leaked")

    RedactionFilter().filter(record)

    assert REDACTED in record.getMessage()
    assert record.getMessage() == record.getMessage()


def test_broken_format_string_does_not_raise():
    record = make_record("bad %s %s", ("only-one",))

    assert RedactionFilter().filter(record) is True


def test_request_id_filter_injects_the_current_id():
    set_request_id("abc123")
    record = make_record("hello")

    RequestIdFilter().filter(record)

    assert record.request_id == "abc123"
    assert get_request_id() == "abc123"


def test_request_id_generated_when_not_supplied():
    request_id = set_request_id()

    assert len(request_id) == 12
