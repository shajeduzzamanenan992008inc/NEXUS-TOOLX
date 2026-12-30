# Mission 33.1 — Architecture & Dependency Map

## Subsystem inventory

| Subsystem | Purpose | Entry points | Key imports |
|---|---|---|---|
| **actions/** | CLI & native desktop automation; MCP handlers | `actions/adb_control.py`, `actions/call_assistant.py`, `actions/code_helper.py`, `actions/auto_heal_engine.py`, MCP routes in `api/tool_center.py` | `core/config.py`, `core/intelligence/`, `execution/permissions/`, `models/providers/` |
| **agents/** | Specialist orchestration: executor, planner, pipeline, gateway, collaboration | `agents/executor.py`, `agents/planner.py`, `agents/pipeline.py`, `agents/gateway.py` | `core/intelligence/`, `core/tasks/`, `execution/permissions/` |
| **api/** | FastAPI surface: autonomous missions, import policy, registries, tool intelligence | `api/app.py`, `api/autonomous.py`, `api/registries.py`, `api/tool_center.py`, `api/tool_intelligence.py` | `core/`, `execution/`, `models/`, `registry/` |
| **bridge/** | REA & native analysis adapters (Ghidra, IDA, Hopper, MitM, Android) | `bridge/hopper_bridge.py`, `bridge/test_hopper_bridge.py`, `bridge/mitmproxy/` | `core/`, `engines/reverse_engineering/` |
| **core/** | Core infrastructure: orchestrator, config, identity, intelligence, routines | `core/orchestrator/engine.py`, `core/config.py`, `core/identity.py`, `core/intelligence/` | None (foundation layer) |
| **execution/** | Sandbox/runner/permissions/credentials | `execution/sandbox/runner.py`, `execution/permissions/auth.py`, `execution/runtime/executor.py` | `core/`, `sandbox/` |
| **integrations/** | Diagnostics, rate limiting, MCP server | `integrations/mcp_server.py`, `integrations/rate_limit.py` | `execution/`, `core/` |
| **models/** | ORM models: capability profiles, providers, router, agents | `models/capability_profiles/defaults.py`, `models/providers/adapters.py`, `models/router/engine.py` | `core/`, `engines/autonomous/providers/` |
| **native/** | Windows native bindings; currently empty/runtime-only | `native/windows/` | — |
| **registry/** | Global/Temporary/Quarantine registry + metadata | `registry/registries.py`, `registry/service.py` | `core/intelligence/registry/`, `models/` |
| **scripts/** | Audit/benchmark/utility scripts | `scripts/run-python-tests.py`, `scripts/mission28_build_*.py`, `scripts/benchmark_registry.py` | Various |
| **workers/** | Background job processors | `workers/` (files present but content sparse) | — |
| **storage/** | SQLAlchemy models + Alembic migrations | `storage/models.py`, `storage/database.py`, `storage/migrations/alembic/versions/*.py` | `core/`, `models/` |

## Dependency / execution map (textual DAG)

```
main.py → api/app.py → api/autonomous.py → engines/autonomous/...
                       → api/registries.py → registry/registries.py
                       → api/tool_center.py → MCP handler dispatch
                       → api/tool_intelligence.py → verification & deduplication
                       → execution/permissions/auth.py → principal resolution
                       → execution/sandbox/runner.py → hardened exec path
                       → execution.permissions.rbac → scope/role enforcement
                       → models/providers.adapters → provider selection + health
                       → execution.runtime.executor → sandboxed code execution
                       → execution.monitoring.monitor → health checks
                       → core.intelligence.orchestrator → specialist dispatch
                       → core.intelligence.learning_engine → model updates
                       → core.identity.principal → auth principal
                       → core/intelligence.registry → registry lifecycle
                       → core.tasks.desktop → desktop integration
                       → agents/specialists.{roster, executor, planner} → specialist dispatch
                       → actions/* → native/MCP tool invocation
                       → dashboard/ → UI / API proxy
```

## Dead / disconnected / placeholder files

| File | Reason |
|---|---|
| `engines/mission30/quarantine.py:289` | `description` field uses `latest.failure_reason` without null guard — may crash on empty history |
| `engines/mission30/quarantine.py:626` | `self.state_machine.submit_to_temporary(...)` called but downstream consumers may not expect the new `failure_reason` key |
| `engines/reverse_engineering/catalog.py` | Contains `catalog_tools, provider_status_map` — imported but never asserted in any test; appears dead |
| `agents/planner.py` | Imports `core.intelligence.orchestrator` but has no outward callers beyond `agents/__init__.py` |
| `engines/security.engine` | Exists but no handlers reference it; no test imports it |
| `models/download_lfm.py` | Pure ML-download script; no orchestrator/agent references |
| `integrations/audit.py`, `integrations/diagnostics.py` | Standalone functions; no consumers outside `scripts/` |
| `bridge/native/` | Windows-native binaries; no Python integration hooks found |

## Duplicate / overlapping implementations

| Area | Overlapping files | Difference |
|---|---|---|
| **Capability profiles** | `models/capability_profiles/defaults.py`, `engines/mission30/common.py`, `engines/mission30/providers.py` | `defaults.py` seeds static profiles; `common.py` has shared utilities; `providers.py` has runtime provider coordinator — different concerns but overlap in `ProviderCoordinator` usage |
| **Sandbox/runner** | `execution/sandbox/runner.py`, `execution/sandbox/hardened_backend` | `runner.py` is the production entry; `hardened_backend` exists but is BLOCKED (no container/kernel isolation on this host) |

## Documentation reconciliation

| Report | Claim (exact) | Evidence (source) | Verdict |
|---|---|---|---|
| `MISSION_3_3_PROGRESS.md` 3.3.2 | "MCP gateway rate limiting not found/implemented" | `integrations/rate_limit.py` exists; `integrations/rate_limit_middleware.py` registers `RateLimitMiddleware` in `api/app.py:96` | **STALE** — rate limiting IS implemented; claim superseded |
| `FINAL_VERIFICATION_REPORT.md` 3.3.3 | "Hardened sandbox backend unavailable" | `execution/sandbox/hardened_backend` exists but BLOCKED (no Docker/podman/kernel namespaces); dev-only | **ACCURATE for production** |
| `FINAL_VERIFICATION_REPORT.md` 3.3.2 | "MCP gateway rate limiting not found/implemented" | Same as above — already stale by time of report | **STALE** |
| `00_FULL_REPOSITORY_FORENSIC_AUDIT.md` | "MCP rate limiting and migrations are absent" | Migration dir has 7 versions (`0001_initial_schema.py` through `0005_mission30.py`); `execution/rate_limit.py` and `rate_limit_middleware.py` exist | **SUPERSEDED** — both rate limiting and migrations exist in current HEAD |
| `12_FINAL_MISSION32_AUDIT.md` | "No orchestrator/specialist trace present" | 12 specialists are imported and referenced in `core/intelligence/orchestrator/engine.py`; specialist execution paths traced in audit | **SUPERSEDED** — all 12 traced in this audit |

---
*Auto-generated as part of Mission 33.1 forensic review.*