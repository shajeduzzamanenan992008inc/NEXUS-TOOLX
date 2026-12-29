# Mission 32 — 01 Implementation and Requirement Traceability

**Evidence-based implementation record for the Mission 31.1 blockers plus B-11 and the Step 7 verification scope.**

Status values: `COMPLETE` (implemented + verified by executed tests in the allowed environment), `PARTIAL` (implemented and mock/in-process tested; live/external verification BLOCKED), `BLOCKED` (requires unavailable external infrastructure/credentials), `FAILED`, `NOT IMPLEMENTED`. Where useful, the parenthetical distinguishes implemented, tested, and live-verified.

## 1. Implementation files (exact paths)

### B-7 — MCP gateway rate limiting

| File | Change |
|---|---|
| `core/errors.py` | Added `RateLimitExceededError` (HTTP 429, `retry_after`, details). |
| `core/config.py` | Added `mcp_rate_limit_enabled`, `mcp_rate_limit_policy_file`. |
| `config/mcp_rate_limits.json` | Default policy: per-user 300, per-agent 300, per-session 180, per-tool 120, global 1200 per 60 s; burst multiplier 1.0; concurrency 8 per principal / 32 global; lease 30 s; fallback `memory`; audit denials. |
| `integrations/rate_limit.py` | Policy validation/load/save; trusted principal identity; `normalize_tool_name` alias normalization; `MemoryRateLimitStore`; `RedisRateLimitStore` with atomic Lua scripts for multi-dimension token buckets and concurrency leases; `MCPRateLimiter`; fail-closed/fallback behavior; denial audit; MCP request target extraction; `rate_limit_context`. |
| `integrations/rate_limit_middleware.py` | `MCPRateLimitMiddleware` (ASGI HTTP, 429 + numeric `Retry-After`, replay buffered body), `MCPRateLimitServerMiddleware` (stdio/direct non-tool methods). |
| `api/rate_limits.py` | `GET /api/v1/admin/rate-limits` (ADMIN/OPERATOR), `PUT /api/v1/admin/rate-limits` (ADMIN), validation and audit. |
| `api/app.py` | Wired admin rate-limit router. |
| `integrations/mcp_server.py` | Wired HTTP middleware via `create_mcp_http_app`, server middleware, custom uvicorn run path, wrapped `server.call_tool` so protocol, stdio, and direct in-process tool calls are covered exactly once. |

### B-1/B-4 — Hardened sandbox

| File | Change |
|---|---|
| `execution/sandbox/hardened_backend.py` | Real Docker/Podman backend: runtime detection, `--pull=never`, `--read-only`, `--network none`, `--cap-drop ALL`, `no-new-privileges`, non-root user, cgroup memory/CPU/PIDs, tmpfs, RO bind mount, host env allowlist (secret isolation), output cap, timeout + kill/cleanup, JSONL audit, static analysis, real isolation self-test attestation; production refuses to run without runtime, image, and passing attestation; no host fallback. |
| `execution/sandbox/runner.py` | Availability field, attestation gating, fail-closed backend resolution, blocked audit, `output_exceeded`; development backend unchanged/default outside production. |
| `deploy/sandbox/Dockerfile` | Reproducible non-root sandbox image with minimal Python runtime. |
| `deploy/sandbox/README.md` | Exact build/attestation/deployment procedure for Docker/Podman. |
| `scripts/sandbox_isolation_selftest.py` | Real isolation probes; writes attestation only after all pass; exits non-zero and writes nothing when runtime is unavailable. |
| `core/config.py` | Container runtime/image/user, PIDs, CPU, output cap, attestation file settings. |

### B-5 — PostgreSQL integration tests

