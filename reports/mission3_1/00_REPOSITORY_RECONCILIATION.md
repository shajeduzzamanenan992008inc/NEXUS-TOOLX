# Mission 3.1 — 00 Repository State Reconciliation

Audit date: 2026-12-27 (local time Asia/Dhaka, machine clock UTC).
Workspace: `D:\FTP\NEXUS-TOOLX` (Git Bash on Windows 10 x64).

## 1. Git state

| Item | Observed value |
|---|---|
| Checked-out branch | `mission-27-4` at `9c5fb97` ("feat: add nexus installer, auth fixes, and three-registry flow") |
| Working tree at audit start | Clean (`git status --short` empty) |
| Local `main` ref | `f8b0746` ("Initial commit") — stale, not the deployment mainline |
| `origin/main` at audit start | `fa3f681` (PR #9 merged `mission-27-4` into `main`) |
| `origin/main` during audit | Advanced to `e2d1efe` ("Create codeql.yml", pushed by Shajeduzzaman Enan at 2026-12-27 11:29:42 +0600) |
| Branch relationship | `mission-27-4` is 0 commits ahead / 7 behind `origin/main` (includes PR #6 Dependabot fix and the new CodeQL workflow) |
| `origin/main` vs checkout at audit start | Only 3 files differed: `requirements.txt` (`cryptography==50.0.0` on main), `actions/spotify_mcp_server/package.json`, `package-lock.json` |
| Uncommitted changes made during this mission | 12 files (listed in §7). No commit, push, PR, branch reset or cleanup was performed. |

`git fetch origin` was run (read-only). No destructive Git command was used.
The three files that existed only on `origin/main` (PR #6 Dependabot fix) were restored into the working tree with `git restore --source=origin/main --worktree` so the audit and fixes cover the real mainline content.

## 2. Reports read and compared

| Report set | Exists | Notes |
|---|---|---|
| Mission 1 reports | No standalone report found under `reports/` | Project implementation predates the current report folders. |
| Mission 2 reports | Yes: `reports/mission2/01..09` | Claims CLI/installer/bridge/cloud flow. Checked against code and tests. |
| Three-Registry implementation report | No standalone file | Registry work is described in `reports/mission2/01_reconciliation.md` and exists in code/tests. |
| Mission 27 / 27.3 / 27.5 / 27.6 / 27.7 reports | Yes | 27.7 Phase 0 audit is based on `d6d9ddd`; repository has since moved to `9c5fb97` / PR #9. |
| Mission 23 / 24 / 25 / integration reports | Yes | Historical baseline reports. |
| `reports/autonomous-tool-intelligence/` | Yes (12 files) | Tool intelligence architecture/test reports. |

## 3. Documented claims vs actual implementation

| Claim | Evidence found | Status |
|---|---|---|
| Lightweight local installer CLI (`setup`, `status`, `connect`, `disconnect`, `doctor`, `update`, `uninstall`, `bridge`) | `nexus_installer/` package (`cli.py`, `agents.py`, `bridge.py`, `cloud.py`, `paths.py`), `main.py` subcommands, `docs/install.md`, 19 tests in `tests/test_mission2_installer.py` | IMPLEMENTED, TESTED |
| npm launcher `npx nexus-toolx setup` | `npm/nexus-toolx/` exists (`bin/nexus-toolx.js`, `package.json`); not published | IMPLEMENTED, publication BLOCKED (by policy) |
| Cloud connection to hosted server | Client code + local API integration tested; no hosted deployment/TLS here | Local TESTED, hosted BLOCKED |
| Three-registry backend + API | `registry/registries.py` (1,291 lines), `api/registries.py` (12 routes), `TemporaryRegistry` model + Alembic schema, 7 tests in `tests/test_registry_structure.py` | IMPLEMENTED, TESTED |
| Temporary/Quarantine tools are non-executable | Before fix: executor had no registry-scope/`execution_status` gate. Proven executable via approved `tool_execute` (see report 04). Fixed in this mission. | FIXED, TESTED |
| Two dashboards (Admin + User) | `dashboard/src/App.tsx` renders `AdminDashboardSection` + `UserDashboardSection`; four other section files are unused | IMPLEMENTED, see report 03 |
| Exactly one built-in AI Chatbot | One `/chatbot` route + one User Dashboard tab. Backend is deterministic keyword matching, not an AI model. Frontend did not display replies (fixed state handling). | PARTIAL: one chatbot exists; rule-based placeholder, not AI |
| Admin-only capabilities hidden from ordinary users | `App.tsx` showed Admin Dashboard nav to every role. Backend enforces admin checks on admin endpoints. Fixed nav gating; also restricted `/audit` and `/admin/jobs` to admin/operator. | FIXED |
| Production Docker image | `Dockerfile` did not copy `nexus_installer`, while `main.py` imports it for every CLI command. Fixed. | FIXED (container build not run locally — Docker absent) |
| CI container smoke test | Workflow ran the container with `APP_ENV=production`, SQLite and no Redis; the app's startup validation rejects that. Fixed with Postgres/Redis services in the job. | FIXED in workflow, not executed on GitHub |
| Dependabot cryptography fix | PR #6 bumped `requirements.txt` to `50.0.0`, but `pyproject.toml` still pinned `46.0.7`. Working tree branch also predated PR #6. Aligned both to `50.0.0`. 4 open alerts remain on the remote until this change is pushed/rescanned. | FIXED locally, remote alerts OPEN |
| Mission 27.7 audit description of dashboard package.json | 27.7 report says dashboard `package.json` has "mcp 2.4.1, fastapi, uvicorn" — actual dashboard `package.json` has only React/TypeScript/Vite/ESLint | Report claim incorrect (historical doc drift) |

## 4. Inventory findings

### Missing or broken (found and fixed in this mission)
1. `Dockerfile`: missing `COPY nexus_installer ./nexus_installer` → container `python main.py api` would crash with `ModuleNotFoundError` at CLI import time.
2. `execution/runtime/executor.py`: no check for Temporary scope, Global eligibility, `execution_status`, or `lifecycle_status`. A Temporary Registry tool with VERIFIED trust and a backend-approved approval executed (HTTP 200). A disabled/archived global tool and a cross-tenant tampered global tool also executed. Fixed with a `registry_of(tool)` gate.
3. `dashboard/src/App.tsx`: Admin Dashboard navigation rendered for every authenticated user, including members/viewers. Fixed.
4. `dashboard/src/sections/UserDashboardSection.tsx`: initial load called `/api/v1/mcp/connections`, which does not exist (404 on every load). Replaced with existing `/api/v1/federation/connections`. Chatbot Send discarded the response and never displayed replies; fixed with proper message state.
5. `.github/workflows/ci.yml` container job: production env incompatible with app validation (SQLite/no Redis). Fixed with service containers.
6. `pyproject.toml`: `cryptography==46.0.7` vs `requirements.txt` `50.0.0`; 4 open Dependabot alerts (high/medium) for cryptography < 49/50. Aligned to 50.0.0.
7. `api/app.py`: `/api/v1/audit` and `/api/v1/admin/jobs` were readable by any authenticated tenant member (including VIEWER). Restricted to ADMIN/OPERATOR.

### Unused / duplicate / legacy
- `dashboard/src/sections/CoreSections.tsx`, `EcosystemSections.tsx`, `GovernanceSections.tsx`, `ToolIntelligenceSections.tsx` (1,671 lines) are not imported by `App.tsx` or by the two active dashboards. They reference endpoints that exist, but they are dead UI code. Not deleted (preserve user work).
- `scripts/` contains a large set of unrelated/legacy `.mjs` verification scripts (REA-style tooling) not referenced by the NEXUS CI or `main.py`. NEXUS-specific scripts used by CI/docs: `benchmark_registry.py`, `measure_installer_resources.py`, `setup.ps1`, `setup.sh`, `backup.ps1`, `backup.sh`.
- `data/` contains six SQLite files. `data/nexus_toolx.db` (740 KB, 51 tables, no `alembic_version`) predates the current schema: `tool_registry` has **no** `execution_status` or `lifecycle_status` columns and the `temporary_registry` table is absent. `init_db()` (`Base.metadata.create_all`) creates missing tables but cannot add missing columns, so a local `main.py api`/`init-db` against this file will fail on missing columns. Not modified (preserve user data). Remediation is documented in report 07.

### Fake / placeholder implementations
- `/api/v1/chatbot` (`api/app.py`): returns fixed keyword-matched strings; docstring/response text claims "a separately provisioned local/included model". No model or provider call exists. It is honest about being informational, but it is not AI. Dashboard copy repeats the "local/included model" claim.
- User Dashboard sections "Personal Tool Import", "AI Agent Connections", "Tool Activity", "Account Settings" render static placeholder text only. "Permissions" is static policy text. "Global Tool Library" search controls are not wired.
- Admin Dashboard tabs "AI Providers", "Verification", "Harvester" show descriptive text and only a raw JSON dump from `/models`, `/evaluations`, `/security/posture`; there is no add/rotate/disable provider UI, no verification trigger UI, no agent/server management tab. The "Tool Management" tab calls two endpoints and logs results to the console.
- GitHub sync/import code is exercised only with mocked transports (`engines/tool_storage/github_sync.py`); real GitHub network calls were not tested.
- Live AI provider paths are tested only against a mock provider; no live provider keys exist in this environment.

### API / route inventory
- OpenAPI after fixes: **144 paths, 163 operations**.
- Router modules and route counts: `api/app.py` 79 route decorators, `api/tool_center.py` 42 (36 paths), `api/tool_intelligence.py` 31 (27 paths), `api/registries.py` 12 (11 paths). All routers are included with `/api/v1`.
- FastAPI 0.168.5 stores included routers as lazy `_IncludedRouter` entries; they do not appear as flattened `APIRoute` objects in `app.routes`, but they resolve correctly (verified by authenticated/unauthenticated requests: `/api/v1/registries/summary`, `/api/v1/tool-intelligence/summary`, `/api/v1/tool-center/summary` return 401 without auth).

### Environment variables required in production (from `core/config.py`)
`JWT_SECRET` (>=32 chars, explicit), `ENCRYPTION_KEY` (>=32 chars, explicit), `APP_DEBUG=false`, explicit `CORS_ORIGINS` (no `*`), `SANDBOX_ALLOW_NETWORK=false`, `ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`, non-SQLite `DATABASE_URL` (PostgreSQL), `REDIS_URL`. Optional provider keys: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OLLAMA_BASE_URL`. Local `.env` exists, is gitignored, and is in development mode (`APP_ENV=development`, self-signup and docs enabled). No secrets were printed or copied into reports.

## 5. Dependency state

- Before fix: `requirements.txt` (from branch) `cryptography==46.0.7`; `origin/main` `50.0.0`; `pyproject.toml` `46.0.7`. Local `.venv` had `50.0.0`. `pip install --dry-run -r requirements-dev.txt` reported it would downgrade to `46.0.7`.
- After fix: `requirements.txt` and `pyproject.toml` both pin `50.0.0`; all 21 runtime dependency pins match exactly; local `.venv` already has `50.0.0`.
- Open Dependabot alerts at audit time (remote): 4 alerts on `cryptography` (2 high path-building/Bleichenbacher, 1 high OpenSSL <48.0.1, 1 medium wildcard DNS <49.0.0); first patched versions 48.0.1/49.0.0/50.0.0. The 50.0.0 pin covers all four; alerts remain open on GitHub until the change is pushed and rescanned.

## 6. Security weaknesses identified (full detail in reports 02 and 04)

1. **Fixed:** Temporary/Quarantine/ineligible-Global execution bypass in `SecureExecutionEngine` (proven, fixed, regression test added).
2. **Fixed:** Admin-only audit/background-job listings exposed to any tenant member.
3. **Open (documented):** MCP `streamable-http` transport has no per-request authentication. `_resolve_mcp_principal` uses `NEXUS_API_KEY` if set, otherwise falls back to a default-tenant principal with DEVELOPER scopes. `main.py mcp --transport streamable-http --host` does not enforce loopback itself (the installer bridge refuses non-loopback hosts). Loopback-only binding is the current protection.
4. **Open:** License enforcement is not implemented in the executor; `license_spdx` is stored in provenance but never checked when a Global tool is executed.
5. **Open:** Rate limiting exists only on `/api/v1/tool-intelligence/*` (in-process sliding window, per tenant+principal). There is no rate limiting on login/register or other API routes, and the limiter is process-local.
6. **Open:** A new tenant's first self-registered user always becomes ADMIN; production disables new tenant self-signup, so this is reachable only when self-signup is enabled (development).
7. **Open:** Audit logs and `admin/jobs` are now role-gated; `/approvals`, `/evaluations`, `/improvements` remain tenant-readable by members (informational, not state-changing).
8. **Open (operational):** Local `data/nexus_toolx.db` schema drift described above.

## 7. Files changed in this mission (uncommitted)

| File | Change |
|---|---|
| `Dockerfile` | Copy `nexus_installer` into runtime image |
| `.github/workflows/ci.yml` | Container job now provides PostgreSQL + Redis services and valid production env |
| `pyproject.toml` | `cryptography==50.0.0` |
| `requirements.txt`, `actions/spotify_mcp_server/package.json`, `package-lock.json` | Restored mainline PR #6 content into this branch's working tree |
| `execution/runtime/executor.py` | Registry-aware execution gate (Temporary/Quarantine/ineligible Global non-executable) |
| `api/app.py` | `/audit` and `/admin/jobs` require ADMIN/OPERATOR |
| `dashboard/src/App.tsx` | Admin nav only for admin/operator |
| `dashboard/src/sections/UserDashboardSection.tsx` | `/federation/connections`, working chatbot message state |
| `tests/test_registry_structure.py` | New execution-gate + admin-listing regression test (7th test) |
| `tests/test_mission24_security_and_release.py` | Approval-flow fixture uses a tenant-private tool (new invariant) |
| `reports/mission3_1/*` | This report set |

No files were deleted. No unrelated files were overwritten. `dashboard/dist` was rebuilt by `npm run build` (gitignored).
