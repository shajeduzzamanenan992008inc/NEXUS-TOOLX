# Lightweight Local Installer and Cloud Connection

The NEXUS TOOLX CLI installs the local MCP bridge into supported AI clients,
checks the installation, and connects the CLI to a NEXUS TOOLX server for
authenticated registry access.

> **Status of `npx nexus-toolx setup`:** the npm launcher package exists in
> `npm/nexus-toolx/` and works when installed from a local tarball. The package
> is **not published** to the npm registry yet (publication is not authorized).
> `npx nexus-toolx setup` from the registry is **BLOCKED** until it is published.
> Use the Python CLI or a local package tarball for now.

## 1. Requirements

| Item | Requirement | Notes |
|---|---|---|
| Python | 3.12 or newer | Required. A checkout virtualenv `.venv` is used automatically. |
| Node.js | 18 or newer | Needed only for the npm launcher. Not needed for the Python CLI. |
| Operating system | Windows, macOS, Linux | Tested on Windows (`win32`). macOS/Linux paths are implemented but **NOT TESTED** live. |
| Docker | Not required | The CLI and bridge never start Docker. |
| WSL | Not required | Not used. |
| Local AI model | Not required | Not downloaded. |
| Network | Local loopback only by default | Cloud connection is optional. |

## 2. Supported AI clients

The installer detects clients on the current machine, shows the proposed change,
backs up the original file, asks for approval, writes atomically, and validates
the result. It never modifies a client it does not support.

| Client | ID | Config file (Windows / macOS / Linux) | Config layout | Integration status |
|---|---|---|---|---|
| Claude Desktop | `claude-desktop` | `%APPDATA%\Claude\claude_desktop_config.json` / `~/Library/Application Support/Claude/claude_desktop_config.json` / `$XDG_CONFIG_HOME/Claude/claude_desktop_config.json` | `mcpServers["nexus-toolx"] = {command, args, env}` | Configuration applied and validated in tests. Actual desktop app **NOT TESTED**. |
| Claude Code | `claude-code` | `~/.claude.json` | `mcpServers["nexus-toolx"] = {type:"stdio", command, args, env}` | Configuration applied and validated in tests. Actual CLI app **NOT TESTED**. |
| Cursor | `cursor` | `~/.cursor/mcp.json` | `mcpServers["nexus-toolx"] = {type:"stdio", command, args, env}` | Configuration applied and validated in tests. Actual editor **NOT TESTED**. |
| VS Code | `vscode` | `%APPDATA%\Code\User\mcp.json` / `~/Library/Application Support/Code/User/mcp.json` / `$XDG_CONFIG_HOME/Code/User/mcp.json` | `servers["nexus-toolx"] = {type:"stdio", command, args, env}` | Configuration applied and validated in tests. Actual editor **NOT TESTED**. |
| Windsurf | `windsurf` | `~/.codeium/windsurf/mcp_config.json` | `mcpServers["nexus-toolx"] = {command, args, env}` | Configuration applied and validated in tests. Actual editor **NOT TESTED**. |
| Gemini CLI | `gemini-cli` | `~/.gemini/settings.json` | `mcpServers["nexus-toolx"] = {command, args, env}` | Configuration applied and validated in tests. Actual CLI app **NOT TESTED**. |

Detection uses existing configuration files, application directories, or
command names on `PATH`. If a client is not detected, `setup` skips it.

The generated entry runs the local bridge over `stdio`:

```json
{
  "nexus-toolx": {
    "type": "stdio",
    "command": "<python executable>",
    "args": ["<repo>/main.py", "mcp", "--transport", "stdio"],
    "env": {
      "DATABASE_URL": "sqlite:///<absolute path to local db>",
      "SANDBOX_WORK_DIR": "<absolute sandbox path>"
    }
  }
}
```

The generated `env` block has **no secrets**. The absolute `DATABASE_URL`
keeps the bridge on the same local registry database when the client starts it
from a different working directory.

## 3. Commands

Run commands from the repository root:

```bash
.venv/Scripts/python.exe main.py <command>
# or, after `pip install -e .`: nexus-toolx <command>
# or with Node: npx --package <nexus-toolx-tarball> nexus-toolx <command>
```

