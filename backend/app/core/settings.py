"""Application settings, loaded from environment / .env (plan section 7)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

FallbackPolicy = Literal["disabled", "connection_only", "retryable"]


class Settings(BaseSettings):
    """Env var names match the field names, case-insensitively (AURON_ENV -> auron_env)."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application ---
    auron_env: Literal["development", "staging", "production"] = "development"
    auron_debug: bool = True
    auron_log_level: str = "INFO"

    # --- Security (plan 6.4 / 6.6) ---
    auron_secret_key: str = ""
    auron_jwt_secret: str = ""
    auron_admin_email: str = "admin@auron.local"
    auron_admin_name: str = "Administrator"
    auron_admin_password_hash: str = ""
    auron_session_ttl_hours: int = 12
    auron_frontend_origin: str = "http://localhost:5173"

    # --- Database ---
    database_url: str = "postgresql+asyncpg://auron:auron@localhost:5433/auron"

    # --- Search tool (plan 6.5) ---
    tavily_api_key: str = ""

    # --- Provider behaviour (plan 5.7 / 6.3) ---
    model_max_retries: int = Field(default=2, ge=0, le=5)
    model_timeout_s: float = Field(default=60.0, gt=0)
    model_max_tokens: int = Field(default=2048, gt=0)
    fallback_policy: FallbackPolicy = "connection_only"

    # --- Workflow budgets (plan 5.7) ---
    max_steps: int = 12
    max_revision_rounds: int = 2
    max_step_retries: int = 2
    max_tokens_per_workflow: int = 200_000
    max_wallclock_seconds: int = 900
    max_sources_per_run: int = 10

    # --- Live monitoring (plan 11.2) ---
    #: Comment frame interval on the SSE stream, chosen to stay under the 60-second idle
    #: timeout most proxies apply. Tests set it low so a heartbeat is observable.
    sse_heartbeat_seconds: float = Field(default=15.0, gt=0)

    @property
    def is_production(self) -> bool:
        return self.auron_env == "production"

    def validate_for_startup(self) -> None:
        """Fail fast on missing secrets instead of discovering them at first use.

        Development is allowed to run without credentials so the test suite and a
        fresh clone work out of the box; production is not.
        """
        if not self.is_production:
            return
        missing = [
            name
            for name, value in (
                ("AURON_SECRET_KEY", self.auron_secret_key),
                ("AURON_JWT_SECRET", self.auron_jwt_secret),
                ("AURON_ADMIN_PASSWORD_HASH", self.auron_admin_password_hash),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(
                "Refusing to start in production without: " + ", ".join(missing)
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
