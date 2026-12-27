# Mission 2 — 04 Lightweight Local MCP Bridge

## 1. Design

The bridge reuses the existing official MCP SDK v2 server
(`integrations/mcp_server.py`, `mcp==2.4.1`). It adds no second protocol
implementation and no daemon.

`nexus-toolx bridge` (`nexus_installer/bridge.py:run_bridge`):
- `--transport stdio` (default): runs `run_mcp_server("stdio")`. The client owns
  the process; it exits when the client disconnects.
- `--transport streamable-http`: accepted only for loopback hosts
  (`127.0.0.1`, `localhost`, `::1`). Any other host is refused with exit code 2
  and a clear message. Requires `NEXUS_API_KEY` in the process environment;
  missing key → exit code 2. One process serves many sessions through the SDK.

Auth and authorization come from the existing server:
- With `NEXUS_API_KEY`, `_resolve_mcp_principal` authenticates the key (RBAC,
  scopes, tenant).
- Without a key, stdio uses the local default-tenant principal (existing
  behavior).
- Tool execution goes through the existing approval and secure execution
  engine.

## 2. Protocol compatibility test results

Tests in `tests/test_mission2_installer.py`:

| Check | Method | Status |
|---|---|---|
| stdio initialize + server identity | Official SDK `ClientSession` + `stdio_client` against `main.py bridge --transport stdio` | PASS (`server_info.name == nexus-toolx`) |
| stdio ping | `session.send_ping()` | PASS |
| Tool discovery | `session.list_tools()` → 9 tools incl. `nexus_discover_tools`, `nexus_execute_tool` | PASS |
| Tool invocation | `nexus_discover_tools` → calculator id; `nexus_execute_tool` 2+3*4 → `14.0` | PASS |
| Error handling | Unknown tool name returns error result | PASS |
| Graceful shutdown | After session close, no `main.py ... bridge` process remains | PASS |
| HTTP bridge host guard | `0.0.0.0` and `192.168.1.10` refused (exit 2) | PASS |
| HTTP bridge missing key guard | `127.0.0.1` without key refused (exit 2) | PASS |
| HTTP bridge live start with `NEXUS_API_KEY` | Not run through `bridge` command | NOT TESTED |
| Streamable-http gateway session | `connect --mcp-url` against real `main.py mcp --transport streamable-http` on loopback: initialize + ping + 9 tools | PASS |
| Per-request authentication on HTTP MCP gateway | Server currently resolves identity from process environment (`NEXUS_API_KEY`), not per request. No bearer middleware exists. | NOT TESTED / IMPLEMENTED, GAP |
| stdio-to-cloud MCP proxy bridge | Not implemented (no hosted cloud gateway, no per-request auth yet) | NOT IMPLEMENTED |

## 3. Resource behavior

Measured with `scripts/measure_installer_resources.py`:
- One idle stdio bridge process tree: 111.9 MB RSS on Windows with Python 3.12.16.
- No background children other than the virtualenv Python trampoline (the venv
  `python.exe` starts the base interpreter as one child on this machine).
- Terminates cleanly on stop/close.

Limitations:
- The bridge loads the existing MCP server and its engines; it is not a minimal
  separate server. See `07_resource_measurements.md` for figures.
- `NEXUS_API_KEY` for the HTTP bridge is read by the server process at call
  time; per-user or per-request keys for multiple remote clients are not
  supported yet.
