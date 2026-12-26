# Mission 24.2 — Security & Data-Protection Audit

## Findings

| ID | Severity | Finding | Evidence / root cause | Resolution & verification |
|---|---|---|---|---|
| F1 | **Critical** | Client-supplied `has_approval` bypassed approval gates for workflows and tools | `api/app.py` passed `body.has_approval` to engine; `composition` did `has_approval or self._has_approval(...)` | Removed `has_approval` from request schemas; approval computed only from approved `ApprovalRequest` row for same tenant/target/requesting actor (`execution/permissions/approvals.py`). Test: forged `has_approval:true` → 403 for UNTRUSTED tool, 409 for approval workflow; real approval works. |
| F2 | **Critical** | Self-registration privilege escalation | `register_user` assigned requested role for existing tenant; anyone could POST `/auth/register` with `role=admin` | Existing-tenant self-registration now raises 403 for `admin`/`operator`; production default disables new-tenant self-signup (`ALLOW_TENANT_SELF_SIGNUP=false` enforced at startup). Tests pass. |
| F3 | **High** | Production could start with weak/default secrets, debug, wildcard CORS, open signup, docs, sandbox network | `validate_production_safety` only returned warnings | `Settings.production_config_errors()` blocks startup in `_lifespan` when `APP_ENV=production`; docs routes disabled; `/docs` returns 404; tests verify all error conditions. |
| F4 | **High** | Explicit approval could not satisfy higher autonomy (inverted logic) | `rbac.enforce_autonomy` raised AuthorizationError when `has_approval=True` | Fixed to allow approved operations; verified by HTTP federation tool execution (L2 principal + approved L3 tool = success). |
| F5 | **Medium** | No credential key rotation; changing key makes stored ciphertext unreadable | `credentials.py` used one derived key | Added `ENCRYPTION_KEY_PREVIOUS` decrypt fallback; tests verify rotation, old-key decrypt, wrong-key failure, malformed ciphertext failure. |
| F6 | **Medium** | External MCP output unbounded (DoS risk) | `_normalize_call_result` parsed arbitrary JSON/text | Bounded to 256 KB, depth 16, 10k items, key length 1024; raises `ExternalProviderError`; unit tests cover oversized/nested/error output. |
| F7 | **Medium** | Backup not WAL-consistent; restore overwrote DB without validating backup; live restore failed on locked DB | `shutil.copy2`; no validation | SQLite online backup API, `PRAGMA integrity_check`, required tables check; restore validates source, supports isolated target + overwrite flag, live restore via online backup; corrupt backup rejected without creating target. Tests pass. |
| F8 | **Medium** | MCP HTTP client broken (SDK yields 2 values, pool unpacked 3) | `session_pool.py` | Fixed; live SDK + federation HTTP tests pass. |
| F9 | **Medium** | Secret-ish operational warnings and documentation exposed publicly | `/health` returned production warnings; `/docs` open | Warnings hidden in production; docs disabled in production; test verifies dev docs available and production validation. |
| F10 | **Low** | Approval request status could be flipped after decision | `approvals_decide` allowed any re-decision | Now 409 Conflict unless status `pending`; decision must be `approved`/`rejected`; invalid decision 400. Tested. |
| F11 | **Low** | SPA static handler prefix check could match sibling directory prefix | `str(target).startswith(str(dist_dir))` | Replaced with `Path.is_relative_to(dist_dir)`; `docs`/`openapi.json` return 404 when disabled. Ruff/tests pass. |
| F12 | **Low** | Security headers incomplete | CSP/Permissions-Policy absent | Added CSP, Permissions-Policy; HSTS in production; tests assert headers. |
| F13 | **Informational** | MCP Streamable HTTP server has no built-in per-request auth; actor is process env/default | `integrations/mcp_server.py` | Not changed (SDK transport); documented limitation; loopback/private bind default; deployment requires authenticated proxy. |
| F14 | **Informational** | App-wide API rate limiter absent (only model router in-memory limiter) | No middleware | Documented residual risk; enforce at reverse proxy/WAF; not claimed as implemented. |

## Executed security tests (actual results)
`tests/test_mission24_security_and_release.py` — **10 passed**:
- forged client approval rejected for tool + workflow, real approval needed, unauthorized decide 403, re-decide 409, cross-tenant decide/request blocked;
- self-registration role escalation blocked;
- production config validation catches weak JWT/ENCRYPTION_KEY/debug/wildcard CORS/open signup/docs/sandbox network; production tenant self-signup blocked;
- credential rotation / wrong key / malformed ciphertext;
- headers, version, readiness, URL normalization;
- backup/restore integrity, isolated recovery, corrupt backup rejection;
- worker stop_event/max_iterations graceful stop;
- oversized/deep malicious MCP output rejected;
- approval not usable by a different actor.

`tests/test_mission24_mcp_http.py` — **2 passed** over a real local server:
- real SDK HTTP session initialize/list/call/error/reconnect, ping;
- federation HTTP discover/ping/forged-approval-rejected/admin-approved remote execute `8*8=64.0`/revoke.

Existing 32 tests re-passed (44 total). No security control was weakened to make tests pass. Residual risks are listed in `docs/security_baseline.md` and `reports/mission25/17_remaining_blockers.md`.
