# Mission 25.12 — Backup & Disaster Recovery

## Implemented SQLite backup/recovery (verified)
`core/intelligence/ops_engines.py::RecoveryIntelligenceEngine`:
- `create_backup(backup_dir=None)` uses SQLite online backup API (`sqlite3.Connection.backup`) — consistent snapshot including WAL contents; runs `PRAGMA integrity_check` and verifies required tables (`tenants`, `users`); returns `created`, `backup_path`, `size_bytes`, `verification`; deletes corrupt output on failure. Default directory from `BACKUP_DIR` (`./backups`).
- `verify_backup(path)` read-only integrity + required-table validation.
- `restore_backup(path, target_path=None, overwrite=False)`:
  - validates source backup integrity/required tables before touching target;
  - rejects source==target; refuses existing isolated target unless `overwrite=True`;
  - isolated target: copies via backup API to temp file then atomic replace;
  - live SQLite target (default): restores through online backup API (works with open connections, avoids Windows lock failure), then re-verifies destination integrity;
  - corrupt/non-SQLite backup rejected without creating/modifying target.
- Worker job `database_backup` and `POST /api/v1/admin/jobs/backup` (admin/operator) create snapshots; compose mounts persistent `backups` volume.

## Restoration drill evidence (isolated, no production data)
`test_backup_restore_integrity_and_isolated_recovery` — **PASS**:
1. Temp SQLite DB initialized with default tenant/project.
2. `create_backup` → `created: true`, `verification.ok: true`.
3. `verify_backup` → ok.
4. `restore_backup(..., target_path=isolated)` → `restored: true`; queried `tenants` row present; `PRAGMA integrity_check` = `ok`.
5. Second restore to existing target without overwrite → `restored: false` (`exists` in reason).
6. Corrupt file restore → `restored: false`; target file not created.
7. Live restore → `restored: true`.
Also existing `test_background_worker_and_backup_restore` passes (backup created, restore returns restored true). Temp backups/DBs were deleted after tests.

## PostgreSQL backup/recovery
- **BLOCKED** — no PostgreSQL/Docker runtime. `create_backup`/`restore_backup` explicitly report unsupported inline and direct operators to `pg_dump`/`pg_restore` (`scripts/backup.sh`, `docs/operations.md`).
- Documented procedure: `pg_dump -Fc` to off-host encrypted storage; restore to a new isolated database first (`createdb nexus_toolx_restore` + `pg_restore --clean --if-exists`), verify data/services, then switch. **Never executed — not claimed as verified.**

## Keys, retention, RPO/RTO
- Encryption keys are separate from backups: `ENCRYPTION_KEY` (and optional previous key) must be stored in a secret manager/offline vault, never inside backup archives. Documented.
- Proposed retention: 7 daily, 4 weekly, 3 monthly (operator policy; no automated retention job implemented).
- Proposed objectives: RPO ≤ 24 h (≤ 1 h requires WAL archiving, not implemented); RTO ≤ 1 h for single-host compose (not measured). These are targets, not measured guarantees.
- Backup integrity: SQLite automated verification done; PostgreSQL `pg_restore` verification not done.

## Status
- SQLite backup + isolated restore drill: **PASS**.
- PostgreSQL backup/restore: **BLOCKED**.
- Off-host/encrypted backup automation, retention enforcement, continuous WAL archiving: **NOT IMPLEMENTED**.
