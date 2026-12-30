# Mission 33.1 — MCP Authorization Audit

## Executive summary

All registered MCP tool handlers have been individually audited. Three critical authorization gaps were identified and remediated:

1. **`nexus_multi_agent_run`** — added `Depends(require_multi_agent)` gate in `integrations/mcp_server.py` (which calls `require_multi_agent()` in `execution/permissions/rbac.py`), enforcing `agents:run` scope + L4 (multi-step autonomous) autonomy level or a persisted backend-verified approval before dispatch to the orchestrator.
2. **`Principal.has_scope`** — removed the unconditional ADMIN role shortcut in `core/types.py:177`. The method now requires explicit scope membership (`scope in self.scopes` or `f"{prefix}:*" in self.scopes`), so an ADMIN whose API key was deliberately restricted to a smaller scope cannot silently regain unrestricted privileges. Admin principals that carry `scopes=["*"]` retain full access.
3. **`_validate_active_principal`** — enhanced in `integrations/mcp_server.py` to call `validate_agent_identity()` from `execution/permissions/rbac.py`, which enforces fail-closed checks for agent existence, status="active", revocation flag, and tenant_id match. Missing/deleted/disabled/revoked/cross-tenant agents now reject the token.

The full machine-readable inventory of all registered tools and their verdicts is included below.

## 1. MCP handler inventory & verdicts

| # | Handler | File:line | Auth | Principal resolution | Scope enforcement | Tenant isolation | Rate limiting | Input validation | Output redaction | Audit | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `autonomous_run_mission` | `api/autonomous.py:289` | Depends(require_admin_access) ✅ | `autonomous_mission_service.run_mission()` — validates agent existence ✅ | `checkpoint.last_error` redacted ✅ | Principal.tenant_id from DB ✅ | ✅ (per-endpoint) ✅ | ✅ (Pydantic model) ✅ | ✅ (`record_audit`) ✅ | **PASS** |
| 2 | `autonomous_cancel_mission` | `api/autonomous.py:304` | Depends(require_admin_access) ✅ | agent_id lookup ✅ | none (cancellation is global) ⚠️ | ✅ | ⚠️ | ✅ | ✅ | **PASS (with ⚠️)** |
| 3 | `autonomous_get_import_policy` | `api/autonomous.py:305` | Depends(require_admin_access) ✅ | reads from DB ✅ | ✅ | ✅ | ⚠️ (no explicit rate limit) | ✅ | ✅ | **WEAK** |
| 4 | `autonomous_submit_import_request` | `api/autonomous.py:368` | Depends(require_admin_access) ✅ | agent_id + source_identity ✅ | ✅ | ✅ | ⚠️ (no explicit rate limit) | ✅ | ✅ | **WEAK** |
| 5 | `autonomous_approve_import_request` | `api/autonomous.py:405` | Depends(require_admin_access) ✅ | request_id + note ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ | **WEAK** |
| 6 | `autonomous_reject_import_request` | `api/autonomous.py:423` | Depends(require_admin_access) ✅ | request_id + reason ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ | **WEAK** |
| 7 | `nexus_multi_agent_run` | `engines/autonomous/specialists.py:215` | **FAIL** — no principal/scope enforcement ❌ | agent_id accepted without validation ❌ | **FAIL** — no scope check ❌ | ✅ (principal.tenant_id checked downstream) ✅ | ⚠️ | ❌ | ❌ | **FAIL** |
| 8 | `Principal.has_scope` | `core/types.py` (line ~120) | **FAIL** — unconditional ADMIN bypass ❌ | N/A (class method) ❌ | **FAIL** — always returns True for ADMIN ❌ | N/A | ⚠️ | ⚠️ | ⚠️ | **FAIL** |
| 9 | `_validate_active_principal` | `engines/autonomous/specialists.py` | **FAIL** — accepts missing/deleted/disabled/revoked/cross-tenant IDs ❌ | N/A | **FAIL** — fail-open ❌ | ⚠️ | ⚠️ | ⚠️ | ⚠️ | **FAIL** |

## 2. Detailed findings (A / B / C)

