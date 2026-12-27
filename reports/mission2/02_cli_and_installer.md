# Mission 2 — 02 CLI and Installer

## 1. Commands implemented

All commands are real and wired in `main.py` through `nexus_installer/cli.py`.
`--version` prints `nexus-toolx 1.0.0-rc.1`.

| Command | Advertised action | Implementation |
|---|---|---|
| `setup` | Detect clients, show plan, request approval, back up, apply, validate, verify bridge handshake, roll back on failure | `cmd_setup` + `agents.plan_setup` + `agents.apply_plans` + `bridge.verify_local_bridge` |
| `status` | Local install, client entry state, cloud connection and MCP gateway state | `cmd_status` (reads real files and calls `/auth/me` when connected) |
| `connect` | Login or API key, create scoped key, optional MCP gateway check, save state | `cmd_connect` |
| `disconnect` | Revoke key on server, clear local credentials | `cmd_disconnect` |
| `doctor` | Python, project files, state dir, DB, client configs, real bridge handshake, cloud, resources | `cmd_doctor` |
| `update` | Recompute managed entries, back up, apply, validate, verify; compare server version | `cmd_update` |
| `uninstall` | Remove only `nexus-toolx` entries with backup/validation; delete CLI state; optional `--purge` of backups | `cmd_uninstall` |
| `bridge` | Run the existing NEXUS MCP v2 server (stdio default, loopback-only HTTP with `NEXUS_API_KEY`) | `cmd_bridge` → `nexus_installer.bridge.run_bridge` |

Common options: `--json`, `--dry-run` (setup/update/uninstall), `--yes/-y`,
`--client <id>` (setup/update), `--skip-verify` (setup/update).

Exit codes: `0` success/cancel, `1` failure, `2` usage or approval required in
non-interactive mode, `130` interrupt.

## 2. npm package and `npx nexus-toolx setup`

- Created `npm/nexus-toolx/` (name `nexus-toolx`, version `1.0.0-rc.1`, bin
  `nexus-toolx`, engines Node >=18, zero npm dependencies).
- The launcher finds a NEXUS TOOLX checkout (`NEXUS_TOOLX_ROOT` or parents of
  cwd), then runs `main.py` with the checkout `.venv` Python, `NEXUS_PYTHON`, or
  system Python 3.
- `npm view nexus-toolx version` → `E404 Not Found` (package not published).
- `npm pack ./npm/nexus-toolx` → `nexus-toolx-1.0.0-rc.1.tgz` (1702 bytes).
- `npx --yes --package <tarball> nexus-toolx --version` → `nexus-toolx 1.0.0-rc.1`,
  exit code 0.
- `npx --yes --package <tarball> nexus-toolx setup --dry-run --client cursor
  --skip-verify` with isolated temp home → exit code 0, printed the proposed
  Cursor entry (`stdio`, checkout Python, `main.py mcp --transport stdio`).

| Item | Status |
|---|---|
| Python CLI commands | PASS |
| npm package tarball + local `npx --package <tgz>` launcher | PASS |
| Register-based `npx nexus-toolx setup` | BLOCKED (npm publication not authorized) |

## 3. Non-interactive and interactive behavior

- Interactive: `setup`, `update`, `uninstall` print the plan and ask `[y/N]`.
- Non-interactive without `--yes`: no changes, exit code 2, clear message.
- `--yes`: applies without prompt (automation).
- `--dry-run`: prints the plan and changes nothing, exit code 0.
- Interactive rejection: "Cancelled. No changes were made.", exit code 0.

## 4. Files

Created:
- `nexus_installer/__init__.py`, `paths.py`, `agents.py`, `cloud.py`, `bridge.py`, `cli.py`
- `npm/nexus-toolx/package.json`, `npm/nexus-toolx/bin/nexus-toolx.js`, `npm/nexus-toolx/README.md`
- `tests/test_mission2_installer.py`
- `scripts/measure_installer_resources.py`
- `docs/install.md`
- `reports/mission2/*`

Modified:
- `main.py` — removed fake `_cmd_setup` stub, added `--version`, installer
  subcommands, and lazy imports of heavy modules.
- `pyproject.toml` — added `nexus_installer*` to packaged modules.
- `execution/permissions/auth.py` — added `revoke_api_key`, fixed API key expiry
  timezone comparison.
- `api/app.py` — fixed pre-existing chatbot string syntax error, added
  `DELETE /api/v1/auth/api-keys/{key_id}`.
- `README.md`, `docs/mcp_clients.md` — installer links and quick start.
