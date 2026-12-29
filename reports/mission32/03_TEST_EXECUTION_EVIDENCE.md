# Mission 32 — 03 Test Execution Evidence

Environment: Windows, `D:\FTP\NEXUS-TOOLX`, Python 3.12.16 in `.venv`, Ruff 0.17.8, Node v26.13.0. No Docker/Podman, PostgreSQL server, Redis/Valkey server, or authorized live provider credentials are available on this host. All commands below were executed in the current working tree after the final code/test edits; logs are preserved in `scratchpad/`.

## 1. Authoritative final full-suite run

Command:

```powershell
.venv\Scripts\python.exe -m pytest -q -rs > scratchpad\m321_final_full_pytest.log 2>&1
```

Metadata (`scratchpad/m321_final_full_pytest.meta.txt`):

```text
START:2026-12-29T11:57:42 END:2026-12-29T12:19:45 ELAPSED:1322.9s EXIT:0
```

Raw terminal output (`scratchpad/m321_final_full_pytest.log`):

```text
........................................................................ [ 30%]
........................................................................ [ 61%]
...........................ssss......................................... [ 91%]
....................                                                     [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_mission32_postgresql_integration.py:157: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:195: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:278: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:360: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
EXIT:0
```

### Exact counts

| Metric | Value |
|---|---:|
| Collected items | **236** |
| Unique test functions (AST) | **231** |
| Passed items | **232** |
| Passed unique test functions | **227** |
| Failed | **0** |
| Skipped / BLOCKED | **4** |
| Exit code | **0** |
| Elapsed | **1322.9 s** (~22.0 min) |

The 4 skipped items are the four PostgreSQL integration tests in `tests/test_mission32_postgresql_integration.py`, each with the explicit BLOCKED reason above. The difference between 236 collected items and 231 unique functions is 5 extra parametrized items in `tests/test_mission33_registry_verify.py` (10 functions → 15 collected items; all passed). Thus 232 passed items = 227 passed functions + 5 parametrized pass items.

**No targeted rerun counts are added to these full-suite numbers.** The full suite was run once after all final code/test edits and exited 0.

## 2. Collection evidence

Command (after targeted run completed, before full suite):

```powershell
.venv\Scripts\python.exe -m pytest --collect-only -q > scratchpad\m321_final_collect.txt 2>&1
```

Result: exit 0, 9.8 s; **32 files, 236 collected items**. AST scan independently reports **231 test functions** (32 files). Only `tests/test_mission33_registry_verify.py` has parametrization (15 items / 10 functions). Per-file collected counts:

| File | Collected |
|---|---:|
| `tests/test_api_and_security.py` | 4 |
| `tests/test_engines_unit.py` | 8 |
| `tests/test_integration_audit.py` | 4 |
| `tests/test_mcp_and_sandbox.py` | 3 |
| `tests/test_mission23_mcp_client.py` | 3 |
| `tests/test_mission23_platform.py` | 6 |
| `tests/test_mission23_provider_runtime.py` | 2 |
| `tests/test_mission24_mcp_http.py` | 3 |
| `tests/test_mission24_security_and_release.py` | 10 |
| `tests/test_mission26_tool_storage.py` | 19 |
| `tests/test_mission28_re_integration.py` | 11 |
| `tests/test_mission29_autonomous.py` | 20 |
| `tests/test_mission2_installer.py` | 19 |
| `tests/test_mission30_hybrid_learning.py` | 7 |
| `tests/test_mission30_ingestion.py` | 6 |
| `tests/test_mission30_quarantine.py` | 8 |
| `tests/test_mission30_recovery_integration.py` | 10 |
| `tests/test_mission30_temp_auto_fix.py` | 7 |
| `tests/test_mission30_testing_routing.py` | 6 |
| `tests/test_mission32_hardened_sandbox.py` | 9 |
| `tests/test_mission32_live_providers.py` | 6 |
| `tests/test_mission32_postgresql_integration.py` | 4 |
| `tests/test_mission32_rate_limiting.py` | 14 |
| `tests/test_mission32_rea_alternatives.py` | 6 |
| `tests/test_mission32_registry_verification.py` | 3 |
| `tests/test_mission32_verified_learning.py` | 2 |
| `tests/test_mission33_mcp_auth.py` | 4 |
| `tests/test_mission33_mcp_http.py` | 5 |
| `tests/test_mission33_registry_verify.py` | 15 |
| `tests/test_mission33_sandbox_production.py` | 3 |
| `tests/test_registry_structure.py` | 7 |
| `tests/test_scale_and_recovery.py` | 2 |
| **Total** | **236** |

