# Phase 2 — PostgreSQL Provisioning

**Objective:** Provision PostgreSQL as the production database for NEXUS TOOLX and verify application connectivity.

---

## Initial State

- PostgreSQL 18.7 is **already installed natively** at `C:\Program Files\PostgreSQL\18`
- Data directory: `C:\Program Files/PostgreSQL/18/data`
- Port: `5432` (listening on `0.0.0.0:5432`)
- Authentication: `scram-sha-256` (password required for both local and TCP connections)
- Service: `postgresql-x64-18` (Running, StartType: Automatic)
- Docker: **NOT used** (unsuitable on this 4 GB RAM system per phase_01_docker.md)
- No `.env` file exists yet (only `.env.example`)

---

## Files Inspected

| File | Purpose |
|---|---|
| `storage/database.py` | SQLAlchemy engine factory; `normalize_database_url()` maps `postgres://` → `postgresql+psycopg://`; pool settings (size 10, overflow 20) for non-SQLite |
| `storage/models.py` | ORM models including `Tenant`, `User`, `ToolRegistryRecord`, `BackgroundJob`, `AuditEvent`, etc. |
| `core/config.py` | `production_config_errors()` blocks startup if DATABASE_URL uses SQLite or REDIS_URL missing |
| `docker-compose.yml` | References `pgvector/pgvector:pg16` for production Docker route (not used here) |
| `.env.example` | Database section documents `postgresql+psycopg://nexus:change_me@127.0.0.1:5432/nexus_toolx` as production example |

---

## Files Changed

| File | Change |
|---|---|
| `.env` | Created untracked local file (never committed) with placeholder DATABASE_URL/REDIS_URL. **User must paste PostgreSQL credentials here** — see note below. |

---

## Commands Executed

```bash
# Confirmed PostgreSQL 18 native installation
"C:/Program Files/PostgreSQL/18/bin/psql" --version
# psql (PostgreSQL) 18.7

# Confirmed service running
powershell -Command "Get-Service | Where-Object { $_.Name -like '*postgres*' } | Format-List Name, Status, StartType"
# postgresql-x64-18 | Running | Automatic

# Attempted TCP + socket connections via psql and Python psycopg2
# All failed: fe_sendauth: no password supplied (SCRAM-SHA-256 auth)

# Confirmed pg_hba.conf uses scram-sha-256 for all connections
cat "C:/Program Files/PostgreSQL/18/data/pg_hba.conf"
```

---

## Credentials Required

The PostgreSQL `postgres` superuser password was set during installation on **2026-11-16** and is not recoverable from any accessible config file (.pgpass not found; pgAdmin stored credentials not found). Per mission rules:

- **Never guess passwords**
- **Never repeatedly attempt credentials**
- **Never reset existing credentials without authorization**

**Resolution path (approved by user via "Set password locally"):** The user will create `.env` locally with the actual `DATABASE_URL` and `POSTGRES_PASSWORD` values. The `.env` file must **never** be committed or printed in reports. I will not request the password in chat.

**Required `.env` entries (user-supplied):**

```
DATABASE_URL=postgresql+psycopg://nexus:<password>@127.0.0.1:5432/nexus_toolx
POSTGRES_PASSWORD=<superuser password>
```

---

## Phase 2 Plan (Pending PG Credentials)

Once credentials are available in `.env`:

1. Connect to PostgreSQL as `postgres` superuser
2. Create `nexus_toolx` database
3. Create `nexus` application user with least-privilege access
4. Run migrations (Alembic) or `init-db` to seed schema
5. Verify: `SELECT 1`, read/write operations, connection pool, migration upgrade
6. Document connection pooling config: pool_size=10, max_overflow=20

---

## Docker vs Native Decision

| Factor | Docker (pgvector/pg16) | Native PostgreSQL 18 |
|---|---|---|
| Virtualization | Disabled in BIOS → **Blocked** | Already installed |
| RAM overhead | ~1–2 GB VM baseline → **Too much for 4 GB RAM** | Native process |
| Status | NOT used | IN USE |

---

## Final Status

**Phase 2:** **BLOCKED** on PostgreSQL superuser credentials.

- PostgreSQL 18.7 installed and running (verified)
- Application connectivity: **not yet verified** (authentication required)
- Database `nexus_toolx`: **not yet created**
- Application user `nexus`: **not yet created**
- Migrations: **not yet run**

**Unresolved issues:**
- PostgreSQL superuser password required (user will supply in `.env` locally)
- pgvector extension compatibility with PostgreSQL 18 must be verified

**Next independent steps:**
- Phase 3: pgvector provisioning check (post-credentials)
- Phase 4: Redis installation on Windows (proceed independently)
- Phase 5: `.env` configuration scaffold
- Source-code optimization (resource limits) can proceed without DB access

---

## Related Reports

- `phase_01_docker.md` — Docker blocked; native path selected
- `RESOURCE_BUDGET.md` — conservative memory/connection budget
- `BLOCKERS.md` — PostgreSQL credentials listed as blocker