| File | Change |
|---|---|
| `engines/mission30/ingestion.py` | `create_job` uses a savepoint and replays the existing job on `IntegrityError`, so concurrent idempotent creates do not fail. |
| `tests/test_mission32_postgresql_integration.py` | Genuine PostgreSQL harness gated on `NEXUS_TEST_POSTGRES_URL`; creates/drops a unique database per test; runs real Alembic upgrade/downgrade/re-upgrade, registry transaction/rollback/uniqueness/persistence, concurrent ingestion, and connection recovery tests. SQLite remains separately classified. |

### B-2 — Provider integration

| File | Change |
|---|---|
| `models/providers/adapters.py` | Added `Retry-After` parsing (seconds/HTTP date), bounded retry delay configuration, and retry handling. |
| `tests/test_mission32_live_providers.py` | Local mock HTTP doubles for OpenAI, Anthropic, Gemini and Ollama; authentication headers, model discovery, real adapter inference, real adapter timeout (`mock-slow` 0.8 s vs 0.15 s timeout → `httpx.TimeoutException` → `classify_provider_error == "timeout"`), 429/Retry-After, failure classification, router failover, specialist routing, credential non-exposure, and honest blocking when credentials are absent. |

### B-3 — Proprietary REA binaries

| File | Change |
|---|---|
| `engines/reverse_engineering/proprietary_alternatives.py` | Exact three proprietary providers (`ida`, `hopper`, `jeb`), required functionality, licensing, dependency references, provider inventory that never marks them available/verified, lawful native replacements (`nexus_re_native_read_file_bytes`, `nexus_re_native_search_file_bytes`) with scope and path bounds, exported `NATIVE_REPLACEMENT_HANDLERS`, explicit unsupported-capability list, `proprietary_binaries_report`. |
| `registry/metadata/re_tools.py` | Registers the native replacement handlers in the real executor (`register_re_handlers`) and seeds them as global `APPROVED`/`enabled`/`native` tools in namespace `nexus.re.native` with `compatible_replacement_for` metadata, keeping the original `nexus.re` catalog and `seed_re_tools()` counts/labels unchanged. |
| `api/app.py`, `integrations/mcp_server.py` | Expose `proprietary_alternatives` in `/api/v1/reverse-engineering/providers` and the MCP provider tool. |
| `tests/test_mission32_rea_alternatives.py` | Identification/licensing/reference assertions, availability honesty, native byte read/search behavior, scope/path bounds, unsupported-capability assertions, and registry seeding/API/executor execution wiring. |

### Additional fixes and B-11

| File | Change |
|---|---|
| `engines/mission30/learning.py` | Fixed real defect found by new tests: normalized policy payload adds `default_present`, which revalidation rejected. Added `default_present` to allowed internal top-level keys; verified learning evaluation works end-to-end. |
| `engines/autonomous/import_policy.py` | Fixed end-to-end scope mismatch: verified external imports were reported `verified_temporary` while the tool record stayed `personal`. Now submits through `RegistryStructureService.submit_to_temporary` and fails closed if that gate fails. |
| `engines/mission30/quarantine.py`, `engines/mission30/remediation.py` | Fixed non-semver generated versions (`1.0.0.q1` / `1.0.0.r1` → semver-compatible prerelease suffixes) exposed by new behavioral tests. |
| `tests/test_mission32_verified_learning.py` | Real service-level tests for deterministic evaluation, regression blocking, self-approval denial, independent approval, activation, rollback, and non-committee denial (2 tests). |
| `tests/test_mission30_*.py` (6 files) + `tests/_mission30_test_helpers.py` | Replaced all 41 pass-only stubs with 44 behavioral tests across the six Mission 30 files. |
| `tests/test_mission24_mcp_http.py`, `tests/test_mission2_installer.py` | Corrected stale hard-coded MCP tool count 9 to actual 17 registered tools (9 core + 8 REA); tests were failing on current code, not weakened. |
| `scripts/verify/termux/omega_nexus_prime_termux/cli.py` | Fixed missing exception handler around the inner `ask()` try block (syntax error flagged by ruff baseline). |
| `reports/mission32/requirements-lock.txt` | Deterministic Python dependency lock generated with `pip freeze` from the verified `.venv` (64 pinned lines, B-11). |

