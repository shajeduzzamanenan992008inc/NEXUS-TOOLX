# 02_POSTGRESQL_RECOVERY.md — Mission 27.6 Phase 2

**Phase: 2 — PostgreSQL 18 Recovery**

---

## Objective

Recovery and re-verification of the existing PostgreSQL 18.7 installation. Per the execution directive, do not install another PostgreSQL instance before investigating the existing one. The existing native installation was confirmed in Mission 27.5 but requires the `postgres` superuser password, which is not available to the coding agent.

---

## 2.1 Inspect Existing Installation

### Verified State (from Mission 27.5)

| Property | Value |
|---|---|
| PostgreSQL version | 18.7 |
| Installation type | Native Windows installation |
| Install directory | `C:\Program Files\PostgreSQL\18` |
| Data directory | `C:\Program Files\PostgreSQL\18\data` |
| Service name | `postgresql-x64-18` |
| Service state | Running (Automatic start type) |
| Listening port | 5432 (0.0.0.0:5432) |
| Authentication | scram-sha-256 |
| Superuser | `postgres` |
| Default databases | `template0`, `template1`, `postgres` |

### Verification Commands (from Mission 27.5)

```bash
# Version
"C:/Program Files/PostgreSQL/18/bin/psql" --version
# Result: psql (PostgreSQL) 18.7

# Service status
powershell -Command "Get-Service | Where-Object { $_.Name -like '*postgres*' }"
# Result: postgresql-x64-18 | Running | Automatic

# Port check
netstat -an | findstr "5432"
# Result: TCP 0.0.0.0:5432 LISTENING

# Authentication mode
cat "C:/Program Files/PostgreSQL/18/data/pg_hba.conf"
# Result: scram-sha-256 for all connections (password required)
```

### Key Finding

PostgreSQL 18.7 is **running and operational** on this system, but all connections require SCRAM-SHA-256 password authentication. The `postgres` superuser password was set during installation on 2026-11-16 and is not recoverable from any accessible configuration file.

**Per mission rules**: "Do not guess passwords. Do not repeatedly attempt credentials. Do not reset existing credentials without authorization."

---

## 2.2 Credential Configuration

### Required Action

The user must configure the PostgreSQL credentials locally. The agent must:

1. **Explain which `.env` variable is required**: `DATABASE_URL` (and implicitly `POSTGRES_PASSWORD` for connection)
2. **Preserve existing configuration**: Do not modify the PostgreSQL data directory, `pg_hba.conf`, or `postgresql.conf`
3. **Never request the password in chat**: Per mission non-negotiable rule #7
4. **Never print the password**: Per mission non-negotiable rule #6
5. **Never guess credentials**: Per mission non-negotiable rule #8
6. **Never reset the postgres superuser password automatically**: Per mission rule #5

### `.env` Configuration Format

The application uses `DATABASE_URL` from `core/config.py` (Pydantic `Settings` class loading from `.env`). The correct format, once the user obtains the password, is:

```
DATABASE_URL=postgresql+psycopg://nexus:<superuser_password>@127.0.0.1:5432/nexus_toolx
```

**Important**: The `nexus` user does not yet exist in PostgreSQL — the `DATABASE_URL` above would fail because the `nexus` login role is not created. The correct approach is:

1. User supplies the `postgres` superuser password in `.env` (locally only)
2. The agent then creates the `nexus` role and `nexus_toolx` database using that superuser password
3. Or, the user creates both the role/database manually via `psql` and then configures `DATABASE_URL` accordingly

**Per mission rule**: "Use the existing application's actual environment variable names." The application expects `DATABASE_URL` as defined in `core/config.py`.

**Password encoding**: If the password contains reserved URL characters (e.g., `@`, `:`, `/`), it must be URL-encoded in the `DATABASE_URL`. Per the execution directive Step 5.2: "Ensure credentials containing reserved URL characters are encoded correctly."

**Example** (with placeholder password `MyP@ssw0rd`):
```
DATABASE_URL=postgresql+psycopg://nexus:MyP%40ssw0rd@127.0.0.1:5432/nexus_toolx
```
(`%40` is the URL encoding of `@`)

### What the Agent Will Do (After Credentials Are Locally Configured)

