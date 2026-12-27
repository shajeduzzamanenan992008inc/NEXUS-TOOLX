# Resource Budget — Mission 27.5

**Objective:** Conservative resource budget for this 4 GB RAM Windows 10 system (only 364 MB available). Priorities: 1) Windows stability, 2) NEXUS TOOLX application, 3) PostgreSQL, 4) Redis, 5) Background workers, 6) Dashboard development.

---

## Measured Baseline (Step 7 of Execution Directive)

| Measurement | Value |
|---|---|
| Total physical memory | 4,028 MB (4.00 GiB) |
| Available physical memory | 364 MB (0.38 GiB) — measured via Win32_OperatingSystem |
| Virtual memory max | 13,138 MB (5,121 MB available) |
| Disk C: free | ~50 GB |
| Disk D: free | ~63 GB |
| Python baseline RSS (venv) | 14.2 MB |
| Running system processes | ~50 svchost/explorer/shell processes, memory compression active |
| Chrome | ~300 MB RSS (user's browser session) |

**Current free memory: only 364 MB** — severe constraint for any service installation.

---

## Service Allocation Budget

| Service | Priority | Max Memory | Rationale |
|---|---|---|---|
| Windows OS + system processes | 1 | ~300 MB | Cannot reduce without breaking OS |
| NEXUS TOOLX application (API/worker) | 2 | ~300 MB | Primary application; bounded by config limits (sandbox memory 256 MB, tool verification memory 256 MB, etc.) |
| PostgreSQL 18 (native) | 3 | ~200 MB | Already installed and running; tune via `shared_buffers=64MB`, max connections low |
| Redis | 4 | **NOT INSTALLED** | Installation blocked; memory fallback used instead |
| Background workers | 5 | ≤100 MB each | Single worker initially; bounded by Python baseline 14 MB + queue |
| Dashboard dev | 6 | N/A (build artifacts) | Avoid running npm build concurrently with services |

**Hard rule:** Only one service is run at a time where possible. If PostgreSQL is running, the application must operate in development mode with SQLite or memory cache — see Phase 2/4 blockers.

---

## Applied Resource Limits in Code/Configuration

| Control | Location | Value | Effect |
|---|---|---|---|
| Sandbox memory limit | `core/config.py` `sandbox_memory_mb` | 256 MB | Subprocess sandbox peak memory cap |
| Sandbox timeout | `sandbox_timeout_seconds` | 15 s | Timeout enforcement |
| Sandbox CPU | `sandbox_cpu_seconds` | 10 s | CPU seconds cap |
| Sandbox network | `sandbox_allow_network` | false | Network disabled by default |
| DB pool (PostgreSQL) | `storage/database.py` | pool_size=10, max_overflow=20 | Constrained for small systems; reduce to pool_size=2, max_overflow=1 if needed |
| DB pool (SQLite) | default | SQLAlchemy default | Single-connection (check_same_thread=False) |
| Cache TTL | `storage/cache.py` `set()` default | 300 s | Memory cache entries expire |
| Tool limits | `core/config.py` tool_max_* | 25 MB upload, 2000 zip entries, 50 MB uncompressed | Prevents unbounded tool storage |

---

## Resource Budget Summary

| Tier | Service | Memory Allowed | Status |
|---|---|---|---|
| 1 | OS baseline | ~300 MB | Fixed |
| 2 | Application (dev mode) | ~300 MB | Active in dev with SQLite/memory cache |
| 3 | PostgreSQL | ~200 MB (when credentials available) | Installed; not yet connected (credentials pending) |
| 4 | Redis | N/A (blocked) | Use memory fallback in dev |
| 5 | Worker | ≤100 MB | Single worker; process-local queue |
| 6 | Dashboard | build-only | Not run concurrently |

**Total available for services: ~364 MB.** The budget reserves ~300 MB for the application and ~200 MB for PostgreSQL. PostgreSQL running concurrently with the application would require trade-off; per directive, only one service initially.

---

## Verification Evidence

- `Win32_OperatingSystem` showed 0.38 GB free physical memory.
- Python baseline measured 14.2 MB RSS.
- Memory-cache fallback verified: `CacheBackend('')` → `Backend: memory`, `Health: {'status': 'healthy', 'backend': 'memory', 'distributed': False}`.

---

## Related Reports

- `phase_01_docker.md` — Docker blocked
- `phase_02_postgresql.md` — PostgreSQL credentials pending
- `phase_04_redis.md` — Redis blocked, memory fallback used