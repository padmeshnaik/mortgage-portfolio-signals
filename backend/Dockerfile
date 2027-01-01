FROM python:3.12-slim-bookworm AS base
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 risklens \
    && install -d -m 0700 -o risklens -g risklens /var/lib/risklens/monthly

FROM base AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM dependencies AS development
COPY alembic.ini ./
COPY migrations/ migrations/
COPY src/ src/
COPY tests/ tests/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked
ENV RISKLENS_DEVELOPMENT=true RUFF_CACHE_DIR=/tmp/ruff
USER risklens
EXPOSE 8000
CMD ["uvicorn", "risklens.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]

FROM dependencies AS builder
COPY src/ src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

FROM base AS runtime
COPY alembic.ini ./
COPY migrations/ migrations/
COPY --from=builder /app/.venv /app/.venv
USER risklens
EXPOSE 8000
CMD ["uvicorn", "risklens.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
