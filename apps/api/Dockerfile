FROM python:3.12-slim

WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/README.md apps/api/
COPY apps/web/src/speech/whistleAssets.json apps/web/src/speech/
COPY apps/api/src apps/api/src
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
RUN uv sync --project apps/api --locked --no-editable --no-cache
ENV PATH="/app/apps/api/.venv/bin:$PATH"

ENV PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["uvicorn", "lecturepilot.app:app", "--host", "127.0.0.1", "--port", "8000", "--no-proxy-headers", "--no-server-header", "--no-access-log"]
