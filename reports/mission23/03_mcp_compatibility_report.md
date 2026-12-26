# Mission 23 — MCP Compatibility Report

## Remediated defects
1. **Session pool could not connect** — `engines/federation/session_pool.py` used `anext()` on `@asynccontextmanager` and never entered `ClientSession`'s async context.
   - Fix: enter transport context with `__aenter__()`, enter `ClientSession` context, initialize, tear down session context then transport context in the same task; removed `anyio.wait_for` wrappers that caused cross-task cancel-scope errors and 5s stalls.
2. **External MCP tools not executable** — `SecureExecutionEngine` had no external MCP path and `ToolRegistryRecord` did not store `origin_ref`.
   - Fix: `registry/service.py` stores `origin_ref` in `compatibility` JSON (no schema migration); executor falls back to `ToolProvenance`; new `engines/federation/bridge.py` invokes the pooled SDK client with timeout and normalizes results/errors; executions recorded with `sandbox_mode="external_mcp"`.
3. **Plaintext stdio env secrets** — federation stored `stdio_env` values unencrypted.
   - Fix: values are Fernet-encrypted at rest (`env_encrypted: true`), decrypted only in the pool when spawning the child process.
4. **No health endpoint for external MCP** — added `POST /api/v1/federation/connections/{id}/health` and dashboard button.
5. **Discovery did not expose capability negotiation evidence** — discovery now returns and stores `server_info` and `server_capabilities`.
6. **No real client lifecycle test** — added real subprocess tests using the official SDK.

## Verified compatibility

| Capability | Status | Evidence |
|---|---|---|
| NEXUS MCP server `stdio` — initialize, ping, list tools/resources, discover, execute, error result, disconnect | **VERIFIED** | `test_real_mcp_sdk_client_stdio_lifecycle` PASS: official `ClientSession` → subprocess `main.py mcp --transport stdio`; `nexus_execute_tool` returned 14.0; unknown tool returned error result. |
| Federation client `stdio` — register, discover (9 tools, 2 resources), capability data, ping health, remote execute, revoke | **VERIFIED** | `test_federation_real_stdio_discover_execute_health_and_revoke` PASS: imported tools UNTRUSTED; UNTRUSTED execution blocked; approved tool executed remotely `7*6=42.0` via external MCP; `ping_ok`; revoke wiped credential. |
| MCP client config files | **VERIFIED (JSON validity + NEXUS command refs)** | `test_client_config_files_are_valid_json_and_point_to_nexus_server` PASS for 3 config files. |
| Streamable-HTTP server/client | **IMPLEMENTED, NOT TESTED LIVE** | Code path present; no live HTTP round-trip performed. |
| Claude Desktop | **CONFIGURATION-ONLY** | Config file provided; app not run. |
| Cursor | **CONFIGURATION-ONLY** | Config file provided; app not run. |
| VS Code MCP | **CONFIGURATION-ONLY** | Config file provided; app not run. |
| Third-party external MCP servers | **NOT TESTED** | No external server available in environment. |

## Known limitations
- Pool is process-local; multi-worker deployments need a shared broker.
- `discover_remote_tools` closes pooled sessions after discovery; subsequent tool calls open a new session (and a fresh stdio child process).
- Cold stdio connection observed at ~8.5–8.9s per spawn in this environment (Python import + bootstrap cost), not yet optimized.
- List-changed notifications are not subscribed; refresh is manual/re-discover.
- Pagination implemented for `list_tools` (cursor, cap 5000); list_resources/list_prompts are single-page.
