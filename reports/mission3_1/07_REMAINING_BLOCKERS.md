# Mission 3.1 — 07 Remaining Blockers and Readiness Gate

## 1. Mission 3 readiness gate (Phase 7)

| # | Gate | Local evidence | Remote evidence | Status |
|---|---|---|---|---|
| 1 | Backend CI passes | Ruff, pytest 89/89, Alembic cycle, integration audit/test, benchmark all pass locally | Jobs blocked by GitHub billing/spending limit | **BLOCKED (external)** |
| 2 | Dashboard CI passes | `npm ci --dry-run`, lint, build pass | Same billing block | **BLOCKED (external)** |
| 3 | Full applicable test suite passes or failures documented | 89 passed, 0 failed, 0 skipped, 365.77 s | Not run on GitHub | PASS locally |
| 4 | No unresolved critical security vulnerability | Execution bypass fixed; audit/jobs exposure fixed; no known critical unresolved in audited mainline. Open medium gaps: MCP HTTP has no per-request auth, no license enforcement, partial rate limiting, self-attested verify endpoint | n/a | PASS with documented medium gaps |
| 5 | Global/Temporary/Quarantine invariants pass | 7 registry tests + execution probes pass; licensing not enforced; auto-resume not automated | n/a | PASS (2 documented gaps) |
| 6 | Tenant isolation passes | API/security/registry tests + cross-tenant probes | n/a | PASS |
| 7 | Installer regression tests pass | 19/19 installer tests pass | n/a | PASS |
| 8 | No fake success paths in critical workflows | Verification/publication/execution/registry paths are real and gated. Placeholders remain in: `/chatbot` (rule-based text), several User/Admin dashboard tabs, mock-only GitHub transports | n/a | PARTIAL (documented) |
| 9 | Production configuration validated | `production_config_errors()` rejects weak/missing secret, debug, wildcard CORS, network sandbox, self-signup, docs, SQLite, missing Redis; CI container env fixed accordingly | Container smoke not run locally (no Docker) or remotely (billing) | PASS locally; container evidence missing |
| 10 | Environment-dependent blockers documented | This report + reports 01/05/06 | | PASS |

**Conclusion: repository is NOT yet production-ready.** Code baseline is locally green; GitHub Actions remains blocked at the account level; hosted cloud gateway/auth is the next mission. Do not claim production readiness.

## 2. Blockers and open items

### Blocking / external (cannot be fixed in code)
1. **GitHub Actions billing / spending limit** — every recent `NEXUS TOOLX CI` job was refused at start ("recent account payments have failed or your spending limit needs to be increased"). Owner must fix Billing & plans, then re-run CI.
2. **Run 52062984875 checkout failure** — "couldn't find remote ref e2d1efe…" on the push of `Create codeql.yml`; `main` now equals that SHA. Re-run after billing is restored.
3. **No hosted cloud deployment** (server, TLS, domain, credentials) — needed for Mission 3 cloud gateway; connecting to a remote server is BLOCKED.
4. **No live AI provider credentials** — `real_provider_e2e` stage BLOCKED; live multi-provider verification cannot be proven here.
5. **npm publication** of `npm/nexus-toolx` — not authorized; `npx nexus-toolx setup` from registry BLOCKED.
6. **Docker not installed locally** — container build/smoke could not be executed here.
7. **CodeQL workflow on `main`** — new default matrix includes languages absent from the repo (`c-cpp`, `csharp`, `go`, `java-kotlin`, `swift`); trim the matrix and confirm a successful CodeQL run after billing is restored.

### Code / configuration blockers already fixed in this mission (uncommitted; need commit/merge/push)
8. `Dockerfile` missing `nexus_installer` — fixed.
9. CI `container` job invalid production env — fixed with Postgres/Redis service containers.
10. `cryptography` pin drift (pyproject 46.0.7 vs requirements 50.0.0) and 4 open Dependabot alerts — aligned to 50.0.0; alerts will close after push + rescan.
11. Executor permitted Temporary/ineligible-Global tools to run with approval — fixed; regression test added.
12. `/audit` and `/admin/jobs` readable by any tenant member — restricted to ADMIN/OPERATOR.
13. Admin Dashboard navigation visible to non-admin roles — fixed.
14. User Dashboard `/mcp/connections` 404 broke initial load — fixed to `/federation/connections`.
15. Chatbot UI did not display responses — fixed state handling.

