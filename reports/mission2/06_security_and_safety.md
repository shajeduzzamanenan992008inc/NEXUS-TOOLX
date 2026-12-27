# Mission 2 — 06 Security and Safety

## 1. Requirement checklist

| Requirement | Implementation | Evidence | Status |
|---|---|---|---|
| Configuration backup | Existing config copied to `~/.nexus-toolx/backups/<timestamp>-<client>-<name>` before change | `test_setup_configures_detected_clients_with_backup_and_verification` checks backup equals original | PASS |
| Explicit approval | Interactive `[y/N]`; `--yes` for automation; non-tty without `--yes` fails closed with exit 2 | `test_setup_requires_approval_and_handles_rejection` | PASS |
| Atomic configuration updates | Temp file in same directory + `fsync` + `os.replace` (`paths.atomic_write_text`) | Used for every config and CLI state write | PASS |
| Rollback on failed installation | Any write/validation failure restores backups for the run; bridge verification failure rolls back config and skips state write | `test_rollback_restores_all_configs_when_validation_fails` | PASS |
| Safe uninstall | Removes only the `nexus-toolx` key per client; backs up and validates first; unrelated keys, CLI-created user files, repo files and databases untouched; backups kept unless `--purge` | `test_uninstall_removes_only_nexus_entries_and_keeps_backups`, `test_uninstall_purge_removes_backups` | PASS |
| Credential protection | Password never stored; API key in `credentials.json` mode 0600 (POSIX) / per-user profile on Windows; non-secret fields in `config.json` | `test_connect_status_disconnect_real_api` checks files exist and contain no password | PASS (Windows ACL not independently verified) |
| No hardcoded secrets | Generated client entries contain only command/args/env paths; no keys or JWT secrets | Setup test asserts no `NEXUS_API_KEY`/`JWT_SECRET` in entry env | PASS |
| No secret leakage in logs/output | Reports print key id and prefix only; errors never include password or raw key; logging goes to stderr | Tests assert password/API key not in stdout+stderr and not in state files | PASS |
| Clear permission explanations | `docs/install.md` sections 8–10; approval prompts show exact paths and proposed entry | Documentation | PASS |
| No unauthorized local network exposure | stdio default; HTTP bridge refuses non-loopback hosts; HTTP bridge requires `NEXUS_API_KEY`; remote API URLs must be `https://`; MCP gateway test binds loopback | `test_bridge_http_guards`, `test_cloud_url_security_and_gateway_validation` | PASS |
| Unsupported clients not modified | Only six known clients have specs; unknown files are never touched | `agents.py`; `test_platform_specific_config_paths_and_detection` | PASS |
| Invalid configuration preserved | Invalid JSON / bad root type reported as `invalid`, file unchanged | `test_invalid_config_is_skipped_untouched_and_reported`, doctor test | PASS |
| Server-side key revocation | `DELETE /api/v1/auth/api-keys/{id}`; admin any key in tenant, users own keys only; cross-tenant 403; 404 unknown; idempotent; audited | `test_api_key_revocation_endpoint_enforces_ownership`, connect tests | PASS |
| Disconnect fail-safe | If revocation fails, local credentials are kept unless `--force-local`; then `revoked=false` is reported | `cmd_disconnect` logic; force path not exercised by test | PARTIAL (force-local path NOT TESTED) |

## 2. Pre-existing security/function defects fixed

- Removed fake `setup` stub that reported success without actions.
- Fixed `api/app.py` syntax error that prevented the API from starting.
- Fixed naive/aware datetime comparison in `authenticate_api_key` that caused
  HTTP 500 for every API key with an expiry date.

## 3. Accepted risks and limits

- API keys are stored in plaintext JSON inside the user profile. OS file
  permissions protect the file; no OS keychain integration exists yet.
- `connect --password` can appear in shell history or process lists. The
  interactive prompt is the documented default.
- The HTTP MCP gateway has no per-request authentication yet. It is intended for
  loopback use only (the CLI guards enforce this).
- The npm launcher executes `main.py` from the checkout it finds. Only run it
  inside a trusted checkout.
- `--scopes` lets a caller request scopes; the server rejects scopes the caller
  does not hold (existing RBAC rule).
- Windows file-mode hardening relies on profile directory permissions; explicit
  ACL checks were not run.
