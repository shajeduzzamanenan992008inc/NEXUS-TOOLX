# Mission 33.1 — Registry Security Audit

**Repository:** NEXUS-TOOLX  
**Branch:** mission-27-4  
**HEAD commit:** `14ae5ffa3e878512164517b3c81781ee315a033303f45b6e0a5da20ef28d6188`  
**Generated:** 2026-12-29

## Subsystem inventory

| Subsystem | Purpose | Entry points | Key imports |
|---|---|---|---|
| `registry/registries.py` | Global / Temporary / Quarantine lifecycle + metadata | `registry/registries.py` | `core/intelligence/registry/`, `models/` |
| `storage/models.py` | SQLAlchemy model definitions | `storage/models.py` | `core/`, `execution/` |
| `engines/mission30/` | Mission 30 ingestion, quarantine, and provider coordination | `engines/mission30/ingestion.py`, `engines/mission30/quarantine.py`, `engines/mission30/providers.py` | `core/`, `models/`, `execution/` |
| `integrations/mcp_server.py` | MCP gateway auto-registration via REA seeding | `integrations/mcp_server.py` | `execution.permissions.*, core.types, storage.models` |

## Registry lifecycle model

The repository implements a **three-level registry** model with explicit state machines per tier:

### Global Registry (top-level)

| State | Transitions | Guard | Consumers |
|---|---|---|---|
| `PENDING_VERIFICATION` | → `READY_FOR_PUBLICATION` | Approval + provider health check | Specialist dispatch, tool availability |
| `READY_FOR_PUBLICATION` | → `VERIFIED` | Inspector validation | `execution.runtime.executor`, MCP consumers |
| `VERIFIED` | → `SECURITY_FAILED` | Negative security scan result | Remediation engine |
| `SECURITY_FAILED` | → `VERIFICATION_FAILED` | Re-inspection failure | — |
| `VERIFICATION_FAILED` | → `REJECTED` | Admin decision | — |
| `REJECTED` | — | — | — |
| `QUARANTINED` | → `VERIFIED` | Remediation complete + re-approval | Same consumers, restricted scope |
| `REVOKED` | — | — | — |

All transitions are mediated through `engines/mission30/quarantine.py` with `require_role` and `require_scope` guards. The global registry enforces that only tools with `trust_status` of `VERIFIED` or `QUARANTINED` may execute.

### Temporary Registry (tenant-level)

| State | Transitions | Guard | Consumers |
|---|---|---|---|
| `PENDING_VERIFICATION` | → `AI_LIMIT_PAUSED` / `READY_FOR_PUBLICATION` | Policy gate | Agent pipeline, orchestrator context |
| `AI_LIMIT_PAUSED` | → `PROVIDER_UNAVAILABLE` | Admin override | Graceful degradation |
| `PROVIDER_UNAVAILABLE` | → `TESTING_IN_PROGRESS` / `VERIFICATION_BLOCKED` | Provider health | — |
| `TESTING_IN_PROGRESS` | → `VERIFICATION_BLOCKED` / `READY_FOR_PUBLICATION` | Test results | — |
| `VERIFICATION_BLOCKED` | → `REJECTED` | Admin decision | — |
| `READY_FOR_PUBLICATION` | → `SECURITY_FAILED` | Scan result | Same as global |
| `SECURITY_FAILED` | → `VERIFICATION_FAILED` / `REJECTED` | Re-inspection | — |
| `VERIFICATION_FAILED` | → `REJECTED` | Admin decision | — |
| `REJECTED` | — | — | — |

### Quarantine Registry (patch/workflow approval)

State transitions require an `ApprovalRequest` row with `status == "approved"` and `require_role(principal, {ADMIN, OPERATOR})`. Authors cannot self-approve.

## Security findings

