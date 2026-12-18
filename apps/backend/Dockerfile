FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# копируем манифесты монорепы для кэширования слоев
COPY pyproject.toml uv.lock ./
COPY packages/shared/pyproject.toml packages/shared/
COPY apps/backend/pyproject.toml apps/backend/
COPY apps/bot/pyproject.toml apps/bot/
COPY apps/admin/pyproject.toml apps/admin/
COPY apps/mcp/pyproject.toml apps/mcp/
COPY packages/shared packages/shared

# ставим зависимости бэкенда без самого исходного кода
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --package backend

# копируем исходники shared и бэка
COPY apps/backend apps/backend

# доустанавливаем сам проект
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package backend

# финальный чистый образ
FROM python:3.13-slim-bookworm

WORKDIR /app

# забираем готовое venv окружение
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/apps/backend /app/apps/backend
COPY --from=builder /app/packages/shared /app/packages/shared

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/apps/backend/src:/app/packages/shared/src" \
    PYTHONUNBUFFERED=1

EXPOSE 8000
COPY apps/backend/entrypoint.sh ./
RUN chmod +x entrypoint.sh

ENTRYPOINT ["sh", "./entrypoint.sh"]

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
