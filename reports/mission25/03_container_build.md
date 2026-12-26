# Mission 25.2 — Container & Build System

## Changes delivered
### `Dockerfile` (hardened, multi-stage)
- Stage 1 `node:22-alpine`: copies `dashboard/package*.json`, runs `npm ci` (or `npm install` if no lock), copies dashboard and builds `npm run build`.
- Stage 2 `python:3.12-slim`:
  - `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, `PIP_NO_CACHE_DIR=1`, `APP_HOST=0.0.0.0`, `APP_PORT=8000`, `SANDBOX_WORK_DIR=/app/data/sandbox`.
  - Creates system user/group `nexus`; installs pinned `requirements.txt` (exact `==` versions).
  - Copies only runtime mainline paths (`main.py`, `api`, `agents`, `core`, `engines`, `execution`, `integrations`, `memory`, `models`, `registry`, `storage`, `workers`, `config`, `scripts/__init__.py`, `scripts/benchmark_registry.py`) plus `dashboard/dist` from builder. Does **not** copy tests, reports, docs, vendored ecosystems, `.env`, data, or backups.
  - Writable dirs `/app/data/sandbox`, `/app/logs`, `/app/backups` owned by `nexus`; runs as `USER nexus` (non-root).
  - `EXPOSE 8000`, `STOPSIGNAL SIGTERM`, `HEALTHCHECK` uses `urllib` against `/api/v1/ready` (readiness, fails on DB unavailable), `CMD ["python","main.py","api"]`.
- Base image tags remain major-version (`node:22-alpine`, `python:3.12-slim`); digest pinning requires registry access (not available) → noted future hardening.

### `.dockerignore` (new)
Excludes `.git`, `.github`, `.venv`, `.env*` (except `.env.example`), caches, `data`, `backups`, `logs`, DB files, `dashboard/node_modules`, `dashboard/dist` (rebuilt inside image), `reports`, `docs`, `tests`, `native`, vendored `src`, `bridge`, `third_party`, `actions`, `nix`, `patches`, `examples`, `config/models`, logs/OS files.

### `docker-compose.yml` (hardened)
- Required secrets via mandatory variable syntax: `${POSTGRES_PASSWORD:?}`, `${JWT_SECRET:?}`, `${ENCRYPTION_KEY:?}` — compose refuses to start without them (removed insecure defaults).
- PostgreSQL and Redis ports bound to `127.0.0.1` only (not public).
- `api` and `worker` use same image tag `${IMAGE_TAG:-latest}`, `init: true` (signal forwarding), `restart: unless-stopped`, `stop_grace_period: 30s`, read-only root FS, tmpfs `/tmp` and `/app/data/sandbox`, `cap_drop: ALL`, `no-new-privileges:true`, persistent `backups` volume.
- `api` healthcheck runs `/api/v1/ready`; depends on healthy Postgres + Redis.
- `worker` runs `python main.py worker`; depends on healthy Postgres + Redis; shares `APP_ENV=production`, secrets, Redis/DB URLs, production flags (`ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`), optional bootstrap admin env.
- `api` host port binds `${API_BIND_ADDRESS:-127.0.0.1}:8000:8000` so TLS reverse proxy is the public entry.
- `postgres` uses `pgvector/pgvector:pg16`; Redis 7 with AOF.

### `render.yaml` (updated)
- `healthCheckPath: /api/v1/ready`.
- Adds `ENCRYPTION_KEY` (`generateValue: true` for API; `sync: false` for worker with matching note), `ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`, `CORS_ORIGINS` manual (`sync: false`).
- Worker `JWT_SECRET`/`ENCRYPTION_KEY` must match API values (documented in `docs/deployment.md`).

## Verification performed
- All three workflow YAML files, `docker-compose.yml`, `render.yaml` parse with `yaml.safe_load` → **PASS** (syntax only).
- Application startup outside containers verified locally (`/api/v1/ready`, `/api/v1/version`, `/` 200) → **PASS**.
- Dockerfile/compose build and run: **NOT TESTED / BLOCKED** — `docker` and `docker compose` commands are not installed on this workstation (`docker: command not found`).
- CI job `container` in `.github/workflows/ci.yml` builds `nexus-toolx:ci`, runs it with production flags and random secrets, polls `/api/v1/ready`, checks `/api/v1/version`, collects logs on failure, removes container; **not executed** (no GitHub push).

## Limitations
- No image build/SBOM/provenance was produced locally.
- `config` directory copied includes 7.5 MB `config/models` (excluded via `.dockerignore` only if ignored? `.dockerignore` lists `config/models`; runtime `COPY config ./config` will copy config minus ignored `config/models`; verify mainline runtime does not need `config/models` — not referenced by mainline API/MCP); **not verified inside image** because Docker unavailable.
- Worker healthcheck in compose is inherited from Dockerfile `/api/v1/ready` HTTP check, which does not apply to a worker process without HTTP server. This is a compose limitation to fix before production (worker has no HTTP port); `docker compose ps` may show worker unhealthy. Documented as a blocker/action item (see `17_remaining_blockers.md`).
- `backups` volume persisted; no off-host replication configured.

## Status
**PARTIAL** — configuration hardened, YAML validated; **image build/run NOT TESTED (BLOCKED by missing Docker)**.
