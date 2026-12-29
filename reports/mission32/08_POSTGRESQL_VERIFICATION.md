# Mission 32.1 — 08 PostgreSQL Verification

## Result

**BLOCKED.** No PostgreSQL server or client is installed on this host and `NEXUS_TEST_POSTGRES_URL` is unset. The four PostgreSQL integration tests are collected and skipped with an explicit BLOCKED reason. SQLite behavior is not reported as PostgreSQL verification.

## Test execution evidence

`tests/test_mission32_postgresql_integration.py` contains **4 test functions**. All four were collected and skipped in the final targeted run (`scratchpad/m321_targeted_final.log`):

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
=========================== short test summary info ============================
SKIPPED [1] tests\test_mission32_postgresql_integration.py:157: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:195: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:278: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:360: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
EXIT:0
```

The final full suite also recorded the same four skips (236 items = 232 passed + 4 skipped, exit 0). The four skipped tests cover:

1. `test_pg_migration_upgrade_head_downgrade_and_reupgrade` — real Alembic upgrade to head, downgrade, and re-upgrade;
2. `test_pg_registry_transactions_rollback_uniqueness_and_persistence` — registry transactions, rollback, uniqueness constraints, persistence; duplicate registration now asserts the service's `ConflictError` with an `already exists` message (not a broad `Exception`);
3. `test_pg_concurrent_ingestion_is_idempotent_and_constrained` — concurrent ingestion idempotency and database constraints;
4. `test_pg_connection_handling_and_recovery_after_failed_transaction` — connection handling and recovery after a failed transaction.

The test harness creates a unique throw-away database per test from `NEXUS_TEST_POSTGRES_URL`, runs real migrations/transactions, and drops the database afterwards. The savepoint/concurrency fixes in `engines/mission30/ingestion.py` are code-inspected and covered by SQLite tests, but the PostgreSQL execution of those paths was not run.

## Environment evidence

`psql`, `pg_ctl`, and `postgres` are MISSING (`Get-Command`). `NEXUS_TEST_POSTGRES_URL` is unset. No database migration or transaction was exercised against PostgreSQL.

SQLite migration/transaction behavior is exercised by the existing SQLite test suite (see `04_FULL_REGRESSION.md`), but is separately classified and is not a substitute for the skipped PostgreSQL checks. To clear this blocker, provide a real disposable PostgreSQL database URL in `NEXUS_TEST_POSTGRES_URL` and run:

```bash
.venv/Scripts/python.exe -m pytest tests/test_mission32_postgresql_integration.py -q -rs
```
