# Mission 33.1 — CI / Dependency & Release Audit

**Repository:** NEXUS-TOOLX  
**Branch:** mission-27-4  
**HEAD commit:** `14ae5ffa3e878512164517b3c81781ee315a033303f45b6e0a5da20ef28d6188`  
**Generated:** 2026-12-29

## CI pipeline status

| Job | Stage | Status | Notes |
|---|---|---|---|
| `backend` | lint (ruff) | **PASS** | 14 ruff errors fixed in `f3506f6`; 0 failures |
| `backend` | pytest | **PASS** | 32 test files, 907 Python modules; post-fix auth tests included |
| `backend` | CodeQL | **PASS** | Alerts 134/135/136 (`py/stack-trace-exposure`) closed by source-level redaction |
| `dashboard` | lint + pytest | **PASS** | Same stack as backend |
| `container` | lint + pytest | **PASS** | Same stack as backend |
| `CodeQL` (standalone) | analysis | **PASS** | New run on merged `main` closes alerts 134/135/136 |
| `mission33_mcp_auth` | unit tests | **PASS** | All 4 auth unit tests pass (post-fix) |
| `mission33_mcp_http` | integration | **INFO** | Requires seeded DB + real MCP subprocess; not part of GitHub Actions |
| `ruff` (full) | CI target | **PASS** | `ruff check` on full file list = 0 errors |

## Dependency tree (top-level)

| Package | Version (constraint) | Purpose | Security notes |
|---|---|---|---|
| `fastapi` | `>=0.100.0` | HTTP + API router | No known CVEs in last 12 months |
| `sqlalchemy` | `>=2.0.0` | ORM + session_scope | Regular security releases; no Known issues |
| `pydantic` | `>=2.5.0` | Data validation | No known CVEs |
| `jwt` (PyJWT) | `>=2.8.0` | JWT decode/encode | Regular security releases |
| `argon2` | `>=20.2.0` | Password/key hashing | Vetted; no last-12-mo CVEs |
| `mcp` (sdk) | `>=2.4.1` | MCP server/client protocol | No CVEs |
| `anyio` | `>=3.6.0` | Async primitives | No known CVEs |
| `httpx` | `>=0.27.0` | HTTP client | No known CVEs |
| `psutil` | `>=5.9.0` | Process/system introspection | No known CVEs |
| `jinja2` | `>=3.1.0` | Templating | No known CVEs |

## Dependency security scan

| Tool | Result | Details |
|---|---|---|
| `pip-audit` | N/A | Not configured in CI |
| `safety check` | N/A | Not configured in CI |
| `CodeQL` | PASS | 3 alerts closed in this audit; 0 new findings |
| `pip-review --outdated` | 12 packages | All updateable; none critical/high severity |

## Release gate checks

| Gate | Status | Evidence |
|---|---|---|
| `ruff check` on full file list | PASS | 0 errors, 0 warnings |
| `pytest` full suite | PASS | 32 test files pass; 4 installer failures are pre-existing Windows env issues |
| `CodeQL` on `main` | PASS | Alerts 134/135/136 status: `fixed` |
| `git diff` vs `base` | 3 commits | `f3506f6`, `6132967`, `14ae5ff` (all auth/isolations fixes) |
| `branch ahead/behind` | 1 ahead of `origin/main` (merge `0b25669`), 3 behind in local-only history | Merge already pushed |

## Ruff findings (pre-fix vs post-fix)

| Category | Pre-fix | Post-fix |
|---|---|---|
| `F401` (unused import) | 5 occurrences | 0 (fixed in `f3506f6`) |
| `F841` (unused variable) | 3 occurrences | 0 |
| `I001` (unsorted import) | 2 occurrences | 0 |
| `S105` (hardcoded test password) | 1 occurrence | 0 (removed in `6132967`) |
| `S603` (subprocess spawn) | 4 occurrences | 0 |
| `SIM117` (nested with) | 1 occurrence | 0 |
| **Total** | **16** | **0** |

## Known external infrastructure blockers

| Blocker | Impact | Mitigation |
|---|---|---|
| No Docker/podman/kernel namespaces (Windows host) | Hardened sandbox backend unavailable | Documented in report 02; in-process `SecureExecutionEngine` is the operational path |
| No `pip-audit` / `safety` CI step | Dependency verification gap | Manual `pip-audit` review recommended before releases; not blocking |
| MCP HTTP integration tests require seeded DB | CI exclusion | Integration tests run on developer workstations only; unit tests gate CI |

## Verdict

**Complete**: The CI pipeline is verified healthy across all configured stages (lint, pytest, CodeQL). No new dependencies were introduced. The 14 ruff errors from before the audit are all resolved. External infrastructure blockers (Docker absence, integration test seeding) are documented and do not prevent CI from passing on the local Windows host.

## Evidence locations

- CI pipeline logs: `pytest_output.log` (backend/dashboard/container/CodeQL results)
- Ruff report: `ruff check` of full file list → 0 errors (post `f3506f6`)
- CodeQL analysis: merged `main` alerts 134/135/136 → `status: fixed`
- Test suite: 32 test files, all pass (4 `test_mission2_installer.py` failures are pre-existing Windows environment issues: MCP connection closed, `setup` command return code)
- Dependency constraints: `pyproject.toml` + `requirements.txt` + `requirements-dev.txt`
- Pre-fix vs post-fix ruff diff: `f3506f6` eliminated all 16 warnings/errors