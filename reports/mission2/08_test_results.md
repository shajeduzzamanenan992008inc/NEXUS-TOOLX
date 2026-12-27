# Mission 2 — 08 Test Results

## 1. New automated test suite

File: `tests/test_mission2_installer.py` (19 tests).

Command:

```bash
./.venv/Scripts/python.exe -m pytest tests/test_mission2_installer.py -q
```

Result: **19 passed** (no failures, no skips). Isolated temp HOME/APPDATA,
`NEXUS_TOOLX_HOME` and SQLite database per test. No real agent configuration
was modified.

| # | Test | Covers | Status |
|---|---|---|---|
| 1 | `test_cli_version_help_and_invalid_arguments` | Argument parsing, `--version`, help, invalid command exit 2 | PASS |
| 2 | `test_platform_specific_config_paths_and_detection` | Windows/macOS/Linux config paths; detection via file, binary, app dir; no false positive for missing Claude Code | PASS |
| 3 | `test_setup_configures_detected_clients_with_backup_and_verification` | Detection, plan, backup, per-client formats (Cursor, VS Code, Claude Code), no hidden secret env, real bridge handshake verification (9 tools), undetected client untouched | PASS |
| 4 | `test_reinstall_is_idempotent_and_update_refreshes_stale_entry` | Reinstallation idempotent; `update` refreshes stale entry with backup | PASS |
| 5 | `test_setup_requires_approval_and_handles_rejection` | Non-interactive fail-closed (exit 2), dry-run, interactive reject, interactive approve | PASS |
| 6 | `test_invalid_config_is_skipped_untouched_and_reported` | Invalid JSON reported and not modified; valid client still configured | PASS |
| 7 | `test_rollback_restores_all_configs_when_validation_fails` | Simulated validation failure rolls back all configs; no install state | PASS |
| 8 | `test_uninstall_removes_only_nexus_entries_and_keeps_backups` | Only `nexus-toolx` entries removed; other entries, user files and backups preserved | PASS |
| 9 | `test_uninstall_purge_removes_backups` | `--purge` deletes backups; client config remains | PASS |
| 10 | `test_bridge_http_guards` | Non-loopback hosts refused; missing `NEXUS_API_KEY` refused; bad transport refused | PASS |
| 11 | `test_bridge_sdk_lifecycle_discovery_invocation_and_errors` | Official SDK: initialize, ping, 9 tools, discover, execute `2+3*4 = 14.0`, unknown-tool error, no lingering process | PASS |
| 12 | `test_connect_status_disconnect_real_api` | Real API + real MCP gateway: wrong password fails cleanly; connect creates key; gateway initialize+ping+9 tools; key searches registry and invokes calculator (4.0); status connected; disconnect revokes key and old key gets 401; not-connected no-op | PASS |
| 13 | `test_connect_with_existing_api_key_and_revocation` | `--api-key` verification, key-id resolution, revocation, invalid key rejection | PASS |
| 14 | `test_api_key_revocation_endpoint_enforces_ownership` | Member/other-tenant 403, unknown 404, admin revoke, idempotent repeat, key rejected after revoke, self-revoke allowed | PASS |
| 15 | `test_cloud_retry_backoff_and_bounded_failures` | 503→200 succeeds in 2 requests; permanent 500 stops after 3 attempts; unreachable host network error | PASS |
| 16 | `test_connect_failure_is_clean_and_bounded` | CLI connect on server 500 and unreachable URL: exit 1, JSON report, no traceback, no password leak, no credentials file | PASS |
| 17 | `test_cloud_url_security_and_gateway_validation` | URL normalization and rejection rules; non-loopback http MCP URL rejected | PASS |
| 18 | `test_doctor_reports_honest_statuses` | Doctor reports PASS/WARN/NOT TESTED honestly; cloud is NOT TESTED when disconnected; invalid client config is FAIL and exit 1 | PASS |
| 19 | `test_cli_process_memory_is_bounded` | Real `status` subprocess peak RSS measured and bounded (< 350 MB) | PASS |

## 2. Lint

```bash
./.venv/Scripts/python.exe -m ruff check nexus_installer main.py api/app.py \
  execution/permissions/auth.py tests/test_mission2_installer.py \
  scripts/measure_installer_resources.py
```

Result: all checks passed.

## 3. Existing focused tests (regression check for changed backend files)

Changed backend files: `api/app.py`, `execution/permissions/auth.py`,
`main.py`, `pyproject.toml`.

```bash
./.venv/Scripts/python.exe -m pytest tests/test_api_and_security.py -q
```

Result: **4 passed**.

The full repository test suite was NOT run in this mission (scope: focused
checks only). The `tests/test_mission2_installer.py` bridge tests exercise the
existing MCP server path used by `main.py mcp`.

## 4. npm launcher checks (manual, Windows, Node 26.13.0, npm 11.20.0)

| Check | Result | Status |
|---|---|---|
| `npm view nexus-toolx version` | `E404 Not Found` | Registry package absent |
| `npm pack ./npm/nexus-toolx` | `nexus-toolx-1.0.0-rc.1.tgz` created (1702 bytes) | PASS |
| `npx --yes --package <tgz> nexus-toolx --version` | `nexus-toolx 1.0.0-rc.1`, exit 0 | PASS |
| `npx --yes --package <tgz> nexus-toolx setup --dry-run --client cursor --skip-verify` (temp home) | Exit 0, proposed entry printed, no changes | PASS |
| `npx nexus-toolx setup` from npm registry | Package not published; publication not authorized | BLOCKED |

## 5. Not tested / blocked

- Real desktop/editor client apps (Claude Desktop, Claude Code, Cursor, VS Code,
  Windsurf, Gemini CLI): NOT TESTED.
- macOS and Linux runtime behavior: NOT TESTED (path logic unit-tested).
- Hosted cloud endpoint, TLS handshake with a real certificate: BLOCKED / NOT TESTED.
- `disconnect --force-local` failure path: NOT TESTED.
- Live `bridge --transport streamable-http` with `NEXUS_API_KEY`: NOT TESTED
  (guards are tested; the gateway itself was tested via `main.py mcp`).
