FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./
COPY packages/shared/pyproject.toml packages/shared/
COPY apps/backend/pyproject.toml apps/backend/
COPY apps/bot/pyproject.toml apps/bot/
COPY apps/admin/pyproject.toml apps/admin/
COPY apps/mcp/pyproject.toml apps/mcp/
COPY packages/shared packages/shared

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --package bot

COPY apps/bot apps/bot

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package bot

FROM python:3.13-slim-bookworm

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/apps/bot /app/apps/bot
COPY --from=builder /app/packages/shared /app/packages/shared

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/apps/bot/src:/app/packages/shared/src" \
    PYTHONUNBUFFERED=1

CMD ["python", "/app/apps/bot/src/main.py"]