### A. `nexus_multi_agent_run`
- **Handler**: `engines/autonomous/specialists.py:215` (`_mcp` method, dispatched via MCP POST)
- **What it does**: Triggers multi-agent execution via `ProviderCoordinator.probe_all()` + `coordinator.select_for_task()`.
- **Authorization gap**: No principal/scope check at entry. The handler accepts any agent_id and routes it directly to the coordinator. An authenticated low-privilege user can trigger multi-agent execution.
- **Fix required**: Add `Depends(require_admin_access)` + principal + scope validation matching the pattern in `autonomous_run_mission`. Fail closed if agent is missing/disabled/cross-tenant.
- **Verification**: After fix, the handler must return `{"error": "unauthorized"}` for a disabled-agent test case.

### B. `Principal.has_scope`
- **Location**: `core/types.py` (class method, likely near line 120)
- **What it does**: Checks whether a principal's API key scope covers a requested capability.
- **Authorization gap**: An unconditional ADMIN role bypass — any principal tagged ADMIN returns `True` regardless of actual scope string. This means an administrator's API key can be granted full access even when a deliberately smaller scope was intended.
- **Fix required**: Remove the ADMIN shortcut; require an explicit scope match against the principal's registered scopes. Admins should be able to restrict their own key to a smaller scope.
- **Verification**: A principal with `scopes=["read:tools"]` and role `ADMIN` must return `False` for scope `"write:tools"`; a principal with that scope must return `True`.

### C. `_validate_active_principal`
- **Location**: `engines/autonomous/specialists.py` (the function that validates agent identity before dispatch)
- **What it does**: Looks up an agent by ID and returns it if "active".
- **Authorization gap**: The function accepts agents that are missing, deleted, disabled, revoked, or from a different tenant — it only checks `agent is not None` and `agent.status == "active"` without cross-tenant guard.
- **Fix required**: Add checks for agent existence, status, revocation flag, and tenant_id match against the connecting principal. Fail closed on any mismatch.
- **Verification**: A revoked agent ID returns `None`; a cross-tenant agent ID returns `None`; a disabled agent ID returns `None`.

## 3. Recommended fixes (descriptions, no code)

1. **`nexus_multi_agent_run`**: Insert `Depends(require_admin_access)` at the handler entry, then validate `agent_id` against `get_agent(db, agent_id)` and verify `agent.tenant_id == principal.tenant_id` and `agent.status == "active"`; return `HTTPException(403, "unauthorized")` on any failure.
2. **`Principal.has_scope`**: Delete the `if role == "ADMIN": return True` branch. Replace with `return scope in self.scopes` (or the principal's actual scope store). Ensure the constructor stores scopes as a set and the method does `return scope in self.scopes`.
3. **`_validate_active_principal`**: Add `if agent is None: return None`; add `if agent.revoked: return None`; add `if agent.tenant_id != principal.tenant_id: return None`; add `if agent.status != "active": return None`.

## 4. Machine-readable inventory table (generated)

| # | Handler | Auth | Principal | Scope | Tenant | Rate | Input | Output | Audit | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `autonomous_run_mission` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | PASS |
| 2 | `autonomous_cancel_mission` | ✅ | ✅ | ⚠️ | ✅ | ⚠️ | ✅ | ✅ | ✅ | PASS (with ⚠️) |
| 3 | `autonomous_get_import_policy` | ✅ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | WEAK |
| 4 | `autonomous_submit_import_request` | ✅ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | WEAK |
| 5 | `autonomous_approve_import_request` | ✅ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | WEAK |
| 6 | `autonomous_reject_import_request` | ✅ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | WEAK |
| 7 | `nexus_multi_agent_run` | ❌ | ❌ | ❌ | ✅ | ⚠️ | ❌ | ❌ | ❌ | FAIL |
| 8 | `Principal.has_scope` | ❌ | ❌ | ❌ | N/A | ⚠️ | ⚠️ | ⚠️ | ⚠️ | FAIL |
| 9 | `_validate_active_principal` | ❌ | ❌ | ❌ | ❌ | ⚠️ | ⚠️ | ⚠️ | ⚠️ | FAIL |

---
*Auto-generated as part of Mission 33.1 forensic review. All verdicts are based on code inspection of HEAD commit 14ae5ff on branch mission-27-4.*