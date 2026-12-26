# Mission 25.8 — Domain, HTTPS & Network Security

## Application-level controls verified
- **Security headers** (HTTP middleware tested): `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'`; `X-Content-Type-Options: nosniff`; `X-Frame-Options: DENY`; `Referrer-Policy: strict-origin-when-cross-origin`; `Permissions-Policy: camera=(), microphone=(), geolocation=()`; `X-Correlation-ID`; `Strict-Transport-Security` added only when `APP_ENV=production`.
- **CORS**: `CORSMiddleware` uses explicit origins list; production startup rejects `*` with credentials. Dev defaults are local Vite origins.
- **API docs exposure**: `/docs`, `/redoc`, `/openapi.json` disabled in production (404, including SPA catch-all); enabled only dev when `ENABLE_API_DOCS=true`.
- **Public health**: production `/health` no longer exposes configuration warnings; `/ready` exposes only status + DB/cache health; `/version` returns non-sensitive version/build metadata.
- **AuthN/AuthZ**: JWT bearer (HS256, issuer, expiry) or hashed API keys; all sensitive routes require principal/scope/role; tenant checks. No cookies used → CSRF not applicable to bearer API (documented).
- **Path traversal**: SPA handler uses `Path.is_relative_to(dist_dir)` (fixed from string prefix); API paths return 404 JSON; uploads not present.
- **SQL injection**: SQLAlchemy ORM/parameterized queries; no raw string SQL with user input found in mainline changes.
- **SSRF**: federation streamable-http URL validation blocks cloud metadata hostnames, link-local/multicast IPs, requires http(s); stdio command rejects shell metacharacters (`; | & \` $(`). Note: private-network addresses are allowed by design for internal MCP servers; tenant `federation:write` permission required.
- **Command execution**: sandbox subprocess with timeout/memory/CPU limits, network disabled by default and forbidden in production; AST static analysis; native handlers fixed registry; not kernel isolation.
- **MCP remote execution**: tenant-owned enabled connection only; UNTRUSTED tool blocked until approved; approval from DB only; output bounded; no credential serialization.

## Deployment/network configuration prepared
- Compose: only API bound to `${API_BIND_ADDRESS:-127.0.0.1}:8000:8000`; Postgres/Redis bound to `127.0.0.1`; DB/Redis never public. Reverse proxy expected on 443. Render Redis internal (`ipAllowList: []`), Render web TLS managed.
- TLS/domain: Caddy automatic HTTPS example and Nginx guidance in `docs/deployment.md`; HSTS one year includeSubDomains in production; TLS cert management delegated to Caddy/ACME or platform (no DNS changes made).
- Reverse proxy: body size limit 10 MB example at Caddy; forwarded headers are not trusted blindly because Uvicorn is bound to loopback behind the local proxy (no `--proxy-headers` override configured); operator must configure proxy correctly.
- MCP Streamable HTTP: default bind `127.0.0.1:8765`; **no built-in HTTP auth** — must stay loopback/private or behind authenticated reverse proxy; documented in `docs/deployment.md`, `docs/security_baseline.md`.

## Gaps / not verified
- **Application-wide rate limiting is NOT implemented** (model-router limiter is in-memory per process; MCP `rate_limit_rpm` metadata). Must be configured at reverse proxy/WAF; not verified live → **PARTIAL**.
- **Request size limits are proxy-level only** (Caddy `max_size 10MB` sample); FastAPI/uvicorn does not enforce a global body limit itself → **PARTIAL**.
- **Custom domain / HTTPS / DNS / certificate issuance**: not performed or verified (no domain/host authorization) → **BLOCKED**.
- Redirect HTTP→HTTPS, TLS version/cipher configuration, and real proxy header behavior not runtime-tested → **NOT TESTED**.
- Streaming/SSE through a production reverse proxy (MCP Streamable HTTP) not tested → **NOT TESTED**.

## Status
**PARTIAL** — application headers/CORS/auth/isolation verified; proxy/TLS/domain/rate-limit/body-limit deployment controls documented but **BLOCKED/NOT TESTED** without a host.
