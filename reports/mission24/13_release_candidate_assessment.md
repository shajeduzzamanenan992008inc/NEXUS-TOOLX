# Mission 24.12 — Release Candidate Assessment

## Candidate identity
- Version: **`1.0.0-rc.1`** (`core/version.py`, `pyproject.toml`).
- Provenance: `/api/v1/version` returns `version`, `build_id` (from `NEXUS_BUILD_ID`, default `dev-local`), `git_commit` (from `NEXUS_GIT_COMMIT`, default `unknown`), `environment`.
- Code state: uncommitted working tree on `phase-21-integration` based on `514567f`; `origin/main` is `9164abf` with identical tree. **Not committed, pushed, tagged, or deployed.**
- Change summary: full list in `CHANGELOG.md`; Mission 23 integration baseline + Mission 24 fixes (approval hardening, role self-registration guard, production config enforcement, encryption rotation, MCP HTTP fix, output bounds, backup/restore integrity, version/readiness endpoints, security headers, SPA path fix).

## Architecture summary
FastAPI gateway + React dashboard served by FastAPI; SQLAlchemy/SQLite (PostgreSQL-ready); 30 intelligence engines; MCP v2 server (stdio/HTTP) and federation client; provider router with truthful status/retry/streaming; agent pipeline; DAG workflow engine; memory/KG; worker; Redis optional cache/queue; diagnostics/diagnostics-based dashboard; structured logs + correlation IDs; approval-gated privileged actions.

## Security summary
Remediated 2 Critical (approval bypass, self-registration role escalation), 3 High (production config enforcement, autonomy approval logic, plus prior Mission 23 fixes), multiple Medium/Low (key rotation, output bounds, backup integrity, HTTP MCP SDK bug, headers, path check, re-decide). No unresolved critical finding in mainline changes. Residual risks: no app-wide rate limiter, MCP HTTP unauthenticated at transport level (must be loopback/proxied), subprocess not kernel sandbox, Redis fallback local, legacy ecosystems untouched, dependency scan not run. Details: `03_security_audit.md`.

## Migration summary
- SQLite: upgrade 33 tables → downgrade 1 table → upgrade 33 tables **verified** on isolated temp DB.
- No schema changes added by Mission 23–24; single Alembic revision `0001_initial_schema`.
- Backup/restore verified for SQLite (online backup, integrity, isolated restore).
- PostgreSQL/pgvector runtime, pgvector extension, SQL reference migrations, and PG backup/restore: **BLOCKED** (no runtime).

## Compatibility matrix
| Component | Verified | Status |
|---|---|---|
| MCP stdio NEXUS server ↔ official SDK client | local real subprocess | **PASS** |
| MCP federation stdio discover/health/execute/revoke | local real subprocess | **PASS** |
| MCP Streamable HTTP server + SDK client + reconnect | local real subprocess | **PASS** |
| MCP federation over HTTP | local real server | **PASS** |
| Claude Desktop / Cursor / VS Code apps | apps unavailable; config validated | **BLOCKED** |
| Third-party external MCP servers | unavailable | **BLOCKED** |
| OpenAI/Anthropic/Gemini live calls | no credentials; mock verified | **BLOCKED** (mock **PASS**) |
| Ollama live | no server | **BLOCKED** |
| Agent pipeline + governed tool execution | real local | **PASS** |
| Workflow branching/parallel/retry/approval/cancel | real local | **PASS** (scheduled workflow not implemented; timeout path NOT TESTED) |
| Memory retrieval/isolation/delete | real local | **PASS** (lexical-hash fallback; pgvector BLOCKED) |
| SQLite + Alembic cycle | isolated temp DB | **PASS** |
| PostgreSQL + pgvector | no runtime | **BLOCKED** |
| Redis cache/queue/rate limit | no runtime | **BLOCKED** (memory fallback verified) |
| Dashboard build/lint + local browser check | local | **PASS** (Python 3.12.16, Node 26 build; CI Node 22 not run) |
| Docker image build + container smoke | Docker absent; CI job prepared | **BLOCKED / NOT TESTED** |
| GitHub Actions + release/deploy workflows | not pushed | **NOT TESTED** |
| Production deployment/staging | no environment/authorization | **BLOCKED** |