## 3. Final targeted run (separate confirmation, not added to full-suite counts)

Command: `.venv\Scripts\python.exe -m pytest tests/test_mission32_rate_limiting.py tests/test_mission32_live_providers.py tests/test_mission32_postgresql_integration.py tests/test_mission32_rea_alternatives.py tests/test_mission30_ingestion.py tests/test_mission30_testing_routing.py tests/test_mission30_quarantine.py tests/test_mission30_temp_auto_fix.py tests/test_mission30_hybrid_learning.py tests/test_mission30_recovery_integration.py tests/test_mission28_re_integration.py -q -rs`

Metadata (`scratchpad/m321_targeted_final.meta.txt`):

```text
START:2026-12-29T11:47:30 END:2026-12-29T11:57:05 ELAPSED:574.8s EXIT:0
```

Raw output (`scratchpad/m321_targeted_final.log`):

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_mission32_postgresql_integration.py:157: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:195: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:278: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:360: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
EXIT:0
```

Counts: **85 collected = 81 passed + 4 skipped**, exit 0. Composition: 14 rate-limit + 6 providers + 4 PostgreSQL (skipped) + 6 REA + 44 Mission 30 + 11 Mission 28. All 44 Mission 30 behavioral tests passed.

## 4. Stub scan

```text
TOTAL_TEST_FUNCTIONS=231
PASS_ONLY_STUBS=0
```

All 41 previous pass-only Mission 30 stubs were replaced; see `05_ACCEPTANCE_STUB_REMEDIATION.md`.

## 5. Exact test names in Mission 32 test files

### `tests/test_mission32_rate_limiting.py` (14)
`test_policy_validation_rejects_invalid_and_unknown_fields`; `test_memory_limiter_enforces_user_agent_session_tool_and_global_limits`; `test_burst_limit_applies_extra_capacity_but_still_enforces_window`; `test_concurrent_requests_cannot_bypass_limit`; `test_concurrency_lease_blocks_inflight_and_releases`; `test_session_recreation_and_credential_rotation_do_not_bypass_user_limit`; `test_tool_alias_variants_share_bucket_and_cannot_bypass_limits`; `test_identity_resolution_uses_only_verified_principal`; `test_http_middleware_returns_429_retry_after_and_ignores_spoofed_headers`; `test_server_middleware_covers_stdio_tool_calls_and_skips_http_duplicates`; `test_real_mcp_tool_execution_route_is_rate_limited`; `test_redis_unavailable_falls_back_safely_or_fails_closed`; `test_denial_is_audited_to_security_events`; `test_admin_policy_api_configuration_and_rbac`

### `tests/test_mission32_hardened_sandbox.py` (9)
`test_unavailable_runtime_blocks_execution_without_host_fallback`; `test_missing_image_blocks_execution`; `test_container_command_applies_all_isolation_controls`; `test_timeout_kills_container_and_cleans_up`; `test_output_limit_terminates_container`; `test_memory_limit_oom_is_reported`; `test_production_requires_real_isolation_attestation`; `test_selftest_without_runtime_fails_and_writes_no_attestation`; `test_development_backend_still_selected_by_default`

### `tests/test_mission32_postgresql_integration.py` (4, all skipped/BLOCKED without server)
`test_pg_migration_upgrade_head_downgrade_and_reupgrade`; `test_pg_registry_transactions_rollback_uniqueness_and_persistence`; `test_pg_concurrent_ingestion_is_idempotent_and_constrained`; `test_pg_connection_handling_and_recovery_after_failed_transaction`

### `tests/test_mission32_live_providers.py` (6)
`test_provider_authentication_headers_and_model_discovery`; `test_provider_real_inference_retry_after_timeout_and_failure_classification`; `test_retry_after_header_parser_handles_seconds_dates_and_invalid`; `test_router_real_inference_and_provider_failure_recovery`; `test_specialist_provider_routing_and_absent_credentials_blocked_honestly`; `test_provider_credentials_not_exposed_by_api`

### `tests/test_mission32_rea_alternatives.py` (6)
`test_exactly_three_proprietary_binaries_identified_with_licensing_and_references`; `test_provider_inventory_never_reports_proprietary_as_available_or_verified`; `test_compatible_native_replacements_read_and_search_bytes`; `test_native_replacements_enforce_scope_bounds_and_safe_paths`; `test_unsupported_capabilities_are_explicit_and_not_claimed_implemented`; `test_native_replacements_are_registered_seeded_and_executable_via_api`

### `tests/test_mission32_verified_learning.py` (2)
`test_verified_learning_evaluation_blocks_regression_and_rolls_back`; `test_verified_learning_requires_independent_committee_principal`

### `tests/test_mission32_registry_verification.py` (3, pre-existing)
`test_forged_client_attestation_fields_are_rejected_and_state_is_unchanged`; `test_tampered_or_missing_active_version_routes_to_blocked_quarantine`; `test_stdlib_dependencies_are_not_flagged_but_external_dependencies_are_blocked`

Mission 32 total: **44 tests** (14 + 9 + 4 + 6 + 6 + 2 + 3), of which 40 ran and passed, 4 PostgreSQL tests skipped/BLOCKED.

## 6. Mission 30 test inventory (44 behavioral tests)

| File | Tests |
|---|---:|
| `tests/test_mission30_hybrid_learning.py` | 7 |
| `tests/test_mission30_ingestion.py` | 6 |
| `tests/test_mission30_quarantine.py` | 8 |
| `tests/test_mission30_recovery_integration.py` | 10 |
| `tests/test_mission30_temp_auto_fix.py` | 7 |
| `tests/test_mission30_testing_routing.py` | 6 |
| **Total** | **44** |

All 44 passed in both the final targeted run and the final full suite. Details of behavioral assertions and documented implementation deviations are in `05_ACCEPTANCE_STUB_REMEDIATION.md`.

## 7. Sandbox self-test and environment evidence

```bash
.venv/Scripts/python.exe scripts/sandbox_isolation_selftest.py
```

Output (`scratchpad/m321_session_sandbox_selftest.log`):

```json
{
  "checks": {},
  "passed": false,
  "reason": "container-runtime-not-found"
}
Sandbox isolation self-test FAILED; production remains blocked.
```

Exit code: 1. No attestation written.

Environment probes: `docker`, `podman`, `redis-server`, `redis-cli`, `valkey-server`, `valkey-cli`, `psql`, `pg_ctl`, `postgres`, `mypy`, `pyright`, global `tsc` are MISSING; `NEXUS_TEST_POSTGRES_URL`, `MCP_RATE_LIMIT_REDIS_URL`, `REDIS_URL`, `VALKEY_URL`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` are UNSET.

## 8. Run history and scope notes (not final evidence)

An earlier pre-final full run (before the final fixes/ruff cleanup/added alias test) exited 1 with 7 failures: 3 stale MCP tool-count assertions (9 vs actual 17), 1 import-scope integration mismatch, 2 `Session(local_bind=True)` test bugs, and 1 `allowed_actions_for_tool` non-existent method call. Each was fixed in code/tests (without weakening assertions) and rerun successfully before the final targeted and final full-suite runs above. Those earlier failures are retained here for transparency but are superseded by the final full-suite exit 0.
