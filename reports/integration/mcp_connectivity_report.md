# MCP Connectivity Report (Mission 21 §5/§6/§17)

**Status: PARTIALLY_CONNECTED → CONNECTED (server side verified; client-side e2e pending live server).**

## Verified (evidence from `main.py integration-audit` + `integration-test`)
- **NEXUS official MCP v2 server** (`integrations/mcp_server.py`, mcp==2.4.1):
  - Builds in-process; `list_tools()` returns 9 tools (`nexus_discover_tools`,
    `nexus_recommend_tools`, `nexus_execute_tool`, `nexus_create_tool`,
    `nexus_memory_store`, `nexus_memory_search`, `nexus_orchestrate`,
    `nexus_multi_agent_run`, `nexus_research_add`); 2 resources
    (`nexus://engines/catalog`, `nexus://system/status`).
  - **Test A equivalent (in-process):** discovery → `nexus_execute_tool`
    (`nexus.math.calculator`, `2+3*4`) → result `14.0`, `status=success`,
    governed by `SecureExecutionEngine` + RBAC + audit. Verified twice
    (idempotent repeated runs).
  - Auth: `NEXUS_API_KEY` (API-key auth, scoped) or bootstrap-admin fallback
    (read-only MEMBER + DEVELOPER scopes). Transport: stdio / streamable-http.
- **MCP client side — Federation Engine** (`engines/federation/engine.py`):
  - Register (SSRF-blocked: metadata IPs, link-local, shell metacharacters in
    stdio commands), discover via `mcp.ClientSession` streamable-http, import
    tools as `UNTRUSTED` project-scope registry records, revoke (credential
    wipe + audit). Health statuses tracked on `mcp_connections`.
  - **Limitations (mission §5/§6 gaps, honest):** on-demand connection only —
    no stdio-client support, no connection pool, no background health loop,
    no reconnect/backoff, no `list_changed` capability handling, no pagination
    on `list_tools`. These are the highest-priority Phase 21.2 repairs.

## Not verified (BLOCKED, requires live target)
- Discovery against an actual external MCP server (no server available in this
  environment; federation code path is unit-reachable but unexecuted end-to-end).
- Multi-server isolation (Test B) — needs ≥2 live MCP servers.

## Legacy / foreign MCP clients (documented, NOT merged)
- `core/mcp_manager.py` (hand-rolled JSON-RPC, OMEGA NEXUS PRIME legacy; config in user app dir).
- `actions/playwright_mcp_client.py`, `actions/rea_mcp_client.py` (npx stdio clients, legacy).
- `.codex-plugin/mcp.json` references `./scripts/plugin-mcp-launcher.mjs` — script exists
  under `scripts/` (REA ecosystem).
Per mission preservation rules these are inventoried in `component_inventory.md` and left
untouched; the mainline integration point is the MCP server + federation engine.
