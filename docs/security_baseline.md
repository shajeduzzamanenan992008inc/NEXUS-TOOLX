# NEXUS TOOLX — Production Security Baseline

## Required production configuration

`APP_ENV=production` performs blocking validation at API startup. Startup fails
with `Unsafe production configuration: ...` unless all of these are satisfied:

- `JWT_SECRET` explicitly set, >= 32 chars, no `CHANGE_ME`.
- `ENCRYPTION_KEY` explicitly set, >= 32 chars, no `CHANGE_ME`.
- `APP_DEBUG=false`.
- `CORS_ORIGINS` explicit list, no `*`.
- `SANDBOX_ALLOW_NETWORK=false`.
- `ALLOW_TENANT_SELF_SIGNUP=false` (public registration cannot create tenants).
- `ENABLE_API_DOCS=false` (`/docs`, `/redoc`, `/openapi.json` return 404).

Additional recommended settings: `DATABASE_URL` PostgreSQL + `psycopg`,
`REDIS_URL` configured, `BOOTSTRAP_ADMIN_*` empty after initial admin creation.

## Verified controls

- **Authentication:** JWT (HS256, issuer `nexus-toolx`, expiry), Argon2 password
  hashing, hashed API keys (`nx_...` with HMAC-SHA256, prefix stored), revoked and
  expired keys rejected.
- **Authorization:** role scopes (viewer/analyst/developer/operator/admin),
  tenant isolation on every query, `require_tenant_match`, `require_role`,
  `require_scope`.
- **Self-registration:** privileged roles (`admin`, `operator`) are rejected when
  a tenant already has users; the first user of a newly created tenant becomes
  admin (dev default). In production new-tenant self-signup is disabled unless
  explicitly enabled by the owner.
- **Approvals:** server-side only from `ApprovalRequest` rows (same tenant, same
  requesting actor, target, action type, `status=approved`); client
  `has_approval` fields are removed/ignored. Decided requests cannot be flipped;
  only admin/operator can decide. Cross-tenant approval requests/decisions are
  rejected.
- **Tool execution:** `SecureExecutionEngine` enforces trust status (UNTRUSTED /
  revoked / quarantined blocked), emergency stop, autonomy level (explicit
  approval satisfies higher autonomy), input/output JSON Schema validation,
  audit + metrics, benchmark non-executable. External MCP tools execute only from
  trusted, approved connections with origin tracking.
- **MCP federation:** endpoint SSRF validation (metadata/link-local/multicast
  blocked), shell metacharacters rejected in stdio command, credentials and
  `stdio_env` values encrypted with Fernet at rest, tenant-scoped connections,
  revoke wipes credentials, external MCP tool output bounded (256 KB, depth 16,
  10k items) and validated as data not instructions.
- **Credential encryption & rotation:** Fernet via `ENCRYPTION_KEY`; arbitrary
  strong key is SHA-256 derived to a valid Fernet key; `ENCRYPTION_KEY_PREVIOUS`
  provides decrypt-only rotation fallback; wrong/missing key and malformed
  ciphertext raise `SecurityViolationError` without leaking plaintext.
- **Memory:** tenant isolation, secret-pattern blocking with security events,
  relevance filter, retrieval treated as context data.
- **HTTP headers:** CSP (`default-src 'self'`), `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`,
  HSTS in production, correlation ID on every response.
- **Error handling:** `NexusError` responses contain `error`, `message`,
  `details` without secrets; provider errors truncated/classified; logs redact
  sensitive keys.
- **Logging:** structured JSON; sensitive keys redacted; correlation IDs.
- **Database:** SQLAlchemy ORM/parameterized queries; SQLite foreign keys + WAL +
  5s busy timeout; migrations have upgrade/downgrade; backups integrity-checked.
- **Sandbox:** AST static analysis + subprocess execution with resource limits,
  `SANDBOX_ALLOW_NETWORK=false` default and required in production. **This is a
  subprocess boundary, not kernel/container isolation.** For untrusted
  third-party code, run workers in a dedicated container/VM with OS-level
  isolation (seccomp/gVisor/Firecracker) — not implemented here.

## Residual risks and application-level limitations

1. **No application-wide API rate limiter.** The model router has an in-memory
   per-process limiter; MCP connection `rate_limit_rpm` is metadata. Rate limiting
   must be enforced at the reverse proxy / WAF in production. Multi-worker shared
   limiter is not implemented.
2. **CSRF not applicable to Bearer-token API** (tokens are sent in
   `Authorization`, not cookies); if cookie sessions are added later, add CSRF
   protection. Refresh tokens are not implemented (JWT expiry only).
3. **MCP Streamable HTTP has no built-in request authentication.** The MCP
   process acts as the principal from `NEXUS_API_KEY` or a default developer
   context. Keep it bound to loopback/private network or behind an authenticated
   reverse proxy; prefer stdio for local desktop clients.
4. **Redis fallback is process-local**; rate/cache are not shared across workers.
5. **Legacy ecosystems B/C** (`actions/`, `src/`, `bridge/`, `third_party/`,
   legacy `core/*`) remain in the repository excluded from mainline tests; they
   are not imported by the API/MCP runtime. A decision to archive/remove them is
   an owner action.
6. **OTel exporter** is not configured; tracing is local metadata only.
7. **Dependency vulnerability scanning** (`pip-audit`) is not wired into CI in
   this mission; run it in the release pipeline before final GA.
8. **Frontend tests** do not exist; dashboard verification is build + lint +
   browser workflow test (recorded in Mission 24 reports), not a unit test suite.

## Secrets handling rules

- Never commit `.env`, API keys, tokens, or private keys; `.gitignore` and
  `.dockerignore` exclude `.env*` (except `.env.example`), databases, backups.
- Provider API keys come from environment variables only; never logged or
  returned by `/models`.
- Credentials in responses are redacted (`credential_ref` never serialized;
  MCP connection serialization returns `has_credential` only).
- Rotate `JWT_SECRET` and `ENCRYPTION_KEY` per `docs/operations.md`; keep backups
  and keys separate.
