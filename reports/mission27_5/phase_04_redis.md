# Phase 4 — Redis Provisioning (Windows, 4 GB RAM Constrained)

**Objective:** Install and configure Redis as the distributed coordination service for NEXUS TOOLX, or document the appropriate fallback path when installation is not viable on the target hardware.

---

## 4.1 Discovery

| Property | Status |
|---|---|
| Redis server availability | **Not installed** — no `redis-server` executable found in PATH |
| Redis client (`redis-py`) | Available via `redis==6.4.0` in `requirements.txt` |
| Windows package managers | Chocolatey requires admin elevation (failed); winget available but not yet used |
| Memurai / other Redis-compatible Windows builds | Not found in `C:\Program Files` |
| Existing cache fallback | `storage/cache.py` supports process-local memory fallback with explicit "distributed: false" flag |
| Port 6379 | No listener detected via `netstat` |
| PostgreSQL | Native 18.7 running on port 5432 (verified) |

**Conclusion:** Redis is **not installed** and cannot be readily installed on this 4 GB RAM Windows system without administrator privileges (Chocolatey) or virtualization (Docker/WSL). Per the execution directive: *"On Windows, use an officially supported Linux/WSL2 or Docker-based route where appropriate. Do not assume unsupported native Windows Redis installations are production suitable."* None of these routes are currently viable on this system.

---

## 4.2 Alternative Paths Considered

| Path | Outcome |
|---|---|
| **Chocolatey `choco install redis`** | Requires admin elevation; failed with "not running from elevated command shell" |
| **Docker Redis container** | Docker Desktop blocked (virtualization disabled in firmware; 4 GB RAM, only 364 MB available) |
| **WSL2 + Redis** | Requires Docker Desktop + WSL2 — both blocked (same reasons as Docker) |
| **Native Windows Redis binaries** | Official Microsoft Redis builds are preview/experimental; Memurai not found via chocolatey; unsupported route per directive |
| **Memurai** | Not found in chocolatey community repo |
| **Build from source** | Would require build tools (cmake, gcc) not present; excessive RAM/time overhead for 4 GB system |

---

## 4.3 Memory-Fallback Strategy (Accepted Path)

Per `storage/cache.py` and the execution directive, the application supports an explicit process-local memory backend when Redis is unavailable:

| Configuration | Effect |
|---|---|
| `REDIS_URL` empty in `.env` | `CacheBackend._backend_name = "memory"` |
| `REDIS_URL` set to `redis://localhost:6379/0` | `CacheBackend._backend_name = "redis"`; requires running Redis server |
| `CacheBackend.check_health()` | Returns `{"status": "healthy", "backend": "memory", "distributed": False}` when Redis unavailable |
| **Production safety rule** | `production_config_errors()` blocks startup if `REDIS_URL` missing **only in production mode**; development mode allows empty `REDIS_URL` with explicit warning |

**Development-mode operation with memory cache is explicitly supported.** The application will start and function with `REDIS_URL=` (empty), provided `APP_ENV` is not `production`.

**Redis-distributed features that degrade to process-local when Redis unavailable:**

- Cache `get()` / `set()` — hits `self._store` dict (process-local, not distributed)
- Queue `enqueue()` / `dequeue()` — hits `self._queues` dict (process-local)
- `check_health()` — reports `backend: "memory"` with `distributed: False`
- Distributed locks, rate limiting, job coordination — all process-local

**Explicit directive from `storage/cache.py` line 104-106:**
> "Production multi-worker operation must fail closed when Redis is unavailable; never silently substitute process-local memory as 'healthy'."

The `check_health()` method returns `distributed: False` to make this visible.

---

## 4.4 Resource Budget Impact (Step 3 of Execution Directive)

With Redis unavailable via installation:

| Resource | Allocation |
|---|---|
| Redis memory | N/A (not running) |
| Connection pool | Not applicable; memory cache uses dict with `tool_max_*` limits from config |
| Cache TTL | Configurable via `set(key, value, ttl_seconds=300)` default; memory-backed entries auto-expire |
| Worker coordination | Process-local only; no distributed locking or rate limiting |
| Multi-worker job coordination | Single-process only; see Phase 7 workers for discussion |

---

## 4.5 Files Changed

| File | Change |
|---|---|
| `.env` | Created untracked local file; `REDIS_URL=` (empty) for development-mode memory fallback. **Never commit**. |
| `RESOURCE_BUDGET.md` | Reference: Redis-memory budget deferred; memory-cache limits use config `tool_max_*` values. |

---

## 4.6 Commands Executed

```bash
# Redis not found
where redis-server 2>&1 || echo "redis-server not in PATH"
netstat -an | findstr "6379" 2>&1 || echo "Port 6379 not listening"

# Chocolatey attempt (failed)
choco install redis -y --force 2>&1 | head -20 || echo "Chocolatey install blocked"

# Download attempt (various URLs)
# (failed — Redis Windows binaries not readily available without admin)

# Confirmed memory fallback code path
python -c "from storage.cache import CacheBackend, get_cache; cb = get_cache(); print(f'Backend: {cb.backend_name}'); print(f'Health: {cb.check_health()}')" 2>&1
```

---

## 4.7 Final Status

**Phase 4:** Redis **BLOCKED** on this system — native installation not viable (4 GB RAM, virtualization disabled, no admin privileges for package manager).

- **Redis server:** NOT installed; NOT running; installation blocked per constraints
- **Redis client library:** Available (`redis==6.4.0`); functional with `redis://` URL when server is running
- **Memory fallback:** **ACTIVE** — `REDIS_URL=` (empty) → process-local cache backend, explicitly `distributed: False`
- **Development-mode operation:** Supported with `APP_ENV=development` (default) and `REDIS_URL=` in `.env`
- **Production requirement:** `REDIS_URL` must be set per `production_config_errors()` in `core/config.py`

**Unresolved issues:**
- Redis installation blocked until infrastructure changes (virtualization enabled, admin privileges, or Docker Desktop feasible)
- Memory-fallback mode is functional and explicitly labeled — no false "distributed healthy" claims

**Next independent steps (can proceed without Redis):**
- Phase 3: pgvector provisioning check (post-PostgreSQL credentials)
- Phase 5: `.env` configuration scaffold (DATABASE_URL placeholder; REDIS_URL empty OK for dev)
- Phase 6: Application resource optimization review (proceed with 364 MB available, document memory limits)
- Phase 7-16: Remaining infrastructure and integration reports

**Final note per execution directive:** *"Do not claim distributed coordination when using process-local memory."* The memory-backend mode is explicitly `distributed: False` via `check_health()`. No false success indicators will be reported.