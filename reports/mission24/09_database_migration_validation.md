# Mission 24.8 — Database & Migration Safety

## Environment
- SQLite (local file; WAL, foreign_keys ON, synchronous NORMAL, busy_timeout 5000 ms) — verified.
- PostgreSQL + pgvector: **BLOCKED** — no PostgreSQL server, Docker, or `psql` in this environment. No PostgreSQL runtime test was performed or claimed.

## Executed migration cycle (isolated temp DB `data/_alembic_m24.db`, deleted after)
Commands:
```bash
export DATABASE_URL=sqlite:///./data/_alembic_m24.db
python -m alembic upgrade head     # 0001_initial_schema
python -m alembic downgrade base
python -m alembic upgrade head
```
Observed output:
- `upgrade head`: 33 tables.
- `downgrade base`: 1 table remains (`alembic_version`).
- second `upgrade head`: 33 tables (upgrade after downgrade succeeds).
- `storage.database.check_db_health()` healthy; `pytest` migration-related tests pass.
- SQL reference files `storage/migrations/sql/001_initial_schema.{up,down}.sql`, `002_pgvector_extension.{up,down}.sql` exist; **not executed against PostgreSQL**.

## Schema consistency and data preservation
- Mission 23–25 changes add **no new ORM columns or tables** (origin_ref stored in existing `compatibility` JSON, proven by ToolProvenance fallback; encryption fields use existing `metadata_json`/`credential_ref`). Therefore Alembic revision `0001_initial_schema` remains schema-complete for ORM.
- 33 tables include tenants, users, projects, registry/tools/versions/provenance, executions, workflows, approvals, MCP connections, memory/versions, knowledge graph, model providers/profiles/usage, audit/security events, jobs, API keys/sessions.
- Multi-tenant relationships use FK `tenant_id` with `ON DELETE CASCADE`/`SET NULL`; `init_db`/Alembic create indexes declared in models (`ix_*`, unique constraints). Verified schema creation succeeds without FK errors under tests.
- No destructive data migration was run against any non-test database.

## Backup / restore verification (SQLite)
`test_backup_restore_integrity_and_isolated_recovery` (PASS):
- Online SQLite backup API creates consistent snapshot (WAL-inclusive) with `PRAGMA integrity_check = ok` and required tables (`tenants`, `users`).
- Isolated restore to new path preserves tenant row and passes integrity check; existing target refuses overwrite unless `overwrite=true`.
- Corrupt/non-SQLite backup is rejected and target file is not created.
- Live restore works while engine connections are open (online backup API, avoids Windows file-lock failure).

## PostgreSQL readiness (not runtime-verified)
- `storage/database.py::normalize_database_url` maps `postgres://` and `postgresql://` to `postgresql+psycopg://` (psycopg 3 installed).
- Engine uses `pool_pre_ping=True`, `pool_size=10`, `max_overflow=20` for non-SQLite.
- `scripts/backup.sh`/`backup.ps1` provide pg_dump guidance; restore procedure documented in `docs/operations.md`.
- PostgreSQL + pgvector migration, index, pgvector extension, concurrency, backup/restore remain **BLOCKED** until a PostgreSQL runtime is available.

## Procedures
Pre-migration: verified backup → `alembic current` → `alembic upgrade head` → `/api/v1/ready` and health check → retain backup. Rollback limitations and restore procedure: `docs/operations.md`. Migration cycle added to CI (`.github/workflows/ci.yml`), not yet run on GitHub.
