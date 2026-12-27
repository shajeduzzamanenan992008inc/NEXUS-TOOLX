# Mission 2 — 03 Agent Auto-Detection and Configuration

## 1. Supported clients

Each client has its own specification in `nexus_installer/agents.py`
(`CLIENT_SPECS`). Formats differ by client; the installer does not assume one
shared format.

| Client | ID | Root key | Entry type field | Detection |
|---|---|---|---|---|
| Claude Desktop | `claude-desktop` | `mcpServers` | none | Config file or `Claude` app dir |
| Claude Code | `claude-code` | `mcpServers` | `"stdio"` | `~/.claude.json`, `~/.claude` dir, or `claude` command |
| Cursor | `cursor` | `mcpServers` | `"stdio"` | `~/.cursor/mcp.json`, `~/.cursor` dir, or `cursor` command |
| VS Code | `vscode` | `servers` | `"stdio"` | User `mcp.json`, `Code/User` dir, or `code` command |
| Windsurf | `windsurf` | `mcpServers` | none | `~/.codeium/windsurf/mcp_config.json`, dir, or `windsurf` command |
| Gemini CLI | `gemini-cli` | `mcpServers` | none | `~/.gemini/settings.json`, `~/.gemini` dir, or `gemini` command |

Platform-specific config paths:
- Windows: `%APPDATA%\Claude\...`, `%APPDATA%\Code\User\mcp.json`.
- macOS: `~/Library/Application Support/Claude/...`,
  `~/Library/Application Support/Code/User/mcp.json`.
- Linux: `$XDG_CONFIG_HOME/Claude/...`, `$XDG_CONFIG_HOME/Code/User/mcp.json`.

## 2. Safety flow implemented

For each detected client, in order:
1. Detect installation (config file, app directory, or command on `PATH`).
2. Read and validate JSON (`root must be an object`; root key must be an object
   when present). Invalid configs are reported as `invalid` and left untouched.
3. Build the proposed entry (`command`, `args`, `env`, optional `type`).
4. Show the plan before writing.
5. Request explicit approval (`[y/N]`, `--yes`, or fail-closed non-interactive).
6. Back up an existing file to `~/.nexus-toolx/backups/<timestamp>-<client>-<name>`.
7. Write atomically: temp file in the same directory, `fsync`, `os.replace`.
8. Re-read and validate that the written entry matches the proposed entry.
9. On any write/validation failure, roll back every change from that run
   (restore backups; delete files that did not exist before).
10. If `setup` bridge verification fails, roll back all applied configs and do
    not record install state.

Extra behavior:
- Existing unrelated keys and other MCP servers are preserved.
- Re-running `setup` with the same entry is a no-op (`unchanged`/`up_to_date`).
- `update` replaces only outdated entries and backs up first.
- `uninstall` removes only the `nexus-toolx` key; it never deletes the config
  file or other entries.

## 3. Generated entry

```json
{
  "type": "stdio",
  "command": "<sys.executable>",
  "args": ["<repo>/main.py", "mcp", "--transport", "stdio"],
  "env": {
    "DATABASE_URL": "sqlite:///<absolute repo data path>",
    "SANDBOX_WORK_DIR": "<absolute sandbox path>"
  }
}
```

No secrets are placed in the client configuration. Absolute paths keep the
bridge on the same local database when the client starts it from another
directory. `type` is present only for VS Code, Cursor and Claude Code.

## 4. Compatibility status

| Client | Config detection / write / validate | Actual client application |
|---|---|---|
| Claude Desktop | PASS (tests with temp paths) | NOT TESTED (app not launched) |
| Claude Code | PASS | NOT TESTED (app not launched) |
| Cursor | PASS | NOT TESTED (app not launched) |
| VS Code | PASS | NOT TESTED (app not launched) |
| Windsurf | PASS | NOT TESTED (app not launched) |
| Gemini CLI | PASS | NOT TESTED (app not launched) |

Platform paths: Windows PASS in tests; macOS/Linux path functions verified by
unit test, real filesystem runs on those systems NOT TESTED.
