# Production Readiness Assessment (Mission 21 §24-H)

## Local development readiness: **READY**
- `main.py init-db` → schema + idempotent seed (10 native tools, 5 provider rows).
- `main.py api` → FastAPI gateway + dashboard (dist served when built).
- `main.py mcp --transport stdio|streamable-http` → official MCP v2 server.
- `main.py integration-audit|health|test` → verification backbone (all PASS here).
- 21 mainline tests PASS. Sandbox + security boundaries verified.

## Integration readiness: **PARTIAL**
Gaps (in priority order, each mapped to a mission phase):
1. **MCP client lifecycle (Phase 21.2):** federation engine is on-demand streamable-http
   only. Missing: stdio client support, connection pooling, background health checks,
   reconnect with bounded backoff, `list_changed` capability handling, pagination.
2. **Agent → capability → tool execution (Phase 21.4/§8):** specialists are
   deterministic; not yet driven by the model router or registry-selected tools.
3. **Model provider contract width (Phase 21.3):** no streaming, no embeddings, no
   capability-discovery call, no per-connection lifecycle. Fallbacks only where the
   alternative supports the task (router honors `only_configured`).
4. **Multi-MCP-server live verification (Test B):** blocked by absence of live external
   servers in this environment.
5. **Real provider execution (Test C):** blocked by absent API credentials.
6. **Typed event bus (§12):** absent; audit rows only.
7. **Legacy ecosystem B integration decision:** the OMEGA NEXUS PRIME layer
   (`core/gemini.py`, `core/llm_client.py`, `core/mcp_manager.py`, 100+ `actions/*`) is
   orphaned by design. Mission rules forbid silent replacement; it requires an explicit
   decision: retire, keep parallel, or selectively re-wire (see §25-I).

## Staging readiness: **NOT YET**
- In-memory rate limiter is per-process → staging with multiple API workers needs a
  shared (Redis) limiter. `REDIS_URL` support exists in `storage/cache.py` (unverified at scale).
- `core/config.py` production-safety validator warns on weak JWT secret, SQLite, missing
  encryption key, and sandbox network egress. Staging must set all four.
- Migration path: single Alembic version (`0001`); repeat-migration + rollback not yet
  exercised (see database section below).

## Production readiness: **NOT YET**
- **Database:** PostgreSQL + pgvector capability is configured but unverified at runtime
  (SQLite-only here). Mission §15 rule honored: no production claim from SQLite-only testing.
- **Sandbox:** subprocess boundary, not kernel isolation → multi-tenant production needs
  OS-level isolation.
- **Secrets:** Fernet at rest, redacted in logs — but `ENCRYPTION_KEY` default is empty;
  production must set it (validator warns).
- **Observability:** correlation IDs + structured logs exist; OTel exporter endpoint is
  unconfigured. No SLO metrics beyond `UsageMetric` rows.

## Database state (mission §15)
- Empty-DB init: PASS (`init_db` + seed in every test run, isolated fixture).
- Existing-DB upgrade: PASS (idempotent seed verified across repeated CLI runs).
- Migration rollback / concurrent access / transaction failure recovery: NOT YET EXERCISED.
- Backup: `scripts/backup.sh|ps1` + `/api/v1/admin/jobs/backup` (worker-backed) exist.

## Prioritized next steps (mission §25-J)
1. Phase 21.2 — MCP client lifecycle (stdio client, pooling, health loop, backoff, list_changed).
2. Phase 21.4 — model-driven specialist agents (router + registry capability injection, budgets unchanged).
3. Phase 21.3 — widen provider contract (stream, embed, capability discovery, close) without replacing adapters.
4. Provide credentials / live MCP servers → unblock Tests B, C, G live-failure paths.
5. PostgreSQL + pgvector staging instance → migration + vector-search verification.
6. Event bus (§12) — typed lifecycle events on the existing audit foundation.
7. Decide legacy ecosystem B (retire / parallel / re-wire) — explicit user decision required.