| Command | What it does | Key options |
|---|---|---|
| `setup` | Detect clients, show the plan, back up, apply approved changes, verify the MCP bridge handshake. | `--yes/-y`, `--dry-run`, `--json`, `--client <id>` (repeatable), `--skip-verify` |
| `status` | Show version, detected clients and their entry status, and cloud connection status. | `--json` |
| `connect` | Authenticate to a NEXUS TOOLX server, create a scoped CLI API key, save it, and optionally verify the MCP gateway. | `--url`, `--tenant`, `--email`, `--password`, `--api-key`, `--scopes`, `--mcp-url`, `--timeout`, `--json` |
| `disconnect` | Revoke the stored CLI API key on the server and remove local credentials. | `--force-local`, `--timeout`, `--json` |
| `doctor` | Run environment, client config, bridge handshake, cloud and resource checks. | `--json` |
| `update` | Refresh managed client entries (for example after moving the repo or Python). Does not upgrade Python packages. | `--yes/-y`, `--dry-run`, `--json`, `--client <id>`, `--skip-verify` |
| `uninstall` | Remove only the `nexus-toolx` entry from each client config, then remove CLI state. | `--yes/-y`, `--dry-run`, `--json`, `--purge` |
| `bridge` | Run the lightweight local MCP bridge (existing NEXUS MCP v2 server). | `--transport stdio\|streamable-http`, `--host`, `--port` |

`--version` prints the CLI version (`nexus-toolx 1.0.0-rc.1`).

Exit codes: `0` success (or interactive cancel), `1` operation failed or doctor
found a FAIL, `2` usage error or approval required in non-interactive mode,
`130` interrupted.

Non-interactive use requires `--yes` for `setup`, `update` and `uninstall`.
Without `--yes` and without a terminal, these commands change nothing and exit
with code `2`.

## 4. Installation walkthrough

1. Create the Python environment and install dependencies (existing project setup):
   ```bash
   python -m venv .venv
   .venv/Scripts/python.exe -m pip install -r requirements.txt
   ```
2. Preview the plan:
   ```bash
   .venv/Scripts/python.exe main.py setup --dry-run
   ```
3. Apply with interactive approval (or `--yes` for automation):
   ```bash
   .venv/Scripts/python.exe main.py setup
   ```
   Review the shown entry and answer `y`. Each existing config file is backed up
   to `~/.nexus-toolx/backups/` (or `%USERPROFILE%\.nexus-toolx\backups` on
   Windows) before the change.
4. `setup` starts the real bridge over `stdio`, completes the MCP handshake, and
   lists tools. If this check fails, the configuration change is rolled back.
5. Restart the configured AI client. Then run:
   ```bash
   .venv/Scripts/python.exe main.py doctor
   ```

### npm launcher (local test)

```bash
npm pack ./npm/nexus-toolx
npx --yes --package ./nexus-toolx-1.0.0-rc.1.tgz nexus-toolx setup
```

The launcher finds a NEXUS TOOLX checkout from `NEXUS_TOOLX_ROOT` or the current
directory's parents, then runs `main.py` with the checkout virtualenv Python.
Set `NEXUS_PYTHON` to choose a specific Python executable.

## 5. Local and cloud split

| Local (this machine) | Cloud / server (NEXUS TOOLX API) |
|---|---|
| CLI and installer | Global Tool Registry (`/api/v1/tools`) |
| One MCP bridge process (on demand) | Authenticated tool invocation (`/api/v1/tools/{id}/execute`) |
| Agent configuration and backups | Cloud MCP Gateway endpoint (`/mcp`, streamable-http) |
| Minimal CLI state (`~/.nexus-toolx`) | Multi-AI verification workflow (server side, unchanged) |
| Optional local user tools | Temporary Registry checkpoints (server side, unchanged) |

The CLI does not download large models. It does not route User Dashboard
chatbot requests through Admin AI providers. That isolation is unchanged.

## 6. Authentication and cloud connection

- `connect` uses `POST /api/v1/auth/login` (JWT, transient) and then
  `POST /api/v1/auth/api-keys` to create a scoped API key. Default scopes are
  `tools:read,tools:execute`.
- The password is never stored. The API key is stored in
  `~/.nexus-toolx/credentials.json` with private file permissions (0o600 where
  the OS supports it; on Windows the per-user profile directory protects it).
  Non-secret connection data goes to `~/.nexus-toolx/config.json`.
- API key requests use the `X-API-Key` header.
- `disconnect` calls `DELETE /api/v1/auth/api-keys/{id}` to revoke the key on the
  server, then deletes local credentials. If the server is unreachable, local
  credentials are kept unless you pass `--force-local`. With `--force-local`,
  report `revoked=false` shows that server revocation was not confirmed.
- `--mcp-url` makes `connect` open a real MCP session (initialize + ping) to the
  gateway and report the tool count. Example: `--mcp-url http://127.0.0.1:8765/mcp`.
- Plain `http://` is accepted only for `localhost`, `127.0.0.1` and `::1`.
  Remote servers must use `https://`.
- `connect` prefers an interactive password prompt. `--password` exists for
  automation only and can appear in shell history.

Backend status notes:

- The REST API exists and is tested. A public cloud deployment (host, TLS,
  domain) does not exist in this environment, so connecting to a hosted cloud
  instance is **BLOCKED**. Connecting to a locally running server is verified.
- The MCP streamable-http gateway is served by `main.py mcp --transport
  streamable-http --host 127.0.0.1` (default port 8765, path `/mcp`). It does not
  enforce per-request bearer authentication yet. The bridge refuses non-loopback
  hosts and requires `NEXUS_API_KEY` in the process environment for HTTP mode.
