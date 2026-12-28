# Mission 3.1 — 05 Full Test Results

## 1. Final full-suite run (after all fixes)

Command: `.venv/Scripts/python.exe -m pytest -v --junitxml=junit_final2.xml` (from repository root, Windows 10, Python 3.12.16).

| Metric | Value |
|---|---|
| Discovered tests | 89 |
| Passed | **89** |
| Failed | 0 |
| Skipped | 0 |
| Errors | 0 |
| Runtime | 365.77 s (pytest XML: 366.04 s) |
| Exit code | 0 |
| Coverage | Not configured (no `pytest-cov` in `requirements-dev.txt` / `pyproject.toml`) |
| Test files | 13 Python files under `tests/test_*.py` |

### Tests per file

| Test file | Tests |
|---|---|
| `tests/test_api_and_security.py` | 4 |
| `tests/test_engines_unit.py` | 8 |
| `tests/test_integration_audit.py` | 4 |
| `tests/test_mcp_and_sandbox.py` | 3 |
| `tests/test_mission23_mcp_client.py` | 3 |
| `tests/test_mission23_platform.py` | 6 |
| `tests/test_mission23_provider_runtime.py` | 2 |
| `tests/test_mission24_mcp_http.py` | 2 |
| `tests/test_mission24_security_and_release.py` | 10 |
| `tests/test_mission26_tool_storage.py` | 19 |
| `tests/test_mission2_installer.py` | 19 |
| `tests/test_registry_structure.py` | 7 (one new in this mission) |
| `tests/test_scale_and_recovery.py` | 2 |

### Run history in this mission

1. **Baseline (before changes):** `88 passed in 362.19s` — exit 0.
2. **After execution-gate + audit/jobs enforcement (before test fixture update):** `1 failed, 88 passed in 334.91s` — the new Global/Temporary execution gate correctly blocked the legacy approval test's Global-scoped UNTRUSTED tool. The test fixture was adapted to use a tenant-private tool (assertions unchanged); the new invariant is covered by a separate new test.
3. **After fixture adaptation:** `tests/test_mission24_security_and_release.py` → `10 passed`; final full suite → **89 passed**.

## 2. Other test/check commands executed

| Command | Result |
|---|---|
| `pytest tests/test_registry_structure.py -q` | 7 passed |
| `pytest tests/test_mission24_security_and_release.py -q` | 10 passed |
| Ruff on the CI path list | `All checks passed!` (exit 0) |
| Ruff on changed Python files | exit 0 |
| Alembic upgrade → health → downgrade → upgrade → health (isolated SQLite) | exit 0; `{'status': 'healthy', 'dialect': 'sqlite'}` |
| Fresh migrated schema vs ORM metadata | Missing tables: none; missing columns: none; 52 ORM tables + `alembic_version` |
| `main.py integration-audit --json` | overall `PASS`; checks modules/config/registry/providers/mcp_server/agents/api = PASS; exit 0 |
| `main.py integration-test --json` | overall `PASS`; auth_jwt, mcp_e2e_discover_and_execute, secure_execution_governance, memory_roundtrip, multi_agent_collaboration, security_isolation = PASS; real_provider_e2e = BLOCKED (no provider credentials); exit 0 |
| `main.py benchmark --count 10500` | 10,500 rows inserted in 9,158.69 ms (1,146.5 rows/s); pagination 333.59 ms; category filter 18.52 ms; keyword search 312.67 ms; aggregation 489.69 ms; DB 10.62 MB; exit 0 |
| Dashboard `npm ci --dry-run` | exit 0 (lockfile consistent) |
| Dashboard `npm run lint` | exit 0 |
| Dashboard `npm run build` | exit 0 (tsc + vite) |
| Runtime probes (isolated DB) | Temporary/Quarantine/ineligible-Global execution → 403 after fix; eligible Global native tool executes cross-tenant (200); registry pause/resume/verify/publish/quarantine/release flows verified |

## 3. Test categories present

- `security`: auth, tenant isolation, approval enforcement, execution gate, quarantine/revocation invariants.
- `integration`: API workflows, registry transitions, MCP round trips, tool storage, integration audit.
- `mcp`: MCP protocol client/server, HTTP transport.
- `load`: 10,500-record registry benchmark (run as separate CLI command in CI; `test_scale_and_recovery.py` covers scale/recovery).
- Unit engine tests.

## 4. Not tested / not covered (do not mark PASS)

- **Browser/UI**: no Playwright/Cypress or browser session; dashboard never rendered in this audit. Only TypeScript compile, ESLint, production build, and API-path static checks.
- **Frontend test suite**: `tests/acceptance/*`, `tests/boundary/*`, `tests/conformance/*`, `tests/evaluation/*`, `tests/process-global/*` TypeScript tests exist in the repository but `pyproject.toml` excludes those directories from pytest (`norecursedirs`) and no JS test script is configured in `dashboard/package.json` or CI. They were **not executed**.
- **Docker container build/smoke**: Docker is not installed on this machine. Dockerfile fix inspected statically; CI `container` job not run.
- **GitHub Actions remote CI**: blocked by billing/spending limit; latest run failed at checkout.
- **Live AI providers**: OpenAI/Anthropic/Gemini keys absent; provider orchestration tested only with deterministic fallback and a mock provider.
- **Real AI desktop/editor clients** (Claude Desktop, Cursor, VS Code, etc.): installer config generation tested; actual clients not launched.
- **Hosted cloud/TLS/MCP gateway auth**: not present in this environment.
- **Real GitHub network calls** from tool storage/GitHub sync: only mocked transports tested.
- **macOS/Linux runtime paths**: installer paths implemented; only Windows tested.
- **Local `data/nexus_toolx.db`**: stale schema; not used by test suite (tests use isolated temp DBs).