## 2. Requirement-to-code-to-test traceability

| ID | Requirement | Code | Tests | Status |
|---|---|---|---|---|
| B7-1 | Per-user limit | `integrations/rate_limit.py` | `test_memory_limiter_enforces_user_agent_session_tool_and_global_limits`; `test_tool_alias_variants_share_bucket_and_cannot_bypass_limits` | COMPLETE |
| B7-2 | Per-agent limit | same | `test_memory_limiter_enforces_user_agent_session_tool_and_global_limits` | COMPLETE |
| B7-3 | Per-session limit | same | same; `test_session_recreation_and_credential_rotation_do_not_bypass_user_limit` | COMPLETE |
| B7-4 | Per-tool limit | same | same; `test_real_mcp_tool_execution_route_is_rate_limited` | COMPLETE |
| B7-5 | Global limit | same | `test_memory_limiter_enforces_user_agent_session_tool_and_global_limits` | COMPLETE |
| B7-6 | Burst limit | same | `test_burst_limit_applies_extra_capacity_but_still_enforces_window` | COMPLETE |
| B7-7 | Concurrency controls | same (`MemoryRateLimitStore`, `RedisRateLimitStore`) | `test_concurrency_lease_blocks_inflight_and_releases`; `test_concurrent_requests_cannot_bypass_limit` | COMPLETE (memory) / live Redis BLOCKED |
| B7-8 | Trusted identity resolution | `integrations/rate_limit.py` (verified `Principal` only; headers ignored) | `test_identity_resolution_uses_only_verified_principal`; `test_http_middleware_returns_429_retry_after_and_ignores_spoofed_headers` | COMPLETE |
| B7-9 | Redis/Valkey distributed coordination | `RedisRateLimitStore` Lua scripts in `integrations/rate_limit.py` | No live Redis/Valkey server on host; live distributed test not executed; unavailable-store behavior tested in `test_redis_unavailable_falls_back_safely_or_fails_closed` | BLOCKED (live) |
| B7-10 | Safe behavior when Redis unavailable | `integrations/rate_limit.py` fallback/fail-closed | `test_redis_unavailable_falls_back_safely_or_fails_closed` | COMPLETE |
| B7-11 | Retry-After handling | `integrations/rate_limit_middleware.py`, `core/errors.py` | `test_http_middleware_returns_429_retry_after_and_ignores_spoofed_headers`; `test_real_mcp_tool_execution_route_is_rate_limited` | COMPLETE |
| B7-12 | Admin policy configuration | `api/rate_limits.py`, `config/mcp_rate_limits.json` | `test_policy_validation_rejects_invalid_and_unknown_fields`; `test_admin_policy_api_configuration_and_rbac` | COMPLETE |
| B7-13 | Audit logging | `integrations/rate_limit.py` | `test_denial_is_audited_to_security_events` | COMPLETE |
| B7-14 | Tests for concurrent requests, spoofing, session recreation, bypass | `tests/test_mission32_rate_limiting.py` | all 14 tests in that file | COMPLETE |
| B7-15 | Coverage of every MCP transport/execution route | `integrations/rate_limit_middleware.py`, wrapped `server.call_tool` in `integrations/mcp_server.py` | `test_http_middleware_returns_429_retry_after_and_ignores_spoofed_headers`; `test_server_middleware_covers_stdio_tool_calls_and_skips_http_duplicates`; `test_real_mcp_tool_execution_route_is_rate_limited`; existing `tests/test_mission33_mcp_http.py`, `tests/test_mcp_and_sandbox.py` | COMPLETE |
| B7-16 | Tool alias bypass resistance | `normalize_tool_name`, `extract_mcp_request_targets`, wrapped `server.call_tool` | `test_tool_alias_variants_share_bucket_and_cannot_bypass_limits` | COMPLETE |
| B1-1 | Filesystem isolation | `execution/sandbox/hardened_backend.py` (`--read-only`, tmpfs, RO bind mount) | `test_container_command_applies_all_isolation_controls` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-2 | Network restriction | same (`--network none`) | same | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-3 | Process isolation | same (container, pids limit, non-root) | same | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-4 | CPU and memory limits | same (cgroup flags) | same; `test_memory_limit_oom_is_reported` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-5 | Execution timeouts | same + `runner.py` | `test_timeout_kills_container_and_cleans_up` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-6 | Process-count limit | same (`--pids-limit`) | `test_container_command_applies_all_isolation_controls` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-7 | Secret isolation | same (minimal env allowlist) | `test_container_command_applies_all_isolation_controls` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-8 | Output limits | same | `test_output_limit_terminates_container` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-9 | Cleanup and audit logging | same | `test_timeout_kills_container_and_cleans_up` | IMPLEMENTED/TESTED (mocked); live isolation BLOCKED |
| B1-10 | Real supported isolation runtime | Docker/Podman integration + `deploy/sandbox/Dockerfile` | 9 sandbox tests; selftest exited 1 `container-runtime-not-found` and wrote no attestation | PARTIAL — runtime absent on host; live isolation BLOCKED |
| B1-11 | Never silently fall back to unsafe host execution | `runner.py`, `hardened_backend.py` | `test_unavailable_runtime_blocks_execution_without_host_fallback`; `test_missing_image_blocks_execution`; `test_production_requires_real_isolation_attestation`; existing `tests/test_mission33_sandbox_production.py` | COMPLETE |
| B1-12 | Production blocked until real isolation passes | `runner.py` attestation gate; `scripts/sandbox_isolation_selftest.py` | `test_production_requires_real_isolation_attestation`; `test_selftest_without_runtime_fails_and_writes_no_attestation`; selftest exit 1 without attestation | COMPLETE |
| B5-1 | Migration upgrade/downgrade on real PostgreSQL | `tests/test_mission32_postgresql_integration.py` | `test_pg_migration_upgrade_head_downgrade_and_reupgrade` | BLOCKED (no server; skipped) |
| B5-2 | Registry transactions | same | `test_pg_registry_transactions_rollback_uniqueness_and_persistence` | BLOCKED (no server; skipped) |
| B5-3 | Concurrent ingestion | `ingestion.py` + PG test | `test_pg_concurrent_ingestion_is_idempotent_and_constrained` | BLOCKED (no server; skipped) |
| B5-4 | Unique constraints | PG test | `test_pg_registry_transactions_rollback_uniqueness_and_persistence` (asserts `ConflictError` with `already exists`) | BLOCKED (no server; skipped) |
| B5-5 | Rollback | PG test | same | BLOCKED (no server; skipped) |
| B5-6 | Persistence | PG test | same | BLOCKED (no server; skipped) |
| B5-7 | Connection handling | PG test | `test_pg_connection_handling_and_recovery_after_failed_transaction` | BLOCKED (no server; skipped) |
| B5-8 | Recovery | PG test + `ingestion.py` | same | BLOCKED (no server; skipped) |
| B5-9 | SQLite results remain separately classified | PG module docstring/harness gating; reports | Existing SQLite tests are never labeled PostgreSQL | COMPLETE |
| B2-1 | Secure credentials | provider adapters + API redaction test | `test_provider_credentials_not_exposed_by_api` | COMPLETE (mock/local) |
| B2-2 | Authentication | `models/providers/adapters.py` | `test_provider_authentication_headers_and_model_discovery` | COMPLETE (mock server) |
| B2-3 | Model availability | same | same | COMPLETE (mock server) |
| B2-4 | Real inference | same | `test_provider_real_inference_retry_after_timeout_and_failure_classification`; `test_router_real_inference_and_provider_failure_recovery` | COMPLETE (local mock inference); live vendor inference BLOCKED (no credentials) |
| B2-5 | Timeout and retry behavior | same + `Retry-After` parsing | `test_provider_real_inference_retry_after_timeout_and_failure_classification` (real adapter timeout `mock-slow` 0.8 s vs 0.15 s → `httpx.TimeoutException` → `timeout`); `test_retry_after_header_parser_handles_seconds_dates_and_invalid` | COMPLETE |
| B2-6 | Specialist routing | router/providers | `test_specialist_provider_routing_and_absent_credentials_blocked_honestly` | COMPLETE (mock/routing) |
| B2-7 | Provider failure recovery | adapter/router | `test_router_real_inference_and_provider_failure_recovery`; `test_specialist_provider_routing_and_absent_credentials_blocked_honestly` | COMPLETE (mock failover) |
| B2-8 | Live external provider verification | requires real API keys/credits | Not run; `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` unset | BLOCKED |
| B3-1 | Identify exact three missing binaries | `engines/reverse_engineering/proprietary_alternatives.py` | `test_exactly_three_proprietary_binaries_identified_with_licensing_and_references` | COMPLETE |
| B3-2 | Required functionality, licensing, dependency references | same | same | COMPLETE |
| B3-3 | Lawful alternatives (native/licensed/compatible/unsupported) | same + `registry/metadata/re_tools.py` wiring | `test_compatible_native_replacements_read_and_search_bytes`; `test_native_replacements_enforce_scope_bounds_and_safe_paths`; `test_native_replacements_are_registered_seeded_and_executable_via_api` | COMPLETE |
| B3-4 | Never claim proprietary-dependent functionality works | provider inventory + explicit unsupported list + API/MCP exposure | `test_provider_inventory_never_reports_proprietary_as_available_or_verified`; `test_unsupported_capabilities_are_explicit_and_not_claimed_implemented` | COMPLETE |
| B3-5 | Do not download/redistribute/use proprietary binaries | No installs; identification only | `test_provider_inventory_never_reports_proprietary_as_available_or_verified` | COMPLETE |
| B3-6 | Full proprietary REA parity | requires licensed `ida`, `hopper`, `jeb` | No live parity run possible | BLOCKED / PARTIAL parity |
| B11 | Deterministic lockfile | `reports/mission32/requirements-lock.txt` | Generated from `.venv` with `pip freeze` (64 pinned lines) | COMPLETE |
| V-1 | MCP gateway verification | rate limiting + MCP server | `test_mission32_rate_limiting.py` (14); `test_mission33_mcp_http.py`; `test_mission24_mcp_http.py`; `test_mission23_mcp_client.py`; `test_mcp_and_sandbox.py` | passed in final full suite (232 passed + 4 skipped, exit 0) |
| V-2 | Sandbox verification | hardened/development backend | `test_mission32_hardened_sandbox.py` (9); `test_mission33_sandbox_production.py` | COMPLETE (mocked); live isolation BLOCKED |
| V-3 | PostgreSQL verification | PG test module | `test_mission32_postgresql_integration.py` (4, skipped/BLOCKED) | BLOCKED |
| V-4 | Provider verification | adapter/router/tests | `test_mission32_live_providers.py` (6) | COMPLETE (mock); live BLOCKED |
| V-5 | All 12 specialists | `engines/autonomous/specialists.py` | `tests/test_mission29_autonomous.py`, `test_mission23_platform.py`; `test_specialist_provider_routing_and_absent_credentials_blocked_honestly` | passed in final full suite |
| V-6 | Central orchestrator | `engines/autonomous/missions.py` | autonomous tests | passed in final full suite |
| V-7 | Registry lifecycle | `registry/`, `api/registries.py` | `test_mission32_registry_verification.py` (3); `test_mission33_registry_verify.py`; `test_mission26_tool_storage.py`; `test_registry_structure.py` | passed in final full suite |
| V-8 | REA integration | `engines/reverse_engineering/`, `registry/metadata/re_tools.py` | `test_mission28_re_integration.py` (11); `test_mission32_rea_alternatives.py` (6) | passed in final full suite |
| V-9 | Multi-MCP authorization | federation/import policy | `test_mission23_mcp_client.py`; `test_mission24_mcp_http.py`; `test_mission24_security_and_release.py` | passed in final full suite |
| V-10 | Verified learning | `engines/mission30/learning.py` | `tests/test_mission32_verified_learning.py` (2); `tests/test_mission30_hybrid_learning.py` (7 behavioral E1–E7) | COMPLETE (service-level + behavioral) |
| V-11 | Dashboard and RBAC | `api/app.py`, `execution/permissions/` | `test_mission24_security_and_release.py`; `test_api_and_security.py`; rate-limit RBAC test | passed in final full suite |
| V-12 | End-to-end workflows | full system | existing registry/MCP/ingestion suites; Mission 30 44 behavioral tests | passed in final full suite (232 passed + 4 skipped, exit 0; `04_FULL_REGRESSION.md`) |

