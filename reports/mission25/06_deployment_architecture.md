# Mission 25.5 — Deployment Architecture

## Requirement assessment
| Requirement | Application fact |
|---|---|
| Long-running API with WebSocket/SSE streaming? | FastAPI HTTP API; dashboard static files; MCP Streamable HTTP uses SSE/HTTP per-session. No long-lived WebSocket app endpoints found. |
| Background worker | Separate `main.py worker` process polling DB jobs. |
| Database | SQLAlchemy; SQLite for dev; PostgreSQL + pgvector recommended for production; persistent storage required. |
| Redis | Optional cache/queue backend; process-local fallback with warning. |
| MCP transports | stdio runs local subprocess (desktop clients); Streamable HTTP is a separate bind (`main.py mcp --transport streamable-http`), no built-in HTTP auth. |
| File storage | No user upload feature; sandbox temp files and backups only (see storage report). |
| Secrets | Environment-injected: DB/Redis URLs, JWT/encryption keys, provider keys. |

## Selected canonical architecture: single-host Docker Compose + TLS reverse proxy
- Host: Linux VPS (recommend ≥2 vCPU, ≥4 GB RAM, persistent SSD) or equivalent self-managed VM.
- Services: `api` (uvicorn, 1 worker, non-root, read-only root) + `worker` + `postgres` (pgvector/pgvector:pg16) + `redis` (7, AOF) + Caddy/Nginx TLS reverse proxy on 443 → `127.0.0.1:8000`.
- Only 443 (and 80 for ACME redirect) public; DB/Redis bound to loopback; API bound to loopback behind proxy.
- Persistence: `pgdata`, `redisdata`, `backups` volumes. Backups copied off-host.
- Secrets: untracked `.env`/secret store on host; `POSTGRES_PASSWORD`, `JWT_SECRET`, `ENCRYPTION_KEY` mandatory.
- Why selected: matches actual stateful Postgres + worker + local MCP process; no code changes needed; simple rollback by immutable image tag; low operational complexity. Scaling beyond one host requires shared session/limiter/queue work (documented gaps).

## Secondary option: Render (`render.yaml`)
- Web service (Docker) + worker (Docker) + managed Postgres + Render Redis.
- Limitations documented: ephemeral filesystem cannot use SQLite persistently; web/worker must share `JWT_SECRET` and `ENCRYPTION_KEY` values; MCP Streamable HTTP needs a separate authenticated service or should stay private; Redis `ipAllowList: []` keeps it internal (Render-internal only).
- Updated `render.yaml` uses `/api/v1/ready` health check and generated `ENCRYPTION_KEY` for API; worker key set manually (sync:false) to match.
- Not deployed/verified here → **BLOCKED**.

## Other platforms (not selected)
- Serverless/PaaS without persistent local processes: poor fit for long-running worker, stdio MCP subprocess, and persistent Postgres/pgvector without managed add-ons. If used, require managed Postgres + Redis and run MCP stdio on the client workstation or separate private service.

## MCP transport constraints by platform
- **stdio**: must run where Claude Desktop/Cursor/VS Code run (local workstation); not a remote hosting feature.
- **Streamable HTTP**: can run on VPS/container as a separate process (`python main.py mcp --transport streamable-http --host 127.0.0.1 --port 8765`), but no built-in auth; must be loopback/private or behind authenticated proxy. PaaS may only expose one HTTP port per web service, requiring a separate service or route not provided by default.

## Deployment documentation
Full steps, Caddyfile example, staging plan, verification checklist: `docs/deployment.md`.

## Status
Architecture selected and documented; staging/production deployment **BLOCKED** (no host/domain/credentials/Docker runtime).
