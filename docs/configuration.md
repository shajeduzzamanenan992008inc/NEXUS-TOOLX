# Configuration, Database & Deployment

## Environment variables

Copy `.env.example` to `.env`. Core settings (see `core/config.py`):

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `production` enables strict startup validation (refuses weak secrets, debug, wildcard CORS, open signup, API docs, sandbox network) |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8000` | API bind address |
| `DATABASE_URL` | `sqlite:///./data/nexus_toolx.db` | SQLite or PostgreSQL URL |
| `REDIS_URL` | empty | Optional Redis; otherwise process-local in-memory cache fallback |
| `JWT_SECRET` | random per process | **Set a stable >=32 char secret in production** |
| `JWT_EXPIRE_MINUTES` | `60` | Access token lifetime |
| `ENCRYPTION_KEY` | empty | Fernet key or >=32-char secret for encrypted credentials; required in production |
| `ENCRYPTION_KEY_PREVIOUS` | empty | Optional previous key for decrypt-only fallback during key rotation |
| `ALLOW_TENANT_SELF_SIGNUP` | `true` | Must be `false` in production (blocks new-tenant self-registration) |
| `ENABLE_API_DOCS` | `true` | Must be `false` in production (`/docs`, `/redoc`, `/openapi.json` disabled) |
| `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` | empty | Optional bootstrap admin creation in default tenant |
| `BOOTSTRAP_TENANT_SLUG` | `default` | Default tenant slug |
| `CORS_ORIGINS` | local Vite origins | Comma-separated allowed origins |
| `SANDBOX_TIMEOUT_SECONDS` / `SANDBOX_MEMORY_MB` / `SANDBOX_CPU_SECONDS` | `15` / `256` / `10` | Sandbox limits |
| `SANDBOX_ALLOW_NETWORK` | `false` | Keep false in production |
| `SANDBOX_WORK_DIR` | `./data/sandbox` | Sandbox temp root |
| `MAX_AGENT_DEPTH` / `MAX_AGENT_ITERATIONS` / `MAX_WORKFLOW_TIMEOUT_SECONDS` | `4` / `12` / `120` | Agent/workflow budgets |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | empty | Provider credentials (never hardcode) |
| `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL`, `GEMINI_BASE_URL`, `OLLAMA_BASE_URL` | vendor defaults | Provider endpoints |
| `MCP_TRANSPORT` | `stdio` | `stdio` or `streamable-http` |
| `MCP_SERVER_NAME` / `MCP_STREAMABLE_PATH` | `nexus-toolx` / `/mcp` | MCP server metadata/path |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8765` | Bind address for `main.py mcp --transport streamable-http` |
| `BACKUP_DIR` | `./backups` | Default directory for SQLite snapshots |
| `NEXUS_BUILD_ID` / `NEXUS_GIT_COMMIT` | empty | Optional release provenance returned by `/version` |
| `NEXUS_API_KEY` | empty (read by MCP server) | Scoped key for MCP authentication |
| `OTEL_SERVICE_NAME` / `OTEL_EXPORTER_OTLP_ENDPOINT` | `nexus-toolx` / empty | Tracing metadata (exporter endpoint unconfigured) |

## Database setup

### SQLite (local development / tests)
```bash
.venv/Scripts/python.exe main.py init-db
```
`init-db` creates the schema and idempotently seeds 10 native tools + provider
profiles for the default tenant. SQLite runs with `foreign_keys=ON`,
`journal_mode=WAL`, and `busy_timeout=5000`.

### Alembic migrations
```bash
# upgrade
DATABASE_URL=sqlite:///./data/nexus_toolx.db .venv/Scripts/python.exe -m alembic upgrade head
# verify connectivity
.venv/Scripts/python.exe -c "from storage.database import check_db_health; print(check_db_health())"
```
The single revision `0001_initial_schema` creates 33 tables (verified locally).
SQL reference migrations live in `storage/migrations/sql/001_initial_schema.{up,down}.sql`
and `002_pgvector_extension.{up,down}.sql` for PostgreSQL + pgvector.

Rollback strategy: keep a snapshot backup before schema changes (`python main.py
worker` + `/api/v1/admin/jobs/backup`, or SQLite file copy), run `alembic
downgrade` only after verifying the revision's `downgrade()` implementation, or
restore the snapshot. PostgreSQL + pgvector runtime verification is **BLOCKED**
in this environment (no PostgreSQL server available).

## AI provider configuration

Provider rows are seeded per tenant on registration/init (`openai`, `anthropic`,
`gemini`, `ollama-local`, `nexus-local-deterministic`). Configure real providers
by setting `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` (or the
`api_key_env` referenced by the provider row).

Live checks (never fake a healthy state):
```bash
curl -X POST http://127.0.0.1:8000/api/v1/models/{provider_id}/health -H "Authorization: Bearer $TOKEN"
curl http://127.0.0.1:8000/api/v1/models/{provider_id}/models -H "Authorization: Bearer $TOKEN"
```
States: `healthy`, `deterministic_fallback` (explicit non-LLM local adapter),
`unconfigured`, `unauthorized`, `degraded`, `unavailable`, `unreachable`,
`unknown`, `not_tested`. The deterministic fallback is always labeled in the
response (`deterministic_fallback: true`).

## Diagnostics & monitoring

- `GET /api/v1/health` — database + cache + runtime snapshot (overall `healthy`, `degraded`, or `unavailable`).
- `GET /api/v1/diagnostics` — authenticated per-component report: database, cache, built-in MCP probe, external MCP connections, provider states, executable tools, agents, workflows, background jobs, security, warnings.
- `GET /api/v1/audit` — tenant audit trail with `correlation_id`; logs are structured JSON and redact sensitive keys.
- `/api/v1/evaluations`, `/api/v1/overview`, `/api/v1/analytics` — real execution metrics.

## Deployment guide

Production deployment, staging, networking, monitoring, backup and rollback are
documented in `docs/deployment.md`, `docs/operations.md`, `docs/security_baseline.md`
and `docs/release_process.md`.

Local:
```bash
.venv/Scripts/python.exe main.py api --host 127.0.0.1 --port 8000
.venv/Scripts/python.exe main.py worker
cd dashboard && npm ci && npm run build   # FastAPI serves dashboard/dist
```

Docker Compose: `docker-compose.yml` defines the API with read-only root FS,
dropped capabilities, and `no-new-privileges`. Set production secrets in the
environment (never commit `.env`). Before production:
1. Set `APP_ENV=production`, strong `JWT_SECRET`, `ENCRYPTION_KEY`.
2. Use PostgreSQL (`DATABASE_URL=postgresql+psycopg://...`) and apply migrations.
3. Set a shared rate limiter/cache (Redis) for multi-worker deployments.
4. Replace the subprocess sandbox with OS-level isolation for untrusted tools.
5. Configure OTel exporter endpoint if tracing is required.

## Troubleshooting

- `401` on MCP/API: check `NEXUS_API_KEY` or JWT expiry/`JWT_SECRET`.
- Provider shows `unconfigured`: set the referenced API key variable and restart.
- `unauthorized` from provider health: key is wrong/revoked.
- External MCP `unreachable`: verify command/args or URL; stdio env values are encrypted with `ENCRYPTION_KEY`. For key rotation set the old key as `ENCRYPTION_KEY_PREVIOUS`, then re-register/re-save credentials under the new key before removing the previous key.
- `approval_required` (409): workflow contains `requires_approval` steps or a tool needs higher autonomy/untrusted approval; request approval and have an admin/operator approve it. Client-supplied `has_approval` fields are ignored.
- Production startup refuses to start: read the `Unsafe production configuration:` error and set strong `JWT_SECRET`/`ENCRYPTION_KEY`, `ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`, explicit `CORS_ORIGINS`, and `APP_DEBUG=false`.
- `database is locked` on SQLite under parallel workflow steps: usually transient (5s busy timeout); reduce parallel steps or use PostgreSQL.
- Cursor/Claude Desktop cannot start server: use absolute paths and verify `.venv` Python can run `main.py mcp --transport stdio`.
