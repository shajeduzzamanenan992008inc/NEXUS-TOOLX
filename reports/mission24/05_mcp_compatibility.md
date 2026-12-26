# Mission 24.4 — MCP Real-Client Compatibility

## Environment and clients
- Installed SDK: `mcp==2.4.1` (official Python SDK, `MCPServer` API).
- Claude Desktop, Cursor, VS Code MCP apps: **not installed / not available** → client-app verification **BLOCKED** (configuration files validated only).
- Third-party external MCP servers: none available → **BLOCKED**.
- Real local endpoints exercised: NEXUS MCP server over stdio + Streamable HTTP, official SDK client, NEXUS federation engine.

## Results matrix

| Capability | Status | Evidence |
|---|---|---|
| Config JSON validity (Claude Desktop, Cursor, VS Code) | **PASS** | `test_client_config_files_are_valid_json_and_point_to_nexus_server` validates 3 JSON configs (`config/mcp_clients/`). |
| Stdio server ↔ official SDK client: init, ping, list tools/resources, discover, execute `2+3*4=14.0`, error result, disconnect | **PASS** | `test_real_mcp_sdk_client_stdio_lifecycle` (11.64 s). |
| Federation stdio: register, discover (9 tools, 2 resources, capabilities), ping `ping_ok`, UNTRUSTED block, approved remote execute `7*6=42.0`, revoke wipes credential | **PASS** | `test_federation_real_stdio_discover_execute_health_and_revoke` (29.43 s including cold subprocesses). |
| Streamable HTTP server + official SDK client: initialize, list 9 tools, discover calculator, execute `6*7=42.0`, unknown tool error, fresh reconnect + ping | **PASS** | `test_streamable_http_real_client_lifecycle_and_errors` — real subprocess `main.py mcp --transport streamable-http --host 127.0.0.1 --port <free>`; server startup ~9.9 s cold. |
| Federation over Streamable HTTP: register URL, health ping, discover, capabilities, imported tool UNTRUSTED, forged approval rejected, admin-approved remote execute `8*8=64.0`, revoke | **PASS** | `test_federation_streamable_http_discover_health_approval_and_remote_execute` (3.31 s). |
| SDK bug found and fixed | **PASS (fix verified)** | `streamable_http_client` yields 2 stream objects; pool previously unpacked 3 → fixed in `engines/federation/session_pool.py`. |
| Session termination | **PASS** | SDK sends `DELETE /mcp` (200) on context close; server logs show session creation + deletion; reconnect opens new session. |
| Connection failure / retry / limits | **PASS (unit/design), PARTIAL (live failure)** | Pool uses bounded retries (3 attempts, capped backoff); live tests cover successful connect and invalid tool result; live server-down/restart not separately tested. |
| Claude Desktop app | **BLOCKED** | App unavailable; config-only. |
| Cursor app | **BLOCKED** | App unavailable; config-only. |
| VS Code MCP app | **BLOCKED** | App unavailable; config-only. |
| Third-party external MCP server | **BLOCKED** | No server available. |

## Observed HTTP protocol behavior (from test logs)
- `POST /mcp` initialize → 200 with `Mcp-Session-Id` issued.
- `GET /mcp` SSE stream → 200 for server notifications.
- `POST /mcp` tools/call → 200 (and 202 for notifications).
- `DELETE /mcp` session close → 200.
- Logs show expected reconnect notices (`GET stream disconnected, reconnecting`) handled by SDK.

## Security notes
- Streamable HTTP MCP process has **no built-in per-request auth**; it acts as `NEXUS_API_KEY` principal or default developer context. Bind to `127.0.0.1`/private network or put an authenticated reverse proxy in front. Do not expose publicly.
- `NEXUS_API_KEY` should be a scoped agent/API key; default context is for local use only.
- Remote output is bounded and error results are validated as errors (never fabricated success).

## Limitations
- Stdio/HTTP cold start is ~9–12 s per subprocess in this environment; federation discovery currently closes pooled sessions after discovery, so each later call spawns a fresh process/session. Optimization is a future task.
- List-changed notifications are not subscribed; refresh is manual.
- Claude/Cursor/VS Code remain configuration-only until those apps are available on a test workstation.