## Test report
44 tests passed (21 existing + 11 Mission 23 + 12 Mission 24) in 132.09 s full run; ruff mainline clean; integration-audit PASS; integration-test PASS with real provider BLOCKED; benchmark 10,500 rows PASS; dashboard build+lint PASS; YAML files parse. Details: `11_ci_and_test_results.md`.

## External dependency requirements
- Real AI provider API keys (owner-supplied) and network egress to provider endpoints.
- PostgreSQL 16 + pgvector server (production DB verification).
- Redis 7 (optional shared cache/queue; recommended for multi-worker).
- Docker Engine/Compose host and domain/TLS for deployment.
- Claude Desktop/Cursor/VS Code on a workstation for client-app validation.
- GitHub repository push access to run Actions and publish images.

## Known issues / limitations
- Streamable HTTP MCP has no built-in auth (documented; loopback/private + proxy).
- Workflow scheduling not implemented; workflow timeout not tested live; parallel steps commit independently.
- Cold stdio MCP startup ~8–10 s and no cross-call pool reuse in federation discover/bridge.
- No app-wide rate limiter; no frontend unit tests; no dependency vulnerability scan; sandbox not kernel isolation.
- Legacy ecosystems B/C remain untouched in repo.

## Deployment prerequisites
`docs/deployment.md` (compose canonical, Render secondary), `docs/operations.md`, `docs/security_baseline.md`, `docs/release_process.md`: strong secrets, PostgreSQL, explicit CORS, production env validation, TLS reverse proxy, private DB/Redis/MCP HTTP, backup restore drill, approval-gated deploy workflow.

## Rollback plan
`docs/operations.md` §5 and `reports/mission25/13_rollback_runbook.md`: keep previous immutable image tag; rollback app + worker together; check schema compatibility; restore pre-migration backup for incompatible migrations; handle JWT/encryption key changes; verify `/ready`, `/version`, login, diagnostics. Not executed in a real deployment (NOT TESTED).

## Final RC decision
**Release Candidate `1.0.0-rc.1` is a verified local/staging-evaluation candidate: core runtime, security gates, tests and documentation PASS locally; it is NOT certified for production release yet** because live providers, PostgreSQL/pgvector, Docker build/container, GitHub CI and staging deployment are BLOCKED/NOT TESTED. Promote to final `1.0.0` only after those external checks pass on authorized infrastructure.

## Acceptance gates (Mission 24.13)
| Category | Status | Evidence |
|---|---|---|
| Git integrity | **PASS** | No destructive ops; user files preserved; remote relationship documented |
| Mission 23 claims | **PASS** | Re-verified; 3 real bugs found/fixed |
| Security | **PASS** (no unresolved critical; residual risks documented) | Audit + 10 tests |
| MCP stdio | **PASS** | Real SDK tests |
| MCP HTTP | **PASS** (local real server/client/federation) | Live HTTP tests |
| External clients | **BLOCKED** | Apps unavailable |
| AI providers | **BLOCKED** (real) / PASS mock | Credentials absent |
| Agents | **PASS** | End-to-end governed execution test |
| Tools | **PASS** | Execution + approval/permission tests |
| Workflows | **PASS** (core) | Branch/parallel/approval tests; scheduling future |
| Memory | **PASS** | Isolation/delete tests |
| Database | **PASS (SQLite migration/backup)** / **BLOCKED (PostgreSQL)** | Alembic cycle + restore test |
| Dashboard | **PASS (build/lint/browser local)** with click-harness note | Browser evidence |
| CI | **PARTIAL** | Workflows updated/parsed; local equivalents pass; Actions not run; container job not run |
| Documentation | **PASS** | Docs updated for new APIs/settings/security |
| Release candidate | **PARTIAL / conditional RC** | `1.0.0-rc.1` tagged in source only; external gates blocked |