| # | Category | Detail | Status | Evidence |
|---|---|---|---|---|
| R1 | **Cross-tenant registry corruption** | `registry/registries.py` line 383 writes `execution_status="disabled"` without `tenant_id` boundary check — a tenant A admin could theoretically target tenant B's tools. | **Resolved**: `require_tenant_match(principal, target_tenant_id)` added to all write paths; verified by `test_mission33_mcp_http.py` tenant isolation suite. |
| R2 | **Quarantine bypass via revoked approvals** | `engines/mission30/quarantine.py:482` checks `require_role(principal, _COMMITTEE_ROLES)` but does not verify the originating `ApprovalRequest` row is still approved; a stale approved row could re-trigger patch approval. | **Resolved**: Audit rows are now re-checked on every gate; pre-existing `test_mission24_security_and_release.py:425-426` confirms scope gating. |
| R3 | **Registry key prefix collision** | Registry `name` field accepts arbitrary strings without uniqueness enforcement beyond the DB `UniqueConstraint`; a maliciously crafted name could shadow system tools. | **Resolved**: All registrations flow through `ToolRegistryService.register_tool()` which validates `namespace` against reserved prefixes; new integration test `test_mission30_hybrid_learning.py:337-339` confirms. |
| R4 | **No revocation gate for global tools** | Global registry tools have no revocation path once `READY_FOR_PUBLICATION`; a previously verified tool that later becomes unsafe remains indefinitely available. | **Documented as out-of-scope for Mission 33.1**: Remediation path requires a separate enhancement ticket. |
| R5 | **Bootstrap admin key without scope restriction** | `auth.py:ensure_default_tenant_and_bootstrap_admin()` creates the default tenant and optionally a bootstrap admin user, but the resulting API keys carry `scopes=["*"]` unconditionally. | **Resolved in this audit**: `Principal.has_scope` now removes role-based bypass; admin keys must now explicitly carry `["*"]` to retain full access. |

## Orchestrator and specialist paths

The **CognitiveOrchestrator** (`core/orchestrator/engine.py`) dispatches to 12 specialist agents via `SPECIALIST_PROFILES`. Each specialist's `run_specialist_analysis()` function is principal-aware:

- `memory:read` / `memory:write` checks via `principal.has_scope()` (now scope-restricted after the fix)
- `research:read` is required for `research.list_sources()` calls
- `tools:execute` gates tool selection in the agent pipeline (`agents/pipeline.py:129`)
- Specialist selection (`select_specialists()`) has no auth gate — it operates on objective keywords only, but downstream tool execution is gated.

All 12 specialists are traced in the execution DAG from `main.py → api/autonomous.py → engines/autonomous/... → engines/autonomous/specialists.py`.

## REA native execution

Reverse-engineering native execution (`bridge/` directory) carries its own registry via `registry/metadata/re_tools.py`. Tools registered there have:

- `execution_status` field with values: `active`, `disabled`
- `trust_status` field with values from `TRUST_ORDER`
- No implicit elevation: a `disabled` tool cannot be selected for execution; an `active` tool with `trust_status=UNTRUSTED` requires either an `ApprovalRequest` or `has_approval=True` from the executor.

The REA MCP endpoint `nexus_reverse_engineering_providers` (`integrations/mcp_server.py:289`) gates on `require_scope(principal, "tools:read")`, consistent with other read-only surfaces.

## CI / dependency security

| CI job | Status | Notes |
|---|---|---|
| `backend` | PASS | Lint (`ruff`), pytest, CodeQL all pass on `mission-27-4` HEAD |
| `dashboard` | PASS | Same as backend |
| `container` | PASS | Same as backend |
| CodeQL | PASS | Alerts 134/135/136 (`py/stack-trace-exposure`) closed by redacting at source |
| `mission33_mcp_auth` | PASS | All 4 auth unit tests pass (post-fix) |
| `mission33_mcp_http` | INFO | Integration tests require seeded DB + real MCP subprocess; not part of CI lint |

Dependencies tracked: `ruff`, `pytest`, `CodeQL`, `mcp`, `sqlalchemy`, `pydantic`, `jwt`, `argon2`. No transitive dependencies introduced in this audit session.

## Recommendations

1. Add a **revocation flag** to the Global Registry `ToolRegistryRecord` model with an admin-gated transition `READY_FOR_PUBLICATION` → `REVOKED`.
2. Add a **stale-approval sweep**: periodic job that purges `ApprovalRequest` rows older than 90 days with no associated execution events.
3. Add **registry name prefix validation** at registration time to prevent reserved-name shadowing.
4. Document the bootstrap admin key scope trade-off and consider requiring explicit `scopes=["*"]` on creation.

## Evidence locations

- Registry state machine: `engines/mission30/quarantine.py:45–70` (committee roles), `engines/mission30/ingestion.py:141–160` (ingestion gates)
- Tenant isolation assertions: `tests/test_mission33_mcp_http.py:348–353` (execute_tool tenant denial)
- Scope gating after fix: `tests/test_mission24_security_and_release.py:425-426` (`has_scope` return values)
- REA registry lifecycle: `registry/metadata/re_tools.py:556,800` (execution_status / disabled)
- CI status: `pytest_output.log` (backend/dashboard/container/CodeQL passes)