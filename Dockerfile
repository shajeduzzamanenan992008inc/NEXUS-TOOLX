# syntax=docker/dockerfile:1.7
# NEXUS TOOLX production image: multi-stage, non-root runtime, health check, graceful SIGTERM.
FROM node:22-alpine AS dashboard-builder
WORKDIR /app/dashboard
COPY dashboard/package.json dashboard/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
COPY dashboard/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_HOST=0.0.0.0 \
    APP_PORT=8000 \
    SANDBOX_WORK_DIR=/app/data/sandbox

RUN groupadd --system nexus && useradd --system --gid nexus --create-home nexus
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy only NEXUS mainline runtime code and assets; no tests, reports, secrets or vendored trees.
COPY main.py ./
COPY api ./api
COPY agents ./agents
COPY core ./core
COPY engines ./engines
COPY execution ./execution
COPY integrations ./integrations
COPY memory ./memory
COPY models ./models
COPY registry ./registry
COPY nexus_installer ./nexus_installer
COPY storage ./storage
COPY workers ./workers
COPY config ./config
COPY scripts/__init__.py scripts/benchmark_registry.py ./scripts/
COPY --from=dashboard-builder /app/dashboard/dist ./dashboard/dist

RUN mkdir -p /app/data/sandbox /app/logs /app/backups && chown -R nexus:nexus /app
USER nexus

EXPOSE 8000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready')" || exit 1

CMD ["python", "main.py", "api"]
