# Mission 25.9 — Storage & File Management

## Storage inventory (actual code inspection)
| Data type | Location | Persistence | Controls |
|---|---|---|---|
| Tenants, users, tools, executions, workflows, memory, MCP connections, audit, jobs | SQL database (`DATABASE_URL`; SQLite file or PostgreSQL) | SQLite file on disk; compose uses PostgreSQL volume `pgdata` | Tenant-scoped queries/FKs, RBAC, schema validation; backups via `RecoveryIntelligenceEngine`/`pg_dump` |
| Encrypted credentials & stdio env | DB JSON/credential columns | Same DB | Fernet encryption (`ENCRYPTION_KEY`, rotation via previous key); never serialized |
| Sandbox working files | `SANDBOX_WORK_DIR` (default `./data/sandbox`; Docker `/app/data/sandbox`) | Temporary; compose uses tmpfs `tmpfs: /app/data/sandbox` (ephemeral by design) | Timeout/memory/CPU limits; network disabled by default/required false in production |
| Backups | `BACKUP_DIR` (default `./backups`; compose named volume `backups:/app/backups`) | Persistent volume on host | SQLite online backup + integrity check; off-host copy operator responsibility |
| Dashboard static assets | `dashboard/dist` built into image / repository build output | Baked into image; republished on release | Served read-only by FastAPI; path traversal guard `Path.is_relative_to`; CSP headers |
| Logs | stderr (structured JSON) | Container/host logging driver; no file writes by app | Redaction of sensitive keys; correlation IDs |
| User uploads | **No upload API/feature exists** in mainline API/dashboard | N/A | N/A |

## Verification
- **No user file upload feature** found in mainline (`api/app.py`, `dashboard/src`); therefore upload MIME/size validation, upload authorization, private-file serving, upload retention are **NOT APPLICABLE** to the current product scope. If uploads are added later, they need validation, limits, tenant authorization, private storage, and retention/backup design.
- SPA static serving: files only served if `target.is_file()` and `target.is_relative_to(dist_dir)`; `/api/...` unknown paths return 404 JSON; docs paths return 404 when disabled. Path traversal via sibling prefix fixed (Mission 24). No private files are served publicly; only built frontend assets.
- Tenant isolation on DB files/records verified by tests (memory, federation, workflows, approvals).
- Docker runtime: `/app` owned by non-root `nexus`; `api` root FS read-only with tmpfs for `/tmp` and sandbox; `/app/backups` volume writable for backup jobs.
- Backup restore drill in isolated path verified (SQLite) — see `12_backup_and_recovery.md`.

## Retention / deletion
- Database records support deletion endpoints (memory soft/hard delete tested); tenant cascade FKs exist.
- No automated retention policy for backups, audit events, or execution history is implemented (operator policy proposed in `docs/operations.md`: 7 daily / 4 weekly / 3 monthly). This is a gap for production operations.
- No object storage integration; not needed for current feature set.

## Status
**PASS for current storage surfaces** (DB, backups, sandbox, static assets, path/traversal isolation); **NOT APPLICABLE** for user uploads; retention automation **NOT IMPLEMENTED** (documented).
