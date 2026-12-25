# Security Integration Report (Mission 21 §16/§17-H)

**Status: OPERATIONAL — authorization boundaries shared and enforced; two documented caveats.**

## Verified controls
- **Authentication:** Argon2 password hashing, JWT (HS256, issuer-pinned), API keys
  (HMAC-SHA256 digest stored, scoped, revocable, expiring, per-agent or per-user).
  `authenticate_user`, `authenticate_api_key` — tested.
- **RBAC + scopes:** `execution/permissions/rbac.py` role→default-scope matrix;
  every engine method takes a `Principal` and calls `require_scope` / `require_role` /
  `require_tenant_match`. Uniform boundary across all engines (verified in dependency map).
- **Tenant isolation:** every query filters `tenant_id == principal.tenant_id` (plus
  approved-global). Cross-tenant leakage test in `integration-test` **PASS** (new tenant
  sees zero of another tenant's `nexus.audit` tools).
- **Tool governance:** UNTRUSTED tools cannot execute without approval (e2e stage PASS);
  revoked/quarantined tools blocked + security event recorded; benchmark metadata
  non-executable.
- **MCP federation SSRF defense:** blocks cloud metadata IPs, link-local/multicast, and
  shell metacharacters in stdio commands; credentials Fernet-encrypted at rest, wiped on
  revoke; external tools import as UNTRUSTED (must pass review).
- **Audit + observability:** `record_audit` / `record_security_event` persist to DB;
  `/api/v1/audit` exposes history; structured JSON logs redact sensitive keys
  (`redact_sensitive` in `core/logging_utils.py`); correlation IDs via `correlation_id_var`.
- **Emergency stop:** `runtime_monitor.emergency_stopped` blocks execution; `/api/v1/security/emergency-stop`.
- **Sandbox:** AST pre-audit + subprocess boundary (see tool_connectivity_report).

## Remaining risks / caveats (explicit, per §24 honesty rules)
1. **Sandbox is a boundary control, not kernel isolation.** A determined tool could in
   theory escape an OS-subprocess boundary; acceptable for L2 autonomy with the
   documented L0–L5 model, but not a hard sandbox. Production multi-tenant hosting should
   add OS-level isolation (containers/namespaces).
2. **PostgreSQL + pgvector unverified at runtime.** Config supported, but this
   environment runs SQLite only; vector-search behavior on PG is not exercised here.
3. **Rate limiting is in-memory** (`_RateLimiter` in the router) — per-process, not
   shared across multiple API workers. Production with multiple workers needs a shared
   (Redis-backed) limiter.
4. **No typed event bus** (§12) yet — lifecycle events are audit rows, not a stream.

## What is NOT weakened to make integrations pass
No security policy was relaxed. Federation still blocks SSRF, external tools still start
UNTRUSTED, UNTRUSTED execution still requires approval, tenant isolation still enforced.
