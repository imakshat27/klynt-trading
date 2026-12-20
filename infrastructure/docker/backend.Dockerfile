FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --extra strategy && useradd --create-home klynt

COPY backend ./backend
COPY alembic.ini ./
COPY migrations ./migrations

USER klynt
EXPOSE 8000
# The API is only reachable through Caddy on the internal network, so its X-Forwarded-For
# header is trusted to carry the real client address (used by login throttling).
CMD ["uvicorn", "backend.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