### Remaining functional / security gaps (documented, not fixed)
16. **MCP streamable-http has no per-request authentication**; `_resolve_mcp_principal` falls back to a default-tenant principal with DEVELOPER scopes when `NEXUS_API_KEY` is not set. `main.py mcp --transport streamable-http` does not itself refuse non-loopback hosts. This is the primary Mission 3 (Cloud Gateway auth) target.
17. **License enforcement** for Global tools: `license_spdx` stored, never checked at execution.
18. **Rate limiting**: only `/tool-intelligence/*` has a limiter (in-process); login/register and other API routes have none, and the limiter is not distributed (Redis-backed limiter absent).
19. **Verification self-attestation**: any caller with `tools:test` can post `passed: true` for a Temporary submission; publishing still requires ADMIN/OPERATOR and gates, but the verification outcome is not independent. The 22-stage independent verification pipeline is not wired to the registry verify endpoint automatically.
20. **Automatic resume on provider capacity recovery** — only manual/API resume exists.
21. **Chatbot** is a deterministic keyword responder, not an AI model; copy claims a "local/included model". Either rename claims or implement the model in a later mission.
22. **Dashboard placeholders** — Personal Tool Import, AI Agent Connections, Tool Activity, Account Settings, Permissions (User), plus Admin AI Providers/Verification/Harvester/Tool Management (mostly read-only/static). No Admin agent/server management tab.
23. **Unused legacy UI files** — `CoreSections.tsx`, `EcosystemSections.tsx`, `GovernanceSections.tsx`, `ToolIntelligenceSections.tsx` not imported.
24. **TypeScript acceptance suites not run** — many `.ts` tests under `tests/acceptance` etc. (REA/legacy) are not part of pytest or CI.
25. **Local `data/nexus_toolx.db` schema drift** — missing `execution_status`, `lifecycle_status` columns and `temporary_registry` table; no `alembic_version`. `init_db()` cannot add columns. Recommended remediation (not performed, to preserve data): back up `data/nexus_toolx.db`, then either delete it and run `python main.py init-db` for a fresh dev DB, or restore an Alembic-managed DB and run `alembic upgrade head`. Do not run the app against the stale file expecting it to work.
26. **Local `main` branch ref is stale** (`f8b0746`); `origin/main` is authoritative (`e2d1efe`). Working branch `mission-27-4` predates PR #6 and the CodeQL commit; changes are uncommitted. No commit/push was made, per mission rules.
27. **`local .env` is development-mode** (self-signup and docs enabled). Production deployment needs a separate secure env; never reuse dev secrets.
28. **No pytest coverage measurement** configured.

## 3. Status labels

| Area | Status | Notes |
|---|---|---|
| Backend core | TESTED / VERIFIED locally | 89 tests pass; CI remote blocked |
| Dashboard | IMPLEMENTED, PARTIALLY TESTED | Build/lint pass; many placeholders; not viewed in browser |
| MCP integration | IMPLEMENTED / TESTED (stdio + HTTP in-process) | HTTP auth NOT IMPLEMENTED |
| AI intelligence | IMPLEMENTED / TESTED with mocks | Live providers BLOCKED; chatbot is rule-based |
| Three-registry system | IMPLEMENTED / TESTED / VERIFIED | Licensing + auto-resume NOT IMPLEMENTED |
| Security | IMPLEMENTED / TESTED; key bypass FIXED | MCP HTTP auth and license checks are gaps |
| Installer | IMPLEMENTED / TESTED | npm registry publication BLOCKED |
| Cloud production | BLOCKED | No host/TLS/domain/keys; GitHub billing blocked |
| Project readiness | **NOT PRODUCTION READY** | Baseline stable; Mission 3 prerequisites listed above |
