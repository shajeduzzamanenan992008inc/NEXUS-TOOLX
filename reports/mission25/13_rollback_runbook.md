# Mission 25.13 — Rollback Runbook

**Verification status: documented procedure; NOT executed against a real deployment (staging/production unavailable).** Do not claim zero downtime or zero data loss; no such evidence exists.

## Core principle
Application rollback does **not** automatically reverse database migrations. Backward-compatible (expand-only) migrations allow old app code to run; incompatible changes require restoring the pre-migration backup or a forward fix.

## Pre-conditions before every deploy
- Previous immutable image tag/digest recorded (e.g. `sha-<commit>` / previous release tag); release artifacts retained in registry.
- Pre-migration backup completed and verified (`create_backup` integrity check or `pg_dump -Fc` + off-host copy).
- Current DB revision recorded (`python -m alembic current`).
- `.env` / secrets version noted; do not change `JWT_SECRET`/`ENCRYPTION_KEY` during rollback unless required (`ENCRYPTION_KEY_PREVIOUS` supports rotation).
- Previous release's compatibility notes/CHANGELOG available.

## Step-by-step rollback
1. **Stop rollout / declare incident**: if error rate/health check fails, halt further deployment; log incident start time and `/api/v1/version` output; preserve logs (container logs, `GET /health`, `/diagnostics` snapshot).
2. **Stop routing new traffic** (multi-instance proxy/load balancer) or accept short restart window for single-host compose.
3. **Worker stop**: `docker compose stop worker` to prevent new jobs under incompatible code. Jobs left `running` by a stopped worker must be reviewed; do **not** blind-requeue if side effects are not idempotent.
4. **Application rollback**:
   - Image-based: `cd <deploy dir> && export IMAGE_TAG=<previous_tag> && docker compose pull api worker && docker compose up -d --no-build api worker`.
   - Or check out previous release tag and rebuild (`docker compose up -d --build`).
   - Roll back API and worker together so they share expected schema/contracts.
5. **Database compatibility check**:
   - Run `GET /api/v1/ready`; verify previous version in `/api/v1/version`; run read-only smoke (login, diagnostics, one workflow).
   - If the new schema is backward-compatible: keep DB as is; old code should operate; monitor errors.
   - If not compatible: restore pre-migration backup. Preferred zero-overwrite path: restore into a **new** database (PostgreSQL `createdb nexus_toolx_rollback && pg_restore ...`; SQLite `restore_backup(..., target_path=...)` verify), verify integrity/data, then switch `DATABASE_URL` and restart API/worker. In-place restore only during an approved maintenance window after verified backup; for SQLite use `restore_backup(backup_path)` (online API after worker/API stop or isolated switch).
   - Note: Alembic `downgrade` exists for `0001_initial_schema` and was verified on SQLite, but destructive downgrade of future migrations must not be assumed safe.
6. **Sessions/keys**: if `JWT_SECRET` changed with the release, restoring old app with new secret invalidates old tokens → users re-login; restore previous JWT secret if required. If `ENCRYPTION_KEY` changed, set `ENCRYPTION_KEY_PREVIOUS=<old>` so old ciphertext decrypts, then re-save credentials under current key.
7. **Worker restart**: start worker after API is healthy; check `/admin/jobs` for failed/running jobs; resolve per idempotency.
8. **Verify**: `/api/v1/ready` 200, `/api/v1/version` expected, `/health` status acceptable, diagnostics warnings understood, login and one governed tool execution succeed, logs have no secret leakage.
9. **Communicate** rollback summary and keep previous deployment artifacts until incident closed.

## Verification of this runbook
- SQLite backup/restore/isolated drill verified (see `12_backup_and_recovery.md`).
- Application/image rollback commands are documented but not executed (no Docker/staging).
- PostgreSQL restore path not executed (no PostgreSQL).
- Session/key behavior understood from code; `ENCRYPTION_KEY_PREVIOUS` rotation verified by unit test; JWT invalidation behavior follows from HS256 secret (not separately tested in rollback scenario).

## Status
**PARTIAL** — documented runbook + verified SQLite backup restore; **rollback execution and PostgreSQL rollback NOT TESTED / BLOCKED**.
