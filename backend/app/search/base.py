"""The search tool boundary (plan 5.2).

The Research agent never touches the open network. It asks a `SearchProvider`, which
in v1 is Tavily, and in every test is `FakeSearchProvider`. Keeping the interface this
small is what makes "no test may hit the network" enforceable rather than aspirational.

`source_id` is assigned by Auron, not by the provider and never by the model: the
`S1`, `S2` labels are the contract that makes citation checking mechanical. Providers
leave the field empty and the research step fills it in.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.providers.base import ErrorClass


class SearchResult(BaseModel):
    """One retrieved document, already reduced to plain text."""

    title: str
    url: str
    content: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    #: True when the provider cut the page to its per-source character budget.
    content_truncated: bool = False
    #: Filled in by Auron when the result is admitted to the run's source set.
    source_id: str | None = None


class SearchError(Exception):
    """A search failure, classified the same way provider failures are (plan 6.3).

    The class drives the run's error code and whether the step is worth retrying;
    the message is for humans.
    """

    def __init__(
        self,
        message: str,
        *,
        error_class: ErrorClass = ErrorClass.UNKNOWN,
        status_code: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.status_code = status_code
        self.detail = detail

    @property
    def retryable(self) -> bool:
        return self.error_class in (ErrorClass.CONNECTION, ErrorClass.RATE_LIMIT)

    def __str__(self) -> str:
        suffix = f" (status {self.status_code})" if self.status_code is not None else ""
        return f"{self.error_class.value}: {self.args[0]}{suffix}"


@runtime_checkable
class SearchProvider(Protocol):
    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]: ...
