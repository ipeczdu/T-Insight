FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY backend/pyproject.toml ./
RUN pip install --upgrade pip
COPY backend/ ./
RUN pip install .

RUN useradd --system --uid 10001 tinsight && mkdir -p /data/storage /data/inbox \
    && chown -R tinsight /data
USER tinsight

ENV TINSIGHT_STORAGE_LOCAL_ROOT=/data/storage TINSIGHT_IMPORT_WATCH_ROOT=/data/inbox
EXPOSE 8000
# One worker: the in-process scheduler must run exactly once (see docs/architecture.md).
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:get_app --factory --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers"]
