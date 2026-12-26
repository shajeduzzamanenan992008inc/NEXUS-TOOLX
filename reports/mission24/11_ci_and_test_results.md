# Mission 24.10 — CI & Reproducibility

## Test environment
Windows workstation, Git Bash, `.venv/Scripts/python.exe` 3.12.16, Node 26.13.0, npm 11.20.0, SQLite test DB per test (`tests/conftest.py`), no external network/provider credentials, no Docker, no PostgreSQL, no Redis.

## Actual commands and results (2026-12-26)

| Check | Command | Result |
|---|---|---|
| Backend tests | `.venv/Scripts/python.exe -m pytest -q` | **44 passed, 0 failed** in 132.09 s (first full run); final re-run after SPA route fix: **44 passed, exit 0** (`/tmp/final_pytest.log`) |
| Backend lint | `.venv/Scripts/python.exe -m ruff check <mainline paths incl. core/version.py, tests/test_*.py>` | **All checks passed!** |
| Frontend build/type-check | `cd dashboard && npm run build` | **PASS** (tsc -b + vite build, 11.90 s) |
| Frontend lint | `cd dashboard && npm run lint` | **PASS** (eslint, exit 0) |
| Frontend unit tests | (no test script in `dashboard/package.json`) | **NOT AVAILABLE** |
| Migration cycle | Alembic upgrade → downgrade → upgrade on isolated SQLite | **PASS** (33 → 1 → 33 tables) |
| Integration audit | `python main.py integration-audit` | **PASS** (modules, config, registry, providers, mcp_server, agents, api) |
| Integration test | `python main.py integration-test` | **PASS overall**; mandatory stages PASS; `real_provider_e2e` **BLOCKED** (no credentials) |
| Registry benchmark | `python main.py benchmark --count 10500` | **PASS** (10,500 rows, 1,499.7 rows/s, 9.64 MB SQLite) |
| YAML validity | PyYAML `safe_load` on CI/release/deploy workflows, `docker-compose.yml`, `render.yaml` | **PASS** (all parse; note YAML 1.1 parses key `on` as boolean — GitHub uses YAML 1.2; structural check only) |
| Container build | `docker build` (CI job) | **BLOCKED** — Docker not installed locally; GitHub Actions not run (no push) |
| Dependency vulnerability scan (pip-audit) | not installed/wired | **NOT TESTED** |
| Browser workflow test | Local Chromium against real API | **PASS** — see `10_dashboard_validation.md` |

### Test breakdown (44 total)
- Existing mainline 21: `test_api_and_security.py`, `test_engines_unit.py`, `test_integration_audit.py`, `test_mcp_and_sandbox.py`, `test_scale_and_recovery.py`.
- Mission 23 new 11: provider runtime (2, mock-labeled), real stdio MCP client/federation (3), platform integration (6).
- Mission 24 new 12: `test_mission24_security_and_release.py` (10) + `test_mission24_mcp_http.py` (2, real local Streamable HTTP MCP server).

### Test ownership classification
- **Project-owned mainline tests:** all 44 under `tests/test_*.py`; collected by `pytest` via `pyproject.toml` (`python_files = ["test_*.py"]`, `norecursedirs` excludes foreign suites).
- **Vendored/foreign upstream tests:** REA TypeScript tests under `tests/{boundary,composition,conformance,acceptance,...}` and foreign Python `*_test.py` are excluded from mainline pytest/lint; untouched.
- **External integration tests needing services:** real provider e2e (BLOCKED), PostgreSQL/pgvector (BLOCKED), Redis (BLOCKED), third-party MCP servers (BLOCKED), Claude/Cursor/VS Code apps (BLOCKED).
- **Optional infrastructure tests:** Docker container smoke (CI job, not run locally).

## CI workflow inspection (`.github/workflows/ci.yml`)
Jobs:
1. `backend`: checkout, Python 3.12, install `requirements-dev.txt`, scoped ruff lint, `pytest -v`, Alembic upgrade→downgrade→upgrade cycle, `main.py integration-audit`, `main.py integration-test`, 10,500-record benchmark.
2. `dashboard`: Node 22, `npm ci`, `npm run build`, `npm run lint`.
3. `container` (needs backend+dashboard): `docker build -t nexus-toolx:ci .`, run container with `APP_ENV=production`, randomized `JWT_SECRET`/`ENCRYPTION_KEY`, `ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`, SQLite test DB, poll `/api/v1/ready`, fetch `/api/v1/version`, collect logs on failure, always remove container.

Additional workflows prepared:
- `.github/workflows/release-image.yml`: builds/pushes `ghcr.io/<repo>:<tag>` and `sha-<commit>` on `v*` tags or manual dispatch with provenance + SBOM.
- `.github/workflows/deploy.yml`: manual, environment-approval-gated SSH deploy of an immutable tag with `/api/v1/ready` verification. **Prepared only; never executed.**

Reproducibility: requirements are pinned (`requirements.txt` exact versions); Node deps pinned via `dashboard/package-lock.json` (`npm ci`). CI lint scope matches the local command. CI does **not** include vendored ecosystems.
GitHub Actions actual execution: **NOT TESTED** (no commit/push/PR authorized). Workflow YAML was syntax-parsed locally only.

## Honest gaps
- Container job and deploy workflow are unverified in a Docker/GitHub environment.
- No frontend tests and no automated dependency-vulnerability scan.
- CI runs integration-test which reports `real_provider_e2e` BLOCKED but exits 0 because required stages pass; this is visible in logs, not hidden.
