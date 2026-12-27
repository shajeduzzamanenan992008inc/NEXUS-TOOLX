# Mission 2 — 05 Cloud Connection

## 1. Backend availability

Existing backend capabilities used:
- `POST /api/v1/auth/login` (JWT, transient)
- `POST /api/v1/auth/api-keys` (creates scoped key; returns raw key once)
- `GET /api/v1/auth/api-keys` (list; prefix/revocation state)
- `GET /api/v1/auth/me` (verify key)
- `GET /api/v1/tools` (registry discovery, `tools:read`)
- `POST /api/v1/tools/{id}/execute` (authorized invocation, `tools:execute`)
- `GET /api/v1/health`, `GET /api/v1/version`
- MCP gateway: `main.py mcp --transport streamable-http` (loopback `/mcp`, port 8765 default)

Added in this mission:
- `DELETE /api/v1/auth/api-keys/{key_id}` and `revoke_api_key()` in
  `execution/permissions/auth.py`.
  - Admin can revoke any key in their tenant.
  - Other users can revoke only their own keys (user id or agent id match).
  - Cross-tenant attempts return 403; missing key returns 404; repeat revoke is
    idempotent (200, `is_revoked=true`); audit event `api_key.revoke` recorded.

Missing backend capability (not fabricated):
- No hosted production cloud deployment (domain, TLS certificate, server).
  Connections to a hosted cloud instance are BLOCKED in this environment.
- The HTTP MCP gateway does not authenticate each HTTP request yet (identity
  comes from server process environment). A remote multi-user gateway needs
  per-request auth.

## 2. CLI connect flow

`nexus-toolx connect --url <base> [--tenant <slug>] [--email <email>] [password prompt] [--mcp-url <url>]`

1. Validate and normalize URL (`nexus_installer/cloud.py:normalize_base_url`):
   - scheme must be `http` or `https`;
   - `http` is allowed only for `localhost`, `127.0.0.1`, `::1`;
   - credentials in URL, query string and fragment are rejected;
   - trailing `/api/v1` is removed.
2. Login with tenant, email, password (password prompt unless `--password` or
   `--api-key`).
3. `POST /auth/api-keys` with name `nexus-toolx-cli@<hostname>` and scopes
   (default `tools:read,tools:execute`). API-key creation is not retried, to
   avoid duplicate keys.
4. Verify the new key with `GET /auth/me` using the `X-API-Key` header.
5. If `--mcp-url` is given, open a real MCP session (initialize + ping +
   `tools/list`) with the official SDK streamable-http client and report tools.
6. Save:
   - `~/.nexus-toolx/credentials.json` (`api_key`, `key_id`, `key_prefix`, mode
     0600 where supported) — contains the key only.
   - `~/.nexus-toolx/config.json` (`api_url`, `mcp_url`, `tenant_slug`, `email`,
     `cloud_connected`, timestamps) — no secrets.
7. If a previous CLI key existed for the same server, revoke it after the new
   key is saved. If saving fails, revoke the newly created key.
8. `--api-key <key>` skips login and creates no new key. It verifies the key and
   resolves the key id by prefix from `/auth/api-keys`.

`disconnect`:
- Calls `DELETE /auth/api-keys/{key_id}` with the stored key.
- On success: deletes `credentials.json` and sets `cloud_connected=false`.
- On failure or unknown key id: keeps credentials and exits 1, unless
  `--force-local` is given; then it clears local credentials, sets
  `revoked=false` and reports that server revocation was not confirmed.

Network retry: bounded exponential backoff (`retries=2`, base 0.4 s, doubling)
for connection errors and HTTP 429/500/502/503/504. Non-retryable errors exit
immediately. No retry for API-key creation.

## 3. Test results

| Scenario | Evidence | Status |
|---|---|---|
| Password login → key creation → `/auth/me` → registry search with key | Real API server on loopback (`api_server` fixture), `test_connect_status_disconnect_real_api` | PASS |
| `connect --mcp-url` real MCP gateway initialize + ping + 9 tools | Real streamable-http gateway subprocess (`mcp_gateway` fixture) | PASS |
| `status` shows connected, email, role, gateway status | Same test, `status --json` | PASS |
| `disconnect` revokes key; old key then gets 401 | Same test | PASS |
| `connect --api-key` existing key, id resolution, disconnect revoke | `test_connect_with_existing_api_key_and_revocation` | PASS |
| Invalid key rejected, no credentials written | Same test | PASS |
| Wrong password: exit 1, auth error, no leak of password, no file written | `test_connect_status_disconnect_real_api` | PASS |
| Revocation ownership (admin/self/member/other tenant/404/idempotent) | `test_api_key_revocation_endpoint_enforces_ownership` | PASS |
| Retry 503 → 200 (2 requests); permanent 500 stops after 3 attempts; unreachable port network error | `test_cloud_retry_backoff_and_bounded_failures` | PASS |
| CLI clean failure on server 500 and unreachable URL | `test_connect_failure_is_clean_and_bounded` | PASS |
| URL security rules (http remote, credentials in URL, bad scheme, query) | `test_cloud_url_security_and_gateway_validation` | PASS |
| Hosted cloud (TLS, public domain) | No deployment available | BLOCKED |
| TLS certificate validation against real hosted server | No hosted endpoint | NOT TESTED |
| Authorized Global Tool invocation with the CLI key | `test_connect_status_disconnect_real_api`: `POST /tools/{calculator_id}/execute` with `X-API-Key` → `status=success`, `output.result=4.0` | PASS |
