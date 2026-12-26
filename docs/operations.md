# NEXUS TOOLX — Operations, Monitoring, Backup & Rollback

## 1. Health and monitoring

| Signal | Endpoint / source | Meaning |
|---|---|---|
| Liveness / overall health | `GET /api/v1/health` | DB + cache status, emergency stop, active executions, process memory/CPU. HTTP 200 even when degraded; inspect `status`. |
| Readiness | `GET /api/v1/ready` | HTTP 200 only when database connectivity is healthy; HTTP 503 otherwise. Used by Docker/Render/load balancers. |
| Version/provenance | `GET /api/v1/version` | `version`, `build_id`, `git_commit`, `environment`. |
| Component diagnostics | `GET /api/v1/diagnostics` (auth) | Database, cache backend, MCP probe/connections, providers, executable tools, agents, workflows, jobs, security, warnings. |
| Engine runtime | `GET /api/v1/engines` | 30 engines with declared vs runtime-loaded status. |
| Tenant performance | `GET /api/v1/overview`, `/analytics`, `/admin/jobs` | Latency percentiles, error rate, execution counts, job states. |
| Logs | container stderr | Structured JSON with `correlation_id`; sensitive keys are redacted (`password`, `token`, `secret`, `authorization`, `credential`, `encryption_key`). |

Container health checks use `/api/v1/ready`. Docker's `HEALTHCHECK` and the
compose health check run every 15–30 s with 5 s timeout and 3–5 retries.

### Metrics and alerts (recommended external monitoring)

The platform does not ship a Prometheus exporter or external pager integration.
Use an uptime monitor that checks:

1. `GET /api/v1/ready` — alert **critical** if non-200 for 2 minutes.
2. `/api/v1/health` `status` — alert **high** if `unavailable` or `degraded` for 5 minutes.
3. `/api/v1/diagnostics` warnings — alert **medium** if new persistent warnings
   (e.g. cache `memory_fallback`, unreachable MCP servers, provider failures).
4. `/api/v1/overview` `performance.error_rate` — alert **medium** if > 5% over 15 min.
5. `/api/v1/admin/jobs` — alert **medium** if failed jobs increase or queue backlog persists.
6. Host metrics — CPU, memory, disk usage, PostgreSQL connections, Redis memory.

Alert messages must include only service name, endpoint, status, and correlation
IDs. Never include tokens, prompts, credentials, or user data.

### Operational severity and incident response

| Severity | Example | Action |
|---|---|---|
| SEV1 Critical | API unreachable, DB down, data loss risk | Activate incident owner; check `/ready`, DB, reverse proxy, container logs; restore from backup if needed; notify owner. |
| SEV2 High | Provider/MCP failures, workflow failures, auth failures spike | Inspect diagnostics/security events; disable failing provider/MCP connection; rotate credentials if suspected. |
| SEV3 Medium | Degraded cache fallback, single job failure, elevated error rate | Investigate within business hours; fix configuration/retry. |
| SEV4 Low | Cosmetic dashboard warning, informational audit event | Track in backlog. |

Standard first steps: capture container logs with correlation IDs, check
`docker compose ps`, `curl /api/v1/ready`, check DB health, check recent audit and
security events via `/api/v1/audit` and `/api/v1/security/posture`.

## 2. Backup strategy

### SQLite (development / small deployments)

- Built-in: `RecoveryIntelligenceEngine.create_backup()` uses SQLite's online
  backup API (WAL-consistent), runs integrity checks, and validates required
  tables. Endpoint: `POST /api/v1/admin/jobs/backup` (admin/operator).
- Worker job: `enqueue_job(..., "database_backup")` writes snapshots to
  `BACKUP_DIR` (default `./backups`; compose mounts a persistent `backups` volume).
- Keep database backups and the SQLite WAL/SHM files out of public paths.

### PostgreSQL (production)

- Use `scripts/backup.sh` (`pg_dump`) with `pg_dump` run from a host/container
  that has the client tools. Compose does not include `pg_dump` in the runtime
  image; run it from a `postgres`/backup container or the host.
- Example: `docker compose exec -T postgres pg_dump -U nexus -d nexus_toolx -Fc > backups/nexus_$(date -u +%Y%m%dT%H%M%SZ).dump`
- Store backups off-host (object storage or another server) with encryption at
  rest. **Keep encryption keys (`ENCRYPTION_KEY`) separate from backups** — a
  backup plus key in the same place defeats credential isolation.

### Retention and objectives (proposed; must be agreed by owner)

- Retention: 7 daily, 4 weekly, 3 monthly snapshots.
- RPO (recovery point objective): ≤ 24 h for standard deployments; ≤ 1 h if
  continuous WAL archiving is configured (not implemented in this mission).
