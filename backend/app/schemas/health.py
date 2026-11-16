"""Health response (plan 11).

`status` is `ok` only when every check passes. The endpoint deliberately returns HTTP
200 with `degraded` for a failing dependency: liveness and readiness are different
questions, and a container orchestrator restarting the API because Postgres is down
does not make Postgres come up.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class CheckOut(BaseModel):
    ok: bool
    detail: str


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    checks: dict[str, CheckOut]
