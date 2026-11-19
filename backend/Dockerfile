# Auron backend image.
#
# Two stages so the runtime layer holds a resolved virtualenv and nothing that could build
# it: no compiler, no uv cache, no dev dependencies. `uv sync --locked` refuses to resolve,
# so the lockfile committed in the repository is the one that runs — an image built from
# main and the lockfile in main are the same dependency set by construction.
#
# No `--reload`: this runs the app the way production runs it. Development uses
# `uv run uvicorn app.main:app --reload` on the host instead.
FROM ghcr.io/astral-sh/uv:0.13.5-python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first: this layer is cached until the lockfile changes, so editing a source
# file does not re-resolve the world.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
RUN uv sync --locked --no-dev


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# curl is for the container health check; nothing else here needs a shell utility.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin auron

WORKDIR /app

COPY --from=builder --chown=auron:auron /app /app
COPY --chown=auron:auron docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

USER auron

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

# Migrations then the server, in one process tree, so a redeploy can never serve a schema
# the code does not expect.
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
