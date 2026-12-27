# MCP Client Configuration & Compatibility

NEXUS TOOLX exposes an official MCP v2 server (`mcp==2.4.1`) over `stdio` and
`streamable-http`, and includes a federation client for connecting external MCP
servers through the same SDK.

For automated client detection, backup, approval and configuration, use the
installer CLI: see [Lightweight Installer & Cloud Connection](install.md)
(`main.py setup`, `status`, `doctor`, `uninstall`).

## Verified compatibility status

| Target | Transport | Status | Evidence |
|---|---|---|---|
| NEXUS MCP server | `stdio` | **VERIFIED** | Real official SDK `ClientSession` subprocess test: initialize, ping, list tools/resources, discover tool, execute `nexus.math.calculator` (2+3*4 = 14.0), unknown-tool error result, clean disconnect (`tests/test_mission23_mcp_client.py`). |
| NEXUS federation client | `stdio` | **VERIFIED** | Real subprocess connection through `McpSessionPool`: capability sync (9 tools, 2 resources), `ping_ok` health check, approved remote tool execution through `SecureExecutionEngine`, credential wipe on revoke. |
| NEXUS MCP server | `streamable-http` | **IMPLEMENTED, NOT TESTED LIVE** | Transport path starts via `main.py mcp --transport streamable-http`; no live HTTP client round-trip was run in this environment. |
| NEXUS federation client | `streamable-http` | **IMPLEMENTED, NOT TESTED LIVE** | SDK client path exists with bearer auth; SSRF endpoint validation is tested; no live remote server was available. |
| Claude Desktop | `stdio` | **CONFIGURATION-ONLY** | Copyable config in `config/mcp_clients/claude_desktop_config.json`. The actual desktop app was not run in this environment. |
| Cursor | `stdio` | **CONFIGURATION-ONLY** | Copyable config in `config/mcp_clients/cursor_mcp.json`. The actual editor was not run in this environment. |
| VS Code MCP | `stdio` | **CONFIGURATION-ONLY** | Copyable config in `config/mcp_clients/vscode_mcp.json`. The actual editor was not run in this environment. |

Do not treat **CONFIGURATION-ONLY** as verified compatibility with the client app.
Only the NEXUS server + official SDK client over `stdio` was verified end to end.

## Server setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\python.exe
# Unix:    .venv/bin/python
pip install -r requirements.txt
copy .env.example .env   # or: cp .env.example .env
.venv/Scripts/python.exe main.py init-db
```

Start the server:

```bash
# stdio (used by desktop/editor clients)
.venv/Scripts/python.exe main.py mcp --transport stdio

# streamable-http
.venv/Scripts/python.exe main.py mcp --transport streamable-http
```

### Authentication

- **Recommended:** create a scoped API key through `POST /api/v1/auth/api-keys`
  and set `NEXUS_API_KEY` in the client configuration.
- When `NEXUS_API_KEY` is empty, the stdio server uses a local default-tenant
  principal (role MEMBER with developer read/execute scopes). Use a key for any
  shared or production deployment.

## Exposed MCP capabilities

Tools:
- `nexus_discover_tools` — search the tenant-isolated tool registry
- `nexus_recommend_tools` — recommend approved tools for an intent
- `nexus_execute_tool` — execute a registered tool through the secure executor
- `nexus_create_tool` — create, audit, sandbox-test and register a tool
- `nexus_memory_store` / `nexus_memory_search` — secret-blocked, tenant-isolated memory
- `nexus_orchestrate` — central cognitive orchestrator
- `nexus_multi_agent_run` — bounded multi-agent analysis
- `nexus_research_add` — store an evidence source

Resources:
- `nexus://engines/catalog` — all 30 intelligence engines
- `nexus://system/status` — live tenant/engine summary

## Copyable client configurations

Replace `C:/absolute/path/to/NEXUS-TOOLX` with your checkout path (use `/` or
escaped `\\` on Windows, absolute paths on Unix) and replace placeholder
secrets. Full JSON files are in `config/mcp_clients/`.

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "nexus-toolx": {
      "command": "C:/absolute/path/to/NEXUS-TOOLX/.venv/Scripts/python.exe",
      "args": ["C:/absolute/path/to/NEXUS-TOOLX/main.py", "mcp", "--transport", "stdio"],
      "env": {
        "DATABASE_URL": "sqlite:///C:/absolute/path/to/NEXUS-TOOLX/data/nexus_toolx.db",
        "NEXUS_API_KEY": "nx_replace_with_scoped_api_key",
        "ENCRYPTION_KEY": "replace_with_production_fernet_key",
        "JWT_SECRET": "replace_with_random_secret_at_least_32_chars"
      }
    }
  }
}
```

### Cursor (`cursor_mcp.json`)

```json
{
  "mcpServers": {
    "nexus-toolx": {
      "type": "stdio",
      "command": "C:/absolute/path/to/NEXUS-TOOLX/.venv/Scripts/python.exe",
      "args": ["C:/absolute/path/to/NEXUS-TOOLX/main.py", "mcp", "--transport", "stdio"],
      "env": {
        "DATABASE_URL": "sqlite:///C:/absolute/path/to/NEXUS-TOOLX/data/nexus_toolx.db",
        "NEXUS_API_KEY": "nx_replace_with_scoped_api_key"
      }
    }
  }
}
```

### VS Code MCP (`vscode_mcp.json`)

```json
{
  "servers": {
    "nexus-toolx": {
      "type": "stdio",
      "command": "C:/absolute/path/to/NEXUS-TOOLX/.venv/Scripts/python.exe",
      "args": ["C:/absolute/path/to/NEXUS-TOOLX/main.py", "mcp", "--transport", "stdio"],
      "env": {
        "DATABASE_URL": "sqlite:///C:/absolute/path/to/NEXUS-TOOLX/data/nexus_toolx.db",
        "NEXUS_API_KEY": "nx_replace_with_scoped_api_key"
      }
    }
  }
}
```

For streamable-http, run the server and point the client at the streamable
endpoint configured by `mcp_streamable_path` (default `/mcp`). Node-based
clients can use a `npx mcp-remote http://127.0.0.1:8000/mcp` bridge, but that
bridge path is **not tested** here.

## Expected error behavior

- Unknown tool names return an MCP error result (`Unknown tool: ...`, `is_error=True`), never a fake success.
- `nexus_execute_tool` on an UNTRUSTED, revoked, or quarantined tool is blocked by `SecureExecutionEngine` and logged as a security event.
- Invalid input fails JSON-Schema validation.
- External federated MCP tools are imported as `UNTRUSTED` until reviewed and approved.

## Federation client (external MCP servers)

Register a connection through `POST /api/v1/federation/connections`:

```json
{
  "name": "my-remote-server",
  "transport": "stdio",
  "endpoint": "C:/path/to/python.exe",
  "stdio_args": ["C:/path/to/server.py"],
  "stdio_env": {"SOME_TOKEN": "..."}
}
```

Then `POST /api/v1/federation/connections/{id}/discover` to sync tools/resources/prompts,
`POST /api/v1/federation/connections/{id}/health` to ping, and
`POST /api/v1/federation/connections/{id}/revoke` to disable and wipe credentials.
`stdio_env` values are encrypted at rest (Fernet) and never returned by the API.
Federated tools execute through `SecureExecutionEngine` only after approval and
route back to the external server over the pooled MCP session.
