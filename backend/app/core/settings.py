"""Application settings, loaded from environment / .env (plan section 7)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal
from urllib.parse import quote

from pydantic import Field, model_validator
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
    #: Full DSN. Takes precedence over the parts below when set.
    database_url: str = ""
    #: Parts used to assemble the DSN when `DATABASE_URL` is absent. A deployment supplies a
    #: password as its own variable rather than inside a URL: a password embedded in a URL
    #: is a credential written down in a config file, and secret scanners are right to
    #: complain about the shape even when the value is an interpolation.
    auron_db_user: str = "auron"
    #: Named `POSTGRES_PASSWORD`, not `AURON_DB_PASSWORD`, so one variable serves both the
    #: database container and the app that connects to it. Two names for one secret is a
    #: deployment where somebody rotates half of it.
    postgres_password: str = ""
    auron_db_host: str = "localhost"
    auron_db_port: int = 5433
    auron_db_name: str = "auron"

    # --- Search tool (plan 6.5) ---
    tavily_api_key: str = ""

    # --- Provider behaviour (plan 5.7 / 6.3) ---
    model_max_retries: int = Field(default=2, ge=0, le=5)
    model_timeout_s: float = Field(default=60.0, gt=0)
    model_max_tokens: int = Field(default=2048, gt=0)
    fallback_policy: FallbackPolicy = "retryable"

    # --- Workflow budgets (plan 5.7) ---
    max_steps: int = 12
    max_revision_rounds: int = 2
    max_step_retries: int = 2
    max_tokens_per_workflow: int = 200_000
    max_wallclock_seconds: int = 900
    max_sources_per_run: int = 10

    # --- Deployment guardrails (plan 7) ---
    #: Tokens a single user may spend per UTC day across all runs, in + out. Zero disables
    #: the cap. A public demo needs a ceiling that survives a forgotten tab and a crawler;
    #: the per-run budget does not, because nothing stops the next run.
    #: Named with the AURON_ prefix because it is a deployment knob, unlike the
    #: unprefixed budget variables, which predate this decision.
    auron_daily_token_cap: int = Field(default=0, ge=0)

    # --- Run watchdog (plan 11.4) ---
    #: How long a run may record no progress before the watchdog fails it as interrupted.
    #: Zero derives the value from the run budget: twice `max_wallclock_seconds`, and never
    #: less than 30 minutes, so a legitimately slow run is not cut off mid-step.
    auron_run_stall_seconds: int = Field(default=0, ge=0)

    # --- Student identity & registration ---
    registration_enabled: bool = True
    require_email_verification: bool = True
    verification_token_ttl_hours: int = Field(default=24, ge=1, le=168)
    password_reset_token_ttl_hours: int = Field(default=2, ge=1, le=24)
    public_base_url: str = "http://localhost:5173"
    auron_storage_dir: str = "data/uploads"

    # --- Live monitoring (plan 11.2) ---
    #: Comment frame interval on the SSE stream, chosen to stay under the 60-second idle
    #: timeout most proxies apply. Tests set it low so a heartbeat is observable.
    sse_heartbeat_seconds: float = Field(default=15.0, gt=0)

    @model_validator(mode="after")
    def _resolve_database_url(self) -> Settings:
        """Fill `database_url` from the parts, or keep the development default.

        The password is percent-encoded because it is a password: `@`, `:` and `/` all
        appear in generated secrets and all break a DSN that pastes them in raw.
        """
        if self.database_url:
            return self
        password = quote(self.postgres_password, safe="")
        credentials = f"{self.auron_db_user}:{password}@" if password else f"{self.auron_db_user}@"
        self.database_url = (
            f"postgresql+asyncpg://{credentials}"
            f"{self.auron_db_host}:{self.auron_db_port}/{self.auron_db_name}"
        )
        return self

    @property
    def has_database_password(self) -> bool:
        """Whether the resolved DSN carries a password, whichever way it was supplied."""
        if self.postgres_password:
            return True
        try:
            from sqlalchemy.engine import make_url

            return bool(make_url(self.database_url).password)
        except Exception:  # noqa: BLE001 - an unparsable DSN is not a credential
            return False

    @property
    def run_stall_seconds(self) -> int:
        if self.auron_run_stall_seconds > 0:
            return self.auron_run_stall_seconds
        return max(1800, self.max_wallclock_seconds * 2)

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
                # The deployment supplies the password as its own variable rather than
                # inside a DSN, so "is the database credentialed" is a real question here.
                ("POSTGRES_PASSWORD", self.has_database_password),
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
