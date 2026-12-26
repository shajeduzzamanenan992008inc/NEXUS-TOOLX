# Mission 23 — Dashboard, Database & Observability Report

## Dashboard integration
Preserved all 18 sections. Changes:
- **Overview**: removed hard-coded `All Active` badge and static catalog status.
  Now fetches `/api/v1/diagnostics` and `/api/v1/engines`; shows overall runtime
  state (`healthy`/`degraded`/`unavailable`), loaded module count, per-component
  diagnostics grid, honest warnings, refresh button, and per-engine
  `runtime_status` (`loaded`/`unavailable`) with declared status shown separately.
- **Model Center**: added per-provider **Health Check** (`POST /models/{id}/health`)
  and **Models** discovery buttons; displays recorded health and health result
  detail; deterministic local adapter labeled "Deterministic (non-LLM)".
- **MCP Federation Hub**: added **Health Check** button
  (`POST /federation/connections/{id}/health`); health badges differentiate
  `registered` (warn) from `healthy` (ok) and `unreachable`/`revoked` (bad).
- All existing sections/API connections retained.

**Verified**: `npm run build` PASS, `npm run lint` PASS.
**Not verified**: visual browser rendering was not viewed; UI behavior was
verified through backend API tests and build/type-check only (reported as PARTIAL).

## Backend diagnostics & observability (`integrations/diagnostics.py`, new)
`GET /api/v1/diagnostics` (authenticated) reports with verifiable sources:
- database health (`check_db_health`),
- cache health/backend + in-memory fallback warning,
- built-in MCP server live probe (real `list_tools`/`list_resources`),
- external MCP connections states (`healthy`, `not_tested`, `unavailable`, revoked),
- AI provider states (`healthy`, `deterministic_fallback`, `unconfigured`,
  `degraded`, `unavailable`, `not_tested`, `unknown`) and live count,
- tools: visible, executable (real native handler / stored source / healthy external
  connection), approved, untrusted, revoked,
- agents (13 specialists + registered external agents),
- workflows/executions/recorded tool executions,
- background jobs counts,
- security (emergency stop, blocked events),
- runtime monitor snapshot, warnings, latency.

`GET /api/v1/health` now returns `healthy`/`degraded`/`unavailable` from real DB/cache
checks instead of always `ok`.
`GET /api/v1/engines` now verifies each engine module import at runtime
(`runtime_status`), rather than trusting declared catalog status.

Structured JSON logs with correlation IDs and redaction already existed; audit
events carry `correlation_id`; verified via API test.

## Database & data consistency
- SQLite: `foreign_keys=ON`, WAL, `synchronous=NORMAL`, added `busy_timeout=5000`.
- `init-db` idempotent seed verified (`native_tools_seeded: 0`, `providers_seeded: 0` on repeat).
- New tenants: provider profiles seeded on registration.
- **Alembic upgrade** on fresh SQLite DB: PASS (33 tables).
- **Alembic downgrade base**: PASS (tables removed; 1 metadata table remains).
- 10,500-row benchmark: PASS (`insert_rate_rows_per_sec: 1090.4`, SQLite 9.62 MB);
  benchmark rows flagged `is_benchmark`/`benchmark_metadata`, cleaned up.
- Backup endpoint `/api/v1/admin/jobs/backup` backed by worker unchanged.
- **BLOCKED**: PostgreSQL + pgvector runtime, SQL migrations execution against
  PostgreSQL, concurrent multi-writer stress, backup restore drill.

## API surface additions
- `GET /api/v1/diagnostics`
- `POST /api/v1/models/{provider_id}/health`
- `GET /api/v1/models/{provider_id}/models`
- `POST /api/v1/agents/pipeline`
- `POST /api/v1/federation/connections/{conn_id}/health`
- `POST /api/v1/workflows/{workflow_id}/request-approval`
- `GET /api/v1/engines` enriched; `GET /api/v1/health` truthful overall
- `McpConnectionCreateRequest` supports `stdio_args` / `stdio_env` (encrypted at rest).
