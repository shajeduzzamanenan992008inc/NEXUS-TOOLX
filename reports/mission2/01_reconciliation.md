# Mission 2 — 01 Pre-Implementation Reconciliation

Date: 2026-12-27
Repository: `D:\FTP\NEXUS-TOOLX`, branch `mission-27-4`, base commit `d6d9ddd`.

## 1. Audit report used

The Mission 1 forensic audit report is `reports/mission27_7/00_PHASE_0_AUDIT_REPORT.md`
(Mission 27.7 Phase 0, dated 2026-12-26). No other Mission 1 report exists in
`reports/`. The findings below were checked directly against the code.

## 2. Verified findings

| Audit finding | Verification | Result |
|---|---|---|
| No `npx nexus-toolx` command or npm package | `find . -maxdepth 2 -name package.json` returns only `dashboard/package.json`. `npm view nexus-toolx version` returns `E404 Not found`. | CONFIRMED |
| No working installer command | Working tree had an uncommitted `main.py` `_cmd_setup` stub. It printed "Installation Complete" but `cli()` never called it, and it changed no files. | CONFIRMED (stub removed) |
| CLI entry point is `main.py` (`nexus-toolx = main:cli` in `pyproject.toml`) | Checked `pyproject.toml` and `main.py`. | CONFIRMED |
| MCP server is the official MCP SDK v2 server | `integrations/mcp_server.py` uses `mcp.server.mcpserver.MCPServer` (`mcp==2.4.1`) over `stdio` and `streamable-http`, with 9 tools and 2 resources. | CONFIRMED |
| Auth and cloud APIs exist | `api/app.py` exposes `/api/v1/auth/register`, `/auth/login`, `/auth/me`, `/auth/api-keys` (create/list), plus tools, federation and health routes. `api/deps.py` accepts Bearer JWT or `X-API-Key`. | CONFIRMED |
| No API key revocation endpoint | `api/app.py` had create/list only. | CONFIRMED (revocation added) |
| Reusable CLI/config utilities | `core/config.py` (`Settings`), `core/version.py`, `core/logging_utils.py`, `execution/permissions/auth.py`, `execution/permissions/rbac.py`. | CONFIRMED |
| Target machine: 4 GB RAM Windows | `psutil.virtual_memory().total` = 4028 MB, 4 logical CPUs, `win32`, Python 3.12.16. | CONFIRMED |
| Docker, hosted cloud, production secrets unavailable | Checked earlier reports and current environment. | CONFIRMED |
| No installer test coverage | `tests/` had no installer, agent detection, backup, rollback or CLI tests. | CONFIRMED |

## 3. Audit statements that were inaccurate

| Audit statement | Actual state |
|---|---|
| "Python tested: 3.15.2" | The project virtualenv is Python 3.12.16 (`pyproject.toml` requires >=3.12). |
| "Node.js dependencies: mcp 2.4.1, fastapi, uvicorn" | `dashboard/package.json` has React, Vite, TypeScript, ESLint and lucide-react only. No Python deps are in it. |
| "CI failures: root causes unidentified" | Two concrete pre-existing defects were found (below). |
| `main.py` subcommands list omits `setup` | The working tree had an unwired `setup` stub (uncommitted local change). |

## 4. Pre-existing defects found and fixed

1. **`api/app.py` syntax error (present in HEAD `d6d9ddd`).**
   The `chatbot credits` reply string inside `chatbot_message` contained an
   unescaped apostrophe (`Admin's`) in a single-quoted string. Python could not
   import `api.app`, so the whole API server failed to start. Fixed by using a
   double-quoted string. This is a likely root cause of the reported backend CI
   failure.
2. **`execution/permissions/auth.py` API key expiry crash.**
   `authenticate_api_key` compared `key.expires_at` with `utc_now()`. SQLite
   returns naive datetimes, so any API key with an expiry (the schema default is
   90 days) produced HTTP 500 `TypeError: can't compare offset-naive and
   offset-aware datetimes`. Fixed by treating naive stored values as UTC.
3. **Unwired setup stub in `main.py`.** It claimed success without doing work.
   Removed and replaced with real commands.

## 5. Actual entry points

- CLI: `main.py:cli` (`nexus-toolx` console script).
- API: `api/app.py:create_app` (`main.py api`).
- MCP server: `integrations/mcp_server.py:create_mcp_server` (`main.py mcp`).
- New installer package: `nexus_installer/` (wired into `main.py`).
- npm launcher: `npm/nexus-toolx/bin/nexus-toolx.js`.

## 6. File-level implementation plan (executed)

| Step | File |
|---|---|
| Local state, atomic writes | `nexus_installer/paths.py` |
| Agent specs, detection, plans, backup, apply, rollback | `nexus_installer/agents.py` |
| Bounded-retry cloud client, URL security, API key auth, MCP gateway check | `nexus_installer/cloud.py` |
| Local MCP bridge wrapper + real SDK handshake verification | `nexus_installer/bridge.py` |
| Command handlers and parsers | `nexus_installer/cli.py`, `main.py` |
| API key revocation (backend) | `execution/permissions/auth.py`, `api/app.py` |
| Packaging | `pyproject.toml`, `npm/nexus-toolx/` |
| Tests | `tests/test_mission2_installer.py` |
| Measurements | `scripts/measure_installer_resources.py` |
| Documentation | `docs/install.md`, `README.md`, `docs/mcp_clients.md` |
