# Mission 32.1 — 06 Rate Limit Verification

## Result

- **Implementation and in-process verification: PASS** (14 behavioral tests).
- **Live Redis/Valkey distributed verification: BLOCKED** — no Redis or Valkey server/binary is installed on this host and `MCP_RATE_LIMIT_REDIS_URL` / `REDIS_URL` / `VALKEY_URL` are unset.

## Test execution

`tests/test_mission32_rate_limiting.py` contains **14 test functions**, all executed in the final targeted run (`scratchpad/m321_targeted_final.log`):

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
...
EXIT:0
```

The targeted run collected 85 tests (81 passed + 4 PostgreSQL skips), exit 0; the 4 skips are in `tests/test_mission32_postgresql_integration.py`, none in the rate-limit file. The final full suite (236 items = 232 passed + 4 skipped, exit 0) also passed all 14 rate-limit tests; full-suite evidence is in `04_FULL_REGRESSION.md`.

## Tests (14)

1. `test_policy_validation_rejects_invalid_and_unknown_fields`
2. `test_memory_limiter_enforces_user_agent_session_tool_and_global_limits`
3. `test_burst_limit_applies_extra_capacity_but_still_enforces_window`
4. `test_concurrent_requests_cannot_bypass_limit` (32-thread barrier)
5. `test_concurrency_lease_blocks_inflight_and_releases`
6. `test_session_recreation_and_credential_rotation_do_not_bypass_user_limit`
7. `test_tool_alias_variants_share_bucket_and_cannot_bypass_limits`
8. `test_identity_resolution_uses_only_verified_principal`
9. `test_http_middleware_returns_429_retry_after_and_ignores_spoofed_headers`
10. `test_server_middleware_covers_stdio_tool_calls_and_skips_http_duplicates`
11. `test_real_mcp_tool_execution_route_is_rate_limited`
12. `test_redis_unavailable_falls_back_safely_or_fails_closed`
13. `test_denial_is_audited_to_security_events`
14. `test_admin_policy_api_configuration_and_rbac`

## Verified controls (14 tests)

- policy validation rejects zero/boolean limits, invalid fallback modes, unknown fields, invalid burst multiplier, and impossible concurrency bounds;
- memory limiter enforces `per_user`, `per_agent`, `per_session`, `per_tool`, and `global_limit` across independent buckets;
- burst multiplier applies bounded extra capacity while the window limit remains enforced;
- a 32-thread concurrent barrier test cannot exceed the user/session/tool limit;
- concurrency leases block in-flight excess and release correctly;
- session recreation and credential rotation do not reset the verified per-user bucket;
- **tool alias bypass test:** case, whitespace, and control-character alias variants (`NEXUS_DISCOVER_TOOLS`, ` Nexus Discover Tools `, `nexus\tdiscover\ntools`) normalize into the same canonical per-tool bucket (`mcp:tool:tenant-1:nexus_discover_tools`); the HTTP JSON-RPC body parser (`extract_mcp_request_targets`) resolves alias spellings to the same controlled target; switching to another tool name and another credential still hits the verified per-user bucket (`mcp:user:tenant-1:alias-user`) and cannot bypass it;
- trusted identity comes only from the authenticated `Principal`; missing/incomplete principals fail closed; client-supplied headers cannot select another user/agent/tenant/session;
- HTTP middleware returns a real HTTP 429 with a numeric `Retry-After` header and ignores spoofed identity headers;
- the protocol/direct-call wrapper covers stdio/direct in-process MCP tool calls and skips duplicate counting for HTTP requests already enforced by middleware;
- the real MCP tool execution route is rate limited;
- unavailable Redis falls back safely only where policy allows it (non-production `memory`) and fails closed when configured for `fail_closed`/production;
- denials are written to `SecurityEvent` audit rows;
- admin policy API (`GET`/`PUT /api/v1/admin/rate-limits`) enforces RBAC (ADMIN update; ADMIN/OPERATOR read) and persists validated policy with audit.

## Code inspection evidence

- `integrations/rate_limit.py`:
  - `resolve_trusted_identity()` builds identity only from verified `Principal` fields; `UNTRUSTED_IDENTITY_HEADERS` lists `x-user-id`, `x-agent-id`, `x-tenant-id`, `x-session-id`, `mcp-session-id`, `x-forwarded-for`, `x-real-ip`, `forwarded`, `x-api-key`;
  - `normalize_tool_name()` lower-cases, strips, and collapses whitespace/control/unsafe characters into bounded bucket names (`[a-z0-9._:-]`, max 128), so alias spellings share the same bucket;
  - `MemoryRateLimitStore`: lock-protected token buckets and concurrency leases;
  - `RedisRateLimitStore`: `_ACQUIRE_LUA` atomically checks/updates all rate buckets and concurrency ZSET leases in one Lua `eval`, returns a retry delay on denial, and `_RELEASE_LUA` removes lease members; `valkey://` URLs are normalized to `redis://`;
  - explicit `fallback_mode` (`memory` allowed outside production, `fail_closed` always) with production fail-closed behavior, backend status reporting, and denial audit records;
  - `extract_mcp_request_targets()` parses JSON-RPC methods and `params.name` / resource URIs, normalizing tool aliases.
- `integrations/rate_limit_middleware.py`:
  - `MCPRateLimitMiddleware` wraps the Streamable HTTP Starlette app (ASGI), verifies the bearer token through `NexusTokenVerifier`, replays the buffered body, emits JSON-RPC error `-32029` with HTTP 429 and `Retry-After`, and sets `rate_limit_context` so the tool layer does not double-count;
  - `MCPRateLimitServerMiddleware` covers stdio/direct protocol methods; tool calls are enforced in the wrapped `server.call_tool`.
- `integrations/mcp_server.py`: wires both middlewares, wraps `server.call_tool`, and runs HTTP through `create_mcp_http_app(...)`.
- `api/rate_limits.py` + `api/app.py`: admin policy router mounted at `/api/v1`.
- Policy file `config/mcp_rate_limits.json` (defaults: per-user 300, per-agent 300, per-session 180, per-tool 120, global 1200 per 60 s; concurrency 8/32; lease 30 s; fallback `memory`; audit denials true).
- MCP SDK installed (`mcp` package) uses exact-name tool lookup: `mcp/server/mcpserver/tools/tool_manager.py:31-33` defines `get_tool(self, name)` returning `self._tools.get(name)`. The gateway therefore normalizes alias spellings before bucket selection in both the HTTP parser and call wrapper; aliases share the canonical bucket even though the SDK executes only exact registered names.

## Blocked live check

`redis-server`, `redis-cli`, `valkey-server`, and `valkey-cli` are all MISSING (`Get-Command` checks); the `redis` Python package presence is not a live server. The Lua scripts were never evaluated against a live Redis/Valkey instance, so distributed multi-process coordination remains unverified live. To clear: set `MCP_RATE_LIMIT_REDIS_URL` (and `MCP_RATE_LIMIT_FALLBACK_MODE=fail_closed` for the production check) to a real Redis/Valkey endpoint and run a live distributed concurrency test; until then report live Redis/Valkey as **BLOCKED**, not verified.