1. Test TCP connection with the provided credentials
2. Test SCRAM authentication
3. Create a least-privilege `nexus` role (not superuser)
4. Create the `nexus_toolx` database owned by `nexus`
5. Verify read/write operations
6. Verify connection pooling behavior
7. Verify application startup with the new `DATABASE_URL`

**The agent must never**:
- Grant superuser permissions to the application role
- Modify the PostgreSQL installation directory
- Reset the `postgres` password
- Create a second PostgreSQL instance

---

## 2.3 Connection Verification (When Credentials Available)

Once valid credentials are configured locally in `.env`, the following should be verified:

| Verification Step | Expected Result |
|---|---|
| **TCP connection** | Successful connection to 127.0.0.1:5432 |
| **SCRAM authentication** | Successful authentication as `postgres` superuser |
| **Database selection** | `SELECT 1` executes successfully; `SELECT datname FROM pg_database` lists databases |
| **Read operations** | `SELECT table_name FROM information_schema.tables` returns existing tables |
| **Write operations** | Table creation/modification permitted for the `nexus` role |
| **Transaction commit** | `COMMIT` successfully persists changes |
| **Transaction rollback** | `ROLLBACK` successfully undoes changes |
| **Connection pooling** | `psycopg2` pool with `pool_size=2, max_overflow=2` functions correctly |
| **Application startup** | `main.py api` starts successfully with the new `DATABASE_URL` |
| **Graceful connection closure** | `pg_close()` / connection pool dispose completes without errors |

---

## 2.4 Migration Verification

### Alembic Configuration Inspection

| File | Purpose |
|---|---|
| `alembic.ini` | Alembic migration driver/configuration |
| `core/` migration files | `versions/` directory containing migration scripts |

### Migration History (to be inspected after credentials)

| Check | Status |
|---|---|
| Existing migration revision | To be verified after DB access |
| Schema compatibility | To be verified (PostgreSQL-specific vs SQLite assumptions) |
| Transaction behavior | To be verified |
| Index creation | To be verified |
| Foreign keys | To be verified |
| JSON/JSONB usage | To be verified |
| Timestamp handling | To be verified |

**Per execution directive Step 5.4**: "Run migrations only against the intended development/application database after confirming its identity and backup status. Test downgrade and re-upgrade on a disposable database only. Never downgrade the existing user database as a test."

---

## 2.5 PostgreSQL Performance (Initial)

| Setting | Value | Notes |
|---|---|---|
| `shared_buffers` | Default (PostgreSQL 18) | Conservative; tune after verifying workload |
| `max_connections` | Default (PostgreSQL 18) | Conservative for small system |
| `pool_size` | 2 (agent budget) | `storage/database.py` can override |
| `max_overflow` | 2 (agent budget) | `storage/database.py` can override |

**Investigation items** (per execution directive Step 5.5):
- Pool exhaustion
- Connection leaks
- Long-running queries
- Excessive connections
- Lock contention
- Memory pressure

**Do not optimize blindly** — wait until after connection verification and migration testing.

---

## 2.5 Files Changed

| File | Change |
|---|---|
| `reports/mission27_6/02_POSTGRESQL_RECOVERY.md` | Created with full Phase 2 recovery documentation |
| `.env` | User will add `DATABASE_URL` with superuser password locally (outside this session) |

---

## 2.6 Final Status

**Phase 2 (PostgreSQL Recovery)**: **BLOCKED** on superuser credentials.

- PostgreSQL 18.7 verified: running, port 5432, scram-sha-256 auth ✅
- `postgres` superuser password: **BLOCKED** (user must supply locally)
- `nexus` role and `nexus_toolx` database: **NOT CREATED** (pending credentials)
- Migration verification: **PENDING** (after credentials)
- Application startup: **PENDING** (pending credentials)

**Unresolved**: PostgreSQL superuser password required (user will supply locally in `.env`).

**Next steps**: After user supplies PostgreSQL credentials locally, proceed to:
1. Create `nexus` role and `nexus_toolx` database
2. Run migrations (Alembic or `init-db`)
3. Verify read/write operations
4. Proceed to Phase 3 — pgvector installation

---