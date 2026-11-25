"""Application error taxonomy with stable error codes (plan 11.1).

Clients branch on ``error_code``, never on message text, so these strings are part of
the API contract and must not be renamed casually.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    # Auth / authorization
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    RATE_LIMITED = "rate_limited"

    # Resource
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    VALIDATION_ERROR = "validation_error"

    # Workflow lifecycle (plan 12.1 / 5.7)
    WORKFLOW_NOT_RUNNABLE = "workflow_not_runnable"
    RUN_ALREADY_ACTIVE = "run_already_active"
    STEP_BUDGET_EXCEEDED = "step_budget_exceeded"
    BUDGET_EXCEEDED = "budget_exceeded"
    TIMEOUT = "timeout"
    INTERRUPTED = "interrupted"
    REVIEWER_REJECTED = "reviewer_rejected"
    HUMAN_REJECTED = "human_rejected"
    APPROVAL_NOT_PENDING = "approval_not_pending"
    SPEND_CAP_REACHED = "spend_cap_reached"
    CANCELLED = "cancelled"

    # Providers (plan 6.3)
    PROVIDER_CONNECTION = "provider_connection"
    PROVIDER_AUTH = "provider_auth"
    PROVIDER_INVALID_CONFIG = "provider_invalid_config"
    PROVIDER_RATE_LIMIT = "provider_rate_limit"
    PROVIDER_QUOTA = "provider_quota"
    PROVIDER_PROMPT_TOO_LONG = "provider_prompt_too_long"
    SCHEMA_VALIDATION = "schema_validation"
    CONTENT_FILTER = "content_filter"

    # Tools
    SEARCH_UNAVAILABLE = "search_unavailable"

    INTERNAL = "internal_error"


class AuronError(Exception):
    """Base class carrying a stable code and an HTTP status."""

    def __init__(
        self,
        error_code: ErrorCode,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"error_code": self.error_code.value, "message": self.message}
        if self.details:
            payload["details"] = self.details
        return payload


class NotFoundError(AuronError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(ErrorCode.NOT_FOUND, message, status_code=404)


class ForbiddenError(AuronError):
    def __init__(self, message: str = "Not permitted") -> None:
        super().__init__(ErrorCode.FORBIDDEN, message, status_code=403)


class UnauthenticatedError(AuronError):
    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(ErrorCode.UNAUTHENTICATED, message, status_code=401)


class ValidationError(AuronError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(ErrorCode.VALIDATION_ERROR, message, status_code=422, details=details)