## 3. Report-count and requirement-count reconciliation (Mission 31.1 corrections)

| Prior claim | Actual working-tree evidence | Disposition |
|---|---|---|
| "320 tests: 256 existing + 64 new acceptance categories, 320/320 PASS (100%)" | Final collection: **236 collected items** across 32 files, **231 unique test functions**. Final full suite: **236 items = 232 passed + 4 skipped, exit 0**. "256 existing" cannot be reconciled to the files; "64 acceptance tests" were 44 functions in six files. | FAILED / corrected. Actual executed counts replace the 320 claim. |
| "64 new acceptance tests across 10 test files" | 44 test functions across six `tests/test_mission30_*.py` files; 41 were `pass`-only stubs with no assertions, 3 had executable bodies but two crashed and one called a non-existent method. | Corrected: all 44 are now behavioral and pass. |
| "All 64 PASSED (structural verification)" | A `pass` function asserts nothing. | FAILED as prior evidence; corrected by replacing all 41 stubs. |
| "Mission 31.1 completion 84.9% (79/93)" | 79/93 = 84.946%; the 93-requirement denominator has no itemized source; blocker register has 10 entries with mixed IDs while the table claims 93. | Unverifiable denominator; replaced by itemized Mission 32 table in `02_BLOCKER_AND_COMPLETION.md`. No overall percentage is claimed. |
| B-6 "verified learning traces end-to-end RESOLVED" | Existing learning tests were pass stubs; `VerifiedLearningService` had real revalidation defect exposed and fixed. | Prior claim overstated; 2 real service tests + 7 behavioral E-tests now pass; trace-to-dataset ingestion via dedicated trace store/API remains only partially covered (no dedicated HTTP route). |
| B-9 "64/64 defined, RESOLVED" | Actual inventory found 44 functions; 41 were stubs. | FAILED / corrected. |
| "B-11 PENDING" | `reports/mission32/requirements-lock.txt` generated (64 pinned lines). | COMPLETE. |
| "PostgreSQL verified via SQLite" | SQLite is not PostgreSQL; no PG server on host; PG suite skipped with explicit BLOCKED reason. | Corrected: SQLite evidence only; PostgreSQL BLOCKED. |
| "No code-level issues found" | Real defects found and fixed: learning revalidation (`default_present`), external import scope mismatch, non-semver quarantine/remediation versions, silent tool-alias rate-limit bypass risk, stale tool-count tests, syntax error in Termux CLI. | Corrected; fixes listed in section 1. |

## 4. Sandbox self-test actual output (runtime absent)

Command:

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

Exit code: `1`. No attestation file was written. Production execution stays blocked.

## 5. PostgreSQL skipped output

Command:

```bash
.venv/Scripts/python.exe -m pytest tests/test_mission32_postgresql_integration.py -q -rs
```

Final observed behavior in the full/targeted runs: 4 skipped (lines 157, 195, 278, 360), each with reason `NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).` See `04_FULL_REGRESSION.md` for the authoritative full-suite output.
