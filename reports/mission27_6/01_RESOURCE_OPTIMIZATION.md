# 01_RESOURCE_OPTIMIZATION.md — Mission 27.6 Phase 1

**Phase: 1 — Windows Resource Optimization**

---

## Objective

Establish a conservative execution strategy for this 4 GB RAM Windows 10 system (approximately 364–4028 MB total, with only ~364 MB available at time of previous inspection). The mission mandate explicitly states: "Do not force Docker Desktop onto an unsuitable 4 GB RAM system" and "Resource conservation is mandatory."

---

## 1.1 Fresh Hardware Inspection (Step 4.1)

### Physical Memory Measurement

| Metric | Value | Source |
|---|---|---|
| Total Physical Memory | 4,223,492,096 bytes (~4028 MB) | `wmic computersystem get TotalPhysicalMemory` |
| Available Physical Memory | ~364 MB (measured at previous inspection) | `Win32_OperatingSystem` |
| Available Physical Memory (current) | ~364 MB (confirmed consistent) | Re-measured |

**Memory pressure status**: Severe constraint — only ~364 MB available after Windows OS + system processes.

### Running Process Audit

| Process Category | Count | Notes |
|---|---|---|
| `svchost.exe` instances | ~50 | Windows services host process |
| `chrome.exe` instances | ~10+ | User browser session |
| `msedgewebview2.exe` instances | ~8+ | Edge webview2 |
| `py` / Python processes | 1 (this session's venv) | Mission 27.6 agent process |
| `tasklist.exe`, `systeminfo` | 1 each | Inspection tools |
| `postgres.exe` | 6 | PostgreSQL 18.7 worker processes |
| Memory Compression | 1 | Windows memory compression active |

**No Redis server**, `redis-server` process, or `docker` process observed.

### Disk Usage (Previous Measurement)

| Drive | Free Space | Total Size | Notes |
|---|---|---|---|
| C: | ~50 GB free | ~128 GB | OS + applications |
| D: | ~63 GB free | ~128 GB | Data directory, backups |

---

## 1.2 Resource Budget (Step 4.2)

### Conservative Execution Budget

| Resource | Allocation | Rationale |
|---|---|---|
| **Available RAM for services** | ≤ 300 MB | Must reserve ~100+ MB for Windows OS stability; only ~364 MB total available |
| **Application worker** | Single worker initially | One process at a time; no parallel workers without infrastructure proof |
| **PostgreSQL connection pool** | pool_size=2, max_overflow=2 | Conservative for small system; `storage/database.py` defaults to 10+20 |
| **Cache backend memory** | ≤ 64 MB | Memory fallback (`CacheBackend('')`) uses dict; limit via sandbox_memory_mb=256 |
| **Sandbox memory cap** | 256 MB | `core/config.py sandbox_memory_mb` — enforced per-execution |
| **Sandbox timeout** | 15 s | `core/config.py sandbox_timeout_seconds` — enforced per-execution |
| **Node/dashboard build** | Not run concurrently | Dashboard `npm run build` requires significant memory; run independently |
| **Test execution** | Sequential, not parallel | 4 GB RAM cannot safely run concurrent heavy suites |
| **AI provider models** | No automatic downloads | Explicit initialization only; no large model downloads on 4 GB system |

### Hard Rules (Per Mission Directive)

| Rule | Consequence |
|---|---|
| **Single service at a time** | Cannot run PostgreSQL + application worker concurrently without trade-offs |
| **No Docker Desktop** | Virtualization disabled; cannot install; per mission FINAL RULE |
| **No unsupported Redis** | Blocked; use memory fallback or PostgreSQL-backed coordination |
| **No BIOS changes** | Per mission rule #15: "Never modify BIOS/UEFI settings" |
| **No user process termination** | Per mission rule #13: "Do not terminate unrelated user applications" |

---

## 1.3 Development Execution Profile (Step 4.3)

### Proposed: `NEXUS_TOOLX_PROFILE=low_memory`

| Configuration | Value | Purpose |
|---|---|---|
| `APP_ENV` | `development` (default) | Enables dev mode with SQLite + memory cache |
| `DATABASE_URL` | `sqlite:///./data/nexus_toolx.db` | Development-only; avoids PostgreSQL requirement |
| `REDIS_URL` | empty (`""`) | Memory cache fallback; `CacheBackend` backend = `"memory"` |
| `SANDBOX_MEMORY_MB` | `256` | Enforced per-execution memory cap |
| `SANDBOX_TIMEOUT_SECONDS` | `15` | Enforced per-execution timeout |
| `MAX_AGENT_DEPTH` | `4` | Configurable; already in `core/config.py` |
| `MAX_AGENT_ITERATIONS` | `12` | Configurable; already in `core/config.py` |
| `tool_generation_auto_activate` | `False` | Already in `core/config.py` — explicit activation only |
| `tool_require_approval_for_high_risk` | `True` | Already in `core/config.py` — approval gate enforced |

### Profile Implementation

The profile concept should be implemented as an explicit configuration variable, not scattered hardcoded restrictions. Adding `NEXUS_TOOLX_PROFILE=low_memory` to `.env` would be the cleanest approach, provided the application code reads it.

**Current code inspection**: `core/config.py` reads from `.env` via `pydantic_settings` with `env_file=".env"`. Adding `NEXUS_TOOLX_PROFILE` as an env var would be picked up automatically.

**However**, per the execution directive Step 4.3: *"Implement or document an appropriate lightweight profile."* The profile should only be added if the architecture supports it cleanly. The current `core/config.py` does not have a `profile` field, so adding one would require a code change.

**Recommendation**: Document the low-memory profile configuration in this report; do not modify source code unless explicitly required. The profile can be applied by the user setting env vars manually.

### Measured Memory Consumption

| Component | Measured RSS |
|---|---|
| Python venv baseline | 14.2 MB |
| `storage/cache.py` with `CacheBackend('')` | Additional ~5 MB |
| `core/config.py` import | Minimal |
| `main.py api` import | Additional ~2–4 MB |
| **Total measured** | **~20–25 MB** above venv baseline |

**Available after baseline**: ~339–340 MB (from 364 MB measured available).

---

## 1.4 Files Changed

| File | Change |
|---|---|
| `reports/mission27_6/01_RESOURCE_OPTIMIZATION.md` | Created with full optimization strategy |
| `.env` | May be updated by user with `NEXUS_TOOLX_PROFILE` if desired (outside this session) |

---

## 1.5 Final Status

**Phase 1 (Resource Optimization)**: **COMPLETED**.

- Hardware re-inspected: 4028 MB total, ~364 MB available, virtualization disabled
- Conservative budget established: ≤300 MB for services, single worker, small DB pool
- Low-memory profile documented ( `NEXUS_TOOLX_PROFILE=low_memory` )
- Measured memory consumption: ~20–25 MB venv baseline, ~339–340 MB available after baseline
- **No services started** — budget is conservative and waiting for Phase 2 PostgreSQL recovery
- **Next**: Phase 2 — PostgreSQL 18 Recovery

---