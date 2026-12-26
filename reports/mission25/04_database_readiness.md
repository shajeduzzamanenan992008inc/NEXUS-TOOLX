# Mission 25.3 — Production Database Readiness

## Implemented / verified
- **URL normalization**: `storage/database.py::normalize_database_url` maps `postgres://` and `postgresql://` to `postgresql+psycopg://` (psycopg 3 installed in pinned requirements). Directly fixes Render/Railway-style URLs; verified by unit test in `test_release_endpoints_headers_and_url_normalization`.
- **Connection pooling**: non-SQLite engines use `pool_pre_ping=True`, `pool_size=10`, `max_overflow=20`; `session_scope`/`get_db` commit on success, rollback on error, close always; `dispose_db()` cleans up on shutdown/tests.
- **SQLite behavior**: `foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`; parallel workflow steps use independent sessions.
- **Migrations**: Alembic revision `0001_initial_schema` — isolated SQLite cycle verified: upgrade head → 33 tables; downgrade base → 1 table (`alembic_version`); upgrade head → 33 tables. CI workflow now runs this cycle. No Mission 23–25 schema changes added (origin_ref in compatibility JSON; encryption metadata in existing JSON/credential columns), so ORM/schema consistency maintained.
- **Tenant relationships / indexes**: 33 tables with tenant FKs and declared indexes/unique constraints created by metadata/Alembic; multi-tenant isolation tests pass. Index validation on PostgreSQL not run.
- **Health checks**: `check_db_health` executes `SELECT 1`; `/api/v1/ready` returns 200 only when healthy, 503 otherwise; `/health` reports database status/dialect.
- **Backup/restore**: SQLite online backup API (WAL-consistent), integrity check + required tables validation; restore supports isolated target and refuses accidental overwrite; corrupt backup rejected; live restore tested while connections open. PostgreSQL guidance in `scripts/backup.sh` (`pg_dump`) and `docs/operations.md`.
- **Encryption-related fields**: `McpConnection.credential_ref` and `metadata_json.env` encrypted with Fernet; rotation via `ENCRYPTION_KEY_PREVIOUS` tested.
- **Transaction safety**: session context managers rollback on exceptions; workflow parallel level commits pending parent writes before thread sessions; SQLite busy timeout; no destructive migration run on live/production data.

## Not verified / blocked
- **PostgreSQL + pgvector runtime**: no PostgreSQL server, `psql`, `pg_dump`, or Docker available → connection, Alembic migrations, SQL reference migrations (`storage/migrations/sql/*`), pgvector extension, pool behavior under concurrency, and `pg_restore`/backup drill are **BLOCKED**. Not claimed as tested.
- Real production-sized datasets and multi-writer concurrency not tested; SQLite is not claimed equivalent to PostgreSQL for production.
- Backup encryption-at-rest and off-host storage not implemented in code (operator/object-storage responsibility).

## Safe migration procedure
1. Verified backup (SQLite snapshot via `RecoveryIntelligenceEngine.create_backup` or PostgreSQL `pg_dump -Fc`).
2. Record `alembic current`.
3. `alembic upgrade head` (compose: `docker compose run --rm api python -m alembic upgrade head`).
4. Verify `GET /api/v1/ready`, `/health`, diagnostics, and a read-only workflow; keep backup until verification passes.
5. Rollback: application rollback does not auto-reverse schema; see `docs/operations.md` §5 and `reports/mission25/13_rollback_runbook.md`.

## Status
**PARTIAL** — SQLite/migration cycle/backup/restore and URL/pool configuration verified; PostgreSQL/pgvector runtime **BLOCKED**.