- A stdio-to-cloud MCP proxy bridge is not implemented yet.

## 7. Local MCP bridge

- `nexus-toolx bridge --transport stdio` runs the existing official MCP v2
  server (`integrations/mcp_server.py`, `mcp==2.4.1`). It supports initialize,
  `tools/list`, `tools/call`, resources, error results, and clean shutdown.
- `--transport streamable-http` is allowed only on a loopback host
  (`127.0.0.1`, `localhost`, `::1`) and requires `NEXUS_API_KEY`. Other hosts are
  refused with exit code `2`.
- One process per client session. No daemon or background worker is started.
- Tool authorization uses the existing NEXUS RBAC, approval and secure execution
  paths.

## 8. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `No supported AI client was detected` | No known client config, app directory, or command was found. | Install or open the client once, or check the paths in section 2. |
| `Approval is required; re-run with --yes` | Non-interactive run without `--yes`. | Re-run with `--yes`, or use `--dry-run` to preview. |
| `Invalid configurations were left untouched` | A client config is not valid JSON or has an invalid root key. | Fix the JSON by hand, then run `setup` again. |
| `MCP bridge verification: FAIL` | Python/database error in the bridge subprocess. | Run `doctor`; check `DATABASE_URL` and installed requirements. |
| `Plain http is allowed only for localhost` | Remote `--url` used `http://`. | Use `https://` for remote servers. |
| `Invalid or revoked API key` | Key was revoked or expired. | Run `connect` again, or create a new key in the dashboard. |
| `Cannot reach http://...` | Server not running or wrong URL. | Start the API server (`main.py api`) and check `--url`. |
| Windows `python` not found from npm launcher | No virtualenv or Python on `PATH`. | Set `NEXUS_PYTHON` or `NEXUS_TOOLX_ROOT`. |
| Cloud connection `FAIL` in doctor | Server unreachable or key revoked. | Check the server; run `connect` again. |

## 9. Uninstall

```bash
.venv/Scripts/python.exe main.py uninstall --dry-run
.venv/Scripts/python.exe main.py uninstall
```

Uninstall removes only the `nexus-toolx` entry from each managed client config.
It backs up the file before the change, validates the result, and removes CLI
state files (`config.json`, `credentials.json`, `install.json`). It does not
delete repository files, databases, tools, or unrelated client settings.
Configuration backups stay in `~/.nexus-toolx/backups/` unless you add `--purge`.

## 10. Security and privacy

- No hardcoded secrets. Generated client entries contain no keys.
- Passwords and API keys are never printed. Reports show only the key id/prefix.
- Backups are written before every change. Writes use a temp file in the same
  directory and `os.replace`.
- If a write or validation fails, all changes from that run are rolled back.
- Existing invalid configs are reported and left untouched.
- Only approved changes are applied. Rejection changes nothing.
- The HTTP bridge is loopback-only and requires `NEXUS_API_KEY`.
- The API key revocation endpoint lets admins revoke keys in their tenant and
  lets users revoke only their own keys. Cross-tenant attempts return 403.
- Logs go to stderr. JSON reports go to stdout.

## 11. Resource requirements and measurements

Measured on the target 4 GB RAM Windows machine (4 logical CPUs, Python 3.12.16,
518 MB RAM available during the run). Reproduce with:

```bash
.venv/Scripts/python.exe scripts/measure_installer_resources.py
```

| Operation | Peak RSS (full process tree) | Wall time |
|---|---|---|
| `status --json` | 40.8 MB | 2.50 s (first run) |
| `setup --dry-run --json` | 40.5 MB | 1.47 s |
| `setup --yes --skip-verify --json` | 40.6 MB | 1.61 s |
| `uninstall --yes --purge --json` | 40.5 MB | 1.54 s |
| `doctor --json` (includes real bridge handshake) | 201.6 MB | 11.11 s |
| Bridge over `stdio`, idle after startup | 111.9 MB | 4.41 s CPU during startup |

Disk usage: installer package 76.3 KB, `main.py` 6.3 KB, npm launcher 3.7 KB,
CLI state directory after setup 728 bytes.

No speedups are claimed beyond these measured runs. `main.py` uses lazy imports
so installer commands do not load FastAPI or the MCP SDK.

## 12. Known limitations

- npm registry publication is not done; `npx nexus-toolx setup` from the registry
  is BLOCKED.
- Real desktop/editor clients were not launched. Client entries are validated as
  configuration files only.
- macOS and Linux detection paths were not tested on those systems.
- Hosted cloud deployment (TLS, domain, credentials) is unavailable here.
- The HTTP MCP gateway has no per-request authentication yet.
- `update` refreshes local client configuration only. It does not upgrade Python
  packages or the repository.
- A stdio-to-cloud MCP proxy bridge is not implemented.
