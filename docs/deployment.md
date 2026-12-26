# NEXUS TOOLX — Production Deployment Guide

Status of this guide: **prepared and locally verified where possible; no staging or
production deployment was executed** (no target host/domain/credentials were
provided, and Docker is not installed on the current workstation). See
`reports/mission25/` for the evidence and blockers.

## 1. Canonical architecture (recommended)

**Single-host Docker Compose** (Linux VPS, 2 vCPU / 4 GB RAM or larger) is the
canonical deployment:

- `api` — FastAPI + built React dashboard, 1 uvicorn worker, read-only root FS,
  dropped capabilities, non-root `nexus` user, health check `/api/v1/ready`.
- `worker` — background job loop (`python main.py worker`), graceful SIGTERM.
- `postgres` — `pgvector/pgvector:pg16`, persistent volume, bound to `127.0.0.1`
  only (never publicly exposed).
- `redis` — Redis 7 with AOF, bound to `127.0.0.1` only (optional but recommended).
- Reverse proxy (Caddy or Nginx) terminates TLS on 443 and proxies to
  `127.0.0.1:8000`; this is where HTTPS, HSTS, body-size limits, and request rate
  limiting are enforced.

**Render** (`render.yaml`) is a secondary option for the web + worker + managed
Postgres/Redis. Platform limitations:

- Web service disk is ephemeral: SQLite is not durable there; use the managed
  PostgreSQL connection string (the app maps `postgresql://` to `psycopg` 3).
- Redis is optional; cache/queue fall back to process-local memory with a warning
  (multi-instance shared cache is not provided by fallback).
- Only **Streamable HTTP MCP** could be exposed as a separate web service; that
  server has no built-in per-request authentication (it acts as the principal in
  its `NEXUS_API_KEY` environment) — do not expose it publicly without an
  authenticated reverse proxy, or prefer stdio for local clients.
- Background worker runs as a separate Render worker service; `JWT_SECRET` and
  `ENCRYPTION_KEY` must be set to the same values on both services.

## 2. Build and run (Docker Compose)

Prerequisites: Docker Engine 24+ with Compose v2, a domain name with DNS pointing
to the host, and TLS termination (Caddy/Nginx).

```bash
cp .env.example .env
# Edit .env. Required production values:
#   POSTGRES_PASSWORD=<strong random>
#   JWT_SECRET=<python -c "import secrets; print(secrets.token_urlsafe(48))">
#   ENCRYPTION_KEY=<python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
#   CORS_ORIGINS=https://your-domain.example
#   BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD (first admin; then remove password)

docker compose build
docker compose up -d
docker compose ps
curl -fsS http://127.0.0.1:8000/api/v1/ready
curl -fsS http://127.0.0.1:8000/api/v1/version
```

`docker-compose.yml` refuses to start without `POSTGRES_PASSWORD`, `JWT_SECRET`,
and `ENCRYPTION_KEY` (shell `${VAR:?}` checks). It sets `APP_ENV=production`,
`ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`, and the API enforces its
own production configuration validation at startup.

Database initialization/migration for the compose stack:

```bash
docker compose run --rm api python -m alembic upgrade head
```

Note: the application startup runs `init_db()` (`create_all`) for compatibility;
the canonical schema change procedure is documented in `docs/operations.md`
(backup first, then `alembic upgrade head`, then verify).

### Image-only deployment (prepared workflow)

`.github/workflows/release-image.yml` builds and pushes
`ghcr.io/<owner>/nexus-toolx:<tag>` with provenance + SBOM on `v*` tags. The
prepared `.github/workflows/deploy.yml` deploys an immutable tag over SSH behind
GitHub Environment approval (`staging`/`production`). Both workflows are
**NOT TESTED** here (no GitHub push or Docker daemon available).

To deploy a pulled image manually:

```bash
export IMAGE_TAG=sha-<commit>
docker compose pull api worker
docker compose up -d --no-build api worker
curl -fsS http://127.0.0.1:8000/api/v1/ready
```

## 3. Domain, HTTPS, and network isolation

Example Caddyfile (automatic TLS):

```caddyfile
nexus.example.com {
    encode zstd gzip
    request_body {
        max_size 10MB
    }
    reverse_proxy 127.0.0.1:8000
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        -Server
    }
}
```

- The API itself already sends CSP, `X-Frame-Options`, `X-Content-Type-Options`,
  `Referrer-Policy`, `Permissions-Policy`, and HSTS when `APP_ENV=production`.
- Do **not** publish PostgreSQL (5432) or Redis (6379) ports publicly; compose
  binds them to `127.0.0.1`. Remove those port mappings entirely if operators do
  not need local access.
- Do not trust arbitrary `X-Forwarded-*` headers from the internet; uvicorn runs
  behind the local reverse proxy only and binds `127.0.0.1:8000` on the host.
- Cross-origin access is restricted to `CORS_ORIGINS` (wildcard `*` is a startup
  error in production).
- MCP Streamable HTTP (`python main.py mcp --transport streamable-http`) is a
  separate process bound to `127.0.0.1:8765` by default. It has **no built-in HTTP
  authentication**; keep it on loopback/private network or place an authenticated
  reverse proxy in front. MCP stdio clients (Claude Desktop, Cursor, VS Code) run a
  local subprocess and need no inbound port.

## 4. Staging plan

Staging must be a separate stack with its own database, Redis, secrets, domain,
and provider keys. It must not receive production dumps or real user data.

1. Provision a separate host/VM and DNS name `staging.nexus.example.com`.
2. Create `staging.env` (untracked) with unique `POSTGRES_PASSWORD`,
   `JWT_SECRET`, `ENCRYPTION_KEY`, `CORS_ORIGINS=https://staging.nexus.example.com`,
   `APP_ENV=production`, `ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`.
3. Start the stack with `docker compose --env-file staging.env up -d --build`.
4. Run `alembic upgrade head` against the staging database.
5. Create synthetic admin/data through bootstrap env or operator API calls.
6. Execute smoke scenarios A–I in `reports/mission25/15_production_test_results.md`
   with synthetic data only.
7. Tear down staging or reset its database after the test window.

This requires explicit owner authorization and infrastructure access, which were
not available in this mission; staging deployment is **BLOCKED**.

## 5. Deployment verification checklist

- `GET /api/v1/ready` returns 200 `{"status":"ready"}`.
- `GET /api/v1/version` returns the expected RC version and build metadata.
- HTTPS certificate valid; HTTP redirects to HTTPS; HSTS present.
- `/docs`, `/redoc`, `/openapi.json` return 404 in production.
- PostgreSQL and Redis ports are not reachable from the public internet.
- Login works; dashboard loads real diagnostics (no hard-coded "All Active").
- Worker logs show `NEXUS TOOLX background worker started.` and processes queued jobs.
- Backup job completes and snapshot verifies (`RecoveryIntelligenceEngine.verify_backup`).
- Logs contain JSON with correlation IDs and no secrets.
