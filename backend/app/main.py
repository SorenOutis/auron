"""FastAPI application factory (plan 8).

Startup order matters: settings are validated before anything else so a missing secret
in production fails immediately rather than at the first provider call, and the seeded
account is created before the first request can arrive.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes import (
    academic,
    academic_tools,
    admin,
    auth,
    documents,
    evals,
    health,
    profile,
    projects,
    providers,
    runs,
    skills,
    workflows,
)
from app.core.errors import AuronError, ErrorCode
from app.core.logging import configure_logging, set_request_id
from app.core.settings import Settings, get_settings
from app.db.seed import ensure_seed_user
from app.db.session import dispose_engine, get_sessionmaker
from app.services.watchdog import run_watchdog
from app.services.workflows import recover_orphaned_runs

logger = logging.getLogger(__name__)


def _serialize_validation_errors(exc: RequestValidationError) -> list[dict[str, object]]:
    """Flatten pydantic errors into something JSON can hold.

    `exc.errors()` includes the original exception object in `ctx` for errors raised by
    custom validators, which is not serializable — returning it directly turns any 422
    from a validator into a 500.
    """
    serialized: list[dict[str, object]] = []
    for error in exc.errors():
        item: dict[str, object] = {
            "loc": [str(part) for part in error.get("loc", ())],
            "msg": str(error.get("msg", "")),
            "type": str(error.get("type", "")),
        }
        context = error.get("ctx")
        if context:
            item["ctx"] = {str(key): str(value) for key, value in context.items()}
        serialized.append(item)
    return serialized


async def _recover_orphans() -> None:
    """Fail runs that were in flight when the process last stopped (plan 11.4).

    Skipped when the database is unreachable, which is the same case that skips seeding:
    a development boot must still reach the point where the UI can say why.
    """
    try:
        async with get_sessionmaker()() as session:
            await recover_orphaned_runs(session)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Orphaned-run recovery skipped: %s", exc)


async def _seed_account(settings: Settings) -> None:
    try:
        async with get_sessionmaker()() as session:
            await ensure_seed_user(session, settings)
    except Exception as exc:  # noqa: BLE001
        # In development the API must still boot so the UI can show a clear
        # "database unreachable" state instead of a connection-refused stack trace.
        # In production, a missing database is a startup failure.
        if settings.is_production:
            raise
        logger.warning("Database unavailable during startup; account not seeded: %s", exc)


def create_app(settings: Settings | None = None, *, seed: bool = True) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.auron_log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        settings.validate_for_startup()
        if seed:
            await _seed_account(settings)
            await _recover_orphans()
        # Recovery handles a restart; the watchdog handles a task that died while the
        # process stayed up. Without it such a run says "working" forever.
        watchdog = asyncio.create_task(run_watchdog(settings))
        try:
            yield
        finally:
            watchdog.cancel()
            with suppress(asyncio.CancelledError):
                await watchdog
            await dispose_engine()

    app = FastAPI(
        title="Auron API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.auron_frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = set_request_id(request.headers.get("X-Request-ID"))
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(AuronError)
    async def auron_error_handler(_: Request, exc: AuronError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error_code": ErrorCode.VALIDATION_ERROR.value,
                "message": "Request validation failed",
                "details": {"errors": _serialize_validation_errors(exc)},
            },
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(projects.router)
    app.include_router(academic.router)
    app.include_router(documents.router)
    app.include_router(academic_tools.router)
    app.include_router(admin.router)
    app.include_router(providers.router)
    app.include_router(workflows.router)
    app.include_router(runs.router)
    app.include_router(evals.router)
    app.include_router(skills.router)
    return app


app = create_app()
