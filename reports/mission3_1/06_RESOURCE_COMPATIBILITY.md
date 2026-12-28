# Mission 3.1 — 06 Resource and Environment Compatibility

All numbers below are measured on this machine or quoted from the Mission 2 measurement report; none are estimates.

## 1. Host environment (measured)

| Item | Value |
|---|---|
| OS | Windows 10 (10.0.19045), x64 |
| CPU | Intel64 Family 6 Model 69, 4 logical CPUs |
| RAM | 4,028 MB total (~378 MB available while the full pytest suite was running) |
| Python | 3.12.16 (venv `.venv`) |
| Node / npm | v26.13.0 / 11.20.0 (CI uses Node 22) |
| Docker | Not installed |
| Key packages | fastapi 0.168.5, SQLAlchemy 2.1.10, mcp 2.4.1, alembic 1.20.1, pydantic 2.14.4, cryptography 50.0.0, pytest 9.2.0, ruff 0.17.8 |

This matches the historical target class (Windows 10 x64, 4 GB RAM; CPU here is a 4-logical-core Intel, not the exact i3-4010U model).

## 2. Measured resource use (this mission)

Measurement script: temporary probe using `psutil` process-tree RSS; API started with `python main.py api --host 127.0.0.1 --port 8137` against a fresh temporary SQLite DB; dashboard built with `npm run build`.

| Operation | Wall time | Peak RSS (process tree) |
|---|---|---|
| Full pytest suite (89 tests, sequential) | 365.77 s (6 min 05 s) | not sampled (peak RAM was tight but completed on 4 GB host with ~378 MB free at start) |
| API server: process start → `/api/v1/ready` 200 (includes `init_db`, native tool + provider seeding, uvicorn start) | 9.71 s | 131.2 MB |
| `GET /api/v1/health` after ready | 11.4 ms | (same process) |
| Dashboard `npm run build` (`tsc -b && vite build`) — measurement run | 26.39 s | 322.8 MB |
| Dashboard `npm run build` — warm run earlier in mission | 11.26 s | not sampled |
| 10,500-record registry benchmark (SQLite) | insert 9.16 s; pagination 333.6 ms; category filter 18.5 ms; keyword search 312.7 ms; aggregation 489.7 ms | DB size 10.62 MB |

### Mission 2 installer measurements (previously measured; not re-run here)

From `reports/mission2/07_resource_measurements.md` / `docs/install.md` (script `scripts/measure_installer_resources.py`):

| Operation | Peak RSS (process tree) | Wall time |
|---|---|---|
| `status --json` | 40.8 MB | 2.50 s (first run) |
| `setup --dry-run --json` | 40.5 MB | 1.47 s |
| `setup --yes --skip-verify --json` | 40.6 MB | 1.61 s |
| `uninstall --yes --purge --json` | 40.5 MB | 1.54 s |
| `doctor --json` (includes bridge handshake) | 201.6 MB | 11.11 s |
| Bridge over stdio (idle after startup) | 111.9 MB | 4.41 s CPU during startup |

These are historical measurements from Mission 2, not re-verified in this mission.

## 3. Lightweight-operation requirements

| Requirement | Finding | Status |
|---|---|---|
| No mandatory Docker or WSL | Local operation uses `main.py api` / `mcp` / installer with SQLite; Docker is optional production packaging; WSL never used | PASS |
| No local heavyweight AI model | No model download; provider calls go to external APIs or deterministic fallback; bridge does not load models | PASS |
| Heavy verification / multi-provider workloads cloud-side | Provider calls are external HTTPS; tool verification runs static analysis + bounded 15 s / 256 MB sandbox; tool-intelligence rate limiter + generation limits exist | PASS (architecture) |
| Sequential tests, limited workers | `pytest` runs sequentially (no xdist); CI runs `pytest -v` | PASS |
| Measured, not estimated | Measurements above | PASS |
| 4 GB RAM compatibility | Full suite, API (131 MB) and dashboard build (323 MB) fit on 4 GB host; peak concurrency during pytest + shell remained within limits | PASS with caution: avoid running dashboard build and full pytest at the same time on 4 GB |
| Node 22 in CI vs Node 26 local | Build/lint pass on Node 26; Node 22 CI not re-run | PARTIAL (not verified on CI Node) |

## 4. Disk / artifact notes

- `dashboard/node_modules` is present locally and gitignored. `dashboard/dist` rebuilt (gitignored).
- Data directory contains 5 local SQLite DBs totaling ~3.1 MB (one stale main DB, four test/migration artifacts). Test DBs are not used by pytest (tests use temp directories).
- `npm ci --dry-run` reported 1 package with an install script not yet covered by allowScripts (`esbuild@0.25.12 postinstall`) — informational npm warning; build worked.