- RTO (recovery time objective): ≤ 1 h for single-host compose deployment;
  measured restore drill required before claiming it.

## 3. Recovery procedure (restore drill verified for SQLite)

**Never restore over production data without authorization.** First restore to
an isolated path and validate.

SQLite:

```bash
python - <<'PY'
from core.intelligence.ops_engines import RecoveryIntelligenceEngine
rec = RecoveryIntelligenceEngine()
print(rec.verify_backup("./backups/<snapshot>.db"))
print(rec.restore_backup("./backups/<snapshot>.db", target_path="/tmp/restore_drill.db"))
PY
# verify integrity and row counts on /tmp/restore_drill.db before any live restore
```

The verification is automated in `tests/test_mission24_security_and_release.py`
(`test_backup_restore_integrity_and_isolated_recovery`): create backup → verify →
restore to isolated path → query tenant row + `PRAGMA integrity_check` → corrupt
backup rejected without creating target.

PostgreSQL restore (isolated database first):

```bash
docker compose exec -T postgres createdb -U nexus nexus_toolx_restore
docker compose exec -T postgres pg_restore -U nexus -d nexus_toolx_restore --clean --if-exists < backups/<snapshot>.dump
# verify data/services against the isolated DB before switching
```

**PostgreSQL backup/restore was NOT executed here (no Docker/PostgreSQL runtime)
and remains BLOCKED.**

## 4. Migration procedure (zero/low data loss)

1. Take a verified backup (SQLite snapshot or `pg_dump`).
2. Record current revision: `python -m alembic current`.
3. Apply: `python -m alembic upgrade head` (use `docker compose run --rm api python -m alembic upgrade head`).
4. Verify connectivity and schema: `GET /api/v1/ready`, check `/api/v1/health`,
   run a read-only API check and `pytest` is not needed in production.
5. Keep the backup until post-deployment verification passes.

Verified cycles locally on isolated SQLite DB: `upgrade head` (33 tables) →
`downgrade base` (tables removed; 1 metadata table remains) → `upgrade head`.
PostgreSQL migration execution remains **BLOCKED** (no PG runtime).

## 5. Rollback runbook

**Application rollback does not automatically reverse database migrations.**

1. **Decide:** if the new release fails health checks or produces critical errors,
   stop rollout (load balancer/reverse proxy stops routing new traffic if
   multi-instance; single host: go to step 2).
2. **Preserve evidence:** copy container logs and `GET /api/v1/version` output.
3. **Application rollback:**
   - Image deploy: `export IMAGE_TAG=<previous-immutable-tag>` then
     `docker compose pull api worker && docker compose up -d --no-build api worker`.
   - Compose build deploy: check out the previous release tag and rebuild, or
     retag the previous image as `latest`.
4. **Database compatibility check:**
   - If the new release added a backward-compatible migration (expand-only),
     old application code can usually run; verify `GET /api/v1/ready` and key flows.
   - If schema changes are not backward-compatible, restore the pre-migration
     backup to a **new** database, verify it, then switch `DATABASE_URL` (or
     restore in place during an approved maintenance window). Note: `alembic
     downgrade` exists for the single initial revision but destructive rollback
     of future migrations must not be assumed.
5. **Background jobs:** stop the new worker before rollback
   (`docker compose stop worker`), roll back API/worker together, then start;
   jobs left `running` by the crashed worker must be reviewed/reset to `queued`
   only after verifying idempotency (no automatic requeue of running jobs).
6. **Sessions:** JWTs remain valid only while `JWT_SECRET` is unchanged; if secret
   rotation caused failures, restore the previous secret and re-issue keys.
   MCP connections with credentials encrypted under a changed `ENCRYPTION_KEY`
   need `ENCRYPTION_KEY_PREVIOUS` set to the old key or credential re-registration.
7. **Verify:** `GET /api/v1/ready` 200, `GET /api/v1/version` previous version,
   login, diagnostics healthy/degraded as expected, run smoke test.
8. **Communicate** incident/rollback summary to the owner.

## 6. Key rotation

1. Generate new `ENCRYPTION_KEY`.
2. Set `ENCRYPTION_KEY=<new>` and `ENCRYPTION_KEY_PREVIOUS=<old>` and restart.
3. Re-register/re-save external MCP credentials and `stdio_env` values so they are
   encrypted with the new key (verified behavior: old ciphertext decrypts via
   previous key; new encryption uses current key).
4. Remove `ENCRYPTION_KEY_PREVIOUS` after all old ciphertext is replaced.
   Removing it early makes old ciphertext undecryptable (safe failure, no data leak).
