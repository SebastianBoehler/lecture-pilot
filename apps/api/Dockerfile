FROM python:3.12-slim

WORKDIR /app
COPY apps/api/pyproject.toml apps/api/requirements.lock apps/api/README.md apps/api/
COPY apps/api/src apps/api/src
RUN pip install --no-cache-dir -c apps/api/requirements.lock "apps/api[agent]"

ENV PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["uvicorn", "lecturepilot.app:app", "--host", "127.0.0.1", "--port", "8000", "--no-proxy-headers", "--no-server-header", "--no-access-log"]
