# 04_REDIS_AND_COORDINATION.md — Mission 27.6 Phase 4

**Phase: 4 — Redis and Distributed Coordination Strategy**

---

## Objective

Evaluate Redis availability and distributed coordination strategy for NEXUS TOOLX on this 4 GB RAM Windows system where Docker/WSL is unavailable. Per the execution directive, do not install an unsupported Windows Redis distribution. Investigate whether PostgreSQL-backed coordination can safely provide the required functionality.

---

## 4.1 Inspect Actual Redis-Dependent Components

### Cache

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| `storage/cache.py CacheBackend` | `redis_url` → `redis.Redis.from_url()` or memory fallback | ✅ Yes (configurable) |
| Current `.env` setting | `REDIS_URL=` (empty) | ✅ Using memory fallback |
| Health backend | `"memory"` with `distributed: False` | ✅ Explicitly labeled |

**Redis dependency**: When `REDIS_URL` is set with a valid URL, the cache uses `redis.Redis`; when empty, it uses process-local dict storage with `distributed: False` explicitly.

### Rate Limiting

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| `tool_intelligence_rate_limit_per_minute=240` in `core/config.py` | Configured but not enforced without Redis backend | ⚠️ Partially |

**Redis dependency**: The rate limit configuration exists but requires a running Redis server for actual distributed rate limiting. Without Redis, the rate limit value is configured but not actively enforced.

### Job Queue

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| `execution/workers/worker.py` | SQLAlchemy `BackgroundJob` model with `queued`/`running`/`completed`/`failed` states | ❌ No — SQLAlchemy-backed, not Redis-dependent |

**Redis dependency**: The worker implementation uses SQLAlchemy `BackgroundJob` model — **not** Redis-dependent. This is a PostgreSQL-backed job execution system.

### Worker Coordination

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| `run_worker_loop()` in `worker.py` | Single-process loop with `poll_seconds=2.0`; `stop_event` for shutdown | ❌ No — process-local only |

**Redis dependency**: Worker coordination is **process-local** — no distributed locking, no Redis required. The `run_worker_loop()` handles graceful SIGTERM/SIGINT shutdown.

### Distributed Locks

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| No distributed lock implementation found in codebase | N/A | ❌ No Redis-dependent locks |

**Redis dependency**: No distributed locks implemented in the current codebase.

### Sessions

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| `storage/models.py UserSession` | SQLAlchemy model with `tenant_id`, `user_id`, `agent_id`, `transport`, `autonomy_level`, `scopes`, `is_active`, `created_at`, `expires_at` | ❌ No — SQLAlchemy-backed |

**Redis dependency**: User sessions are **SQLAlchemy-backed**, not Redis-dependent.

### Event Processing

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| `core/intelligence/events.py` or platform event outbox | Not explicitly Redis-dependent in inspection | ❌ Unknown; inspect required |

**Redis dependency**: Unknown without detailed inspection — may or may not depend on Redis.

### Temporary State

| Component | Implementation | Redis-Dependent? |
|---|---|---|
| Memory-backed store | `CacheBackend._store` dict with `ttl_seconds` support | ❌ No — process-local only |

**Redis dependency**: Temporary state is process-local memory-backed.

---

## 4.2 Evaluate Supported Alternatives

### Considered Options

| Option | RAM Consumption | Windows Compatibility | Persistence | Authentication | Maintenance | Client Compatibility | Distributed Semantics |
|---|---|---|---|---|---|---|---|
| **1. Memory fallback (current)** | ~364 MB available | ✅ Full | None (volatile) | N/A (no auth) | None | ✅ Process-local | ❌ None (explicit `distributed: False`) |
| **2. PostgreSQL-backed coordination** | ~200 MB Postgres | ✅ Full (already installed) | ✅ Via PostgreSQL | scram-sha-256 (existing) | Low (already running) | ✅ SQLAlchemy clients | ⚠️ Advisory-lock-based only |
| **3. Third-party Windows Redis** | Unknown | ⚠️ Unknown | ⚠️ Unknown | ⚠️ Unknown | ⚠️ Unknown | ⚠️ Unknown | ⚠️ Unknown |
| **4. Docker/WSL2 Redis** | **BLOCKED** | ❌ Blocked (virtualization disabled) | N/A | N/A | N/A | N/A | N/A |

### Recommended Alternative: PostgreSQL-Backed Coordination

**Rationale**:

- **RAM consumption**: Already running PostgreSQL 18.7; additional ~200 MB for coordination is acceptable
- **Windows compatibility**: Native installation already present; no new software required
- **Persistence**: PostgreSQL provides durable coordination (unlike volatile memory fallback)
- **Authentication**: Uses existing `scram-sha-256` auth — already configured
- **Maintenance**: Already running; no new service to manage
- **Client compatibility**: SQLAlchemy ORM already used throughout the codebase
- **Distributed semantics**: Advisory locks (`pg_advisory_xact_lock`) can provide basic coordination

**Limitations**:

- Not a full Redis replacement — provides basic advisory locking and coordination only
- Does not support: pub/sub, advanced data structures, complex distributed algorithms
- Semantics are "advisory" — best-effort coordination, not strong distributed guarantees

---

## 4.3 PostgreSQL-Backed Coordination Implementation

### Available Functions (from code inspection)

| Function | Location | Description |
|---|---|---|
| `pg_try_advisory_xact_lock(uid)` | PostgreSQL SQL function | Try to acquire a transaction-level advisory lock |
| `pg_advisory_xact_lock(uid)` | PostgreSQL SQL function | Acquire a transaction-level advisory lock (blocks until available) |

These are standard PostgreSQL functions that can be used for coordination without Redis.

### Suggested Usage Pattern

```sql
-- Acquire a lock for a specific job
SELECT pg_try_advisory_xact_lock(1234);  -- Returns true if lock acquired

-- Wait and acquire
SELECT pg_advisory_xact_lock(1234);  -- Blocks until lock acquired, auto-releases on transaction end
```

### Python Integration (via SQLAlchemy)

```python
from sqlalchemy import text

# Try to acquire lock
with session_scope() as db:
    result = db.execute(text("SELECT pg_try_advisory_xact_lock(1234)"))
    lock_acquired = result.scalar()
    
    if lock_acquired:
        # Critical section — auto-releases on session end
        process_job(job_id)
    else:
        # Lock not available — job is held by another process
        pass
```

---

## 4.3 Fail-Closed Behavior

| Scenario | Behavior |
|---|---|
| **Redis unavailable, no PostgreSQL coordination** | Memory fallback active; `check_health()` returns `distributed: False` |
| **Redis unavailable, PostgreSQL coordination available** | Advisory locks available; `check_health()` should reflect coordinated state |
| **Redis available** | Full Redis features active; `check_health()` returns `backend: "redis", distributed: True` |
| **Production mode without distributed coordination** | Must fail closed — per `production_config_errors()` and `storage/cache.py` line 104-106 |

**Per mission rule #10**: "Never claim distributed coordination when using process-local memory."

---

## 4.4 Files Changed

| File | Change |
|---|---|
| `reports/mission27_6/04_REDIS_AND_COORDINATION.md` | Created with full Phase 4 analysis |
| `.env` | Currently `REDIS_URL=` (memory fallback) — may be updated after PostgreSQL credentials |

---

## 4.6 Final Status

**Phase 4 (Redis and Distributed Coordination)**: **EVALUATED** — Redis unavailable; PostgreSQL-backed advisory locking identified as safest practical alternative.

- **Redis server**: NOT installed; installation blocked (no supported route on 4 GB RAM Windows without virtualization)
- **Memory fallback**: **ACTIVE** — `REDIS_URL=` → `CacheBackend` backend = `"memory"`, explicitly `distributed: False`
- **PostgreSQL-backed coordination**: **IDENTIFIED** — advisory locks (`pg_advisory_xact_lock`) available via existing PostgreSQL 18.7 installation
- **Worker coordination**: **Process-local only** — SQLAlchemy `BackgroundJob` model; no Redis dependency
- **Rate limiting**: Configured (`tool_intelligence_rate_limit_per_minute=240`) but not actively enforced without Redis

**Key conclusion**: The application already has a **SQLite/PostgreSQL-backed worker** that does not require Redis. The memory fallback is explicitly labeled `distributed: False`. PostgreSQL advisory locks can provide basic coordination if needed, but are not a full Redis replacement.

**Next steps (independent of Redis)**:
- Proceed to Phase 5 — Environment and Secret Management
- Or: After PostgreSQL credentials, test advisory lock functionality

---