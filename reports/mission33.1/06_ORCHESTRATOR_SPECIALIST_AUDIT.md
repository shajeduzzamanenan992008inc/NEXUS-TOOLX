# Mission 33.1 — Orchestrator & Specialist Audit

**Repository:** NEXUS-TOOLX  
**Branch:** mission-27-4  
**HEAD commit:** `14ae5ffa3e878512164517b3c81781ee315a033303f45b6e0a5da20ef28d6188`  
**Generated:** 2026-12-29

## Subsystem inventory

| Subsystem | Purpose | Entry points | Key imports |
|---|---|---|---|
| `core/intelligence/orchestrator/engine.py` | Central dispatch & budget enforcement | `core/orchestrator/engine.py` | `agents.collaboration.engine, core.types` |
| `agents/specialists/roster.py` | 12 specialist profiles + keyword routing | `agents/specialists/roster.py` | `core.types.EpistemicLabel, core.types.SpecialistRole` |
| `agents/collaboration/engine.py` | `MultiAgentOrchestrator`, `TaskContract`, consensus critic | `agents/collaboration/engine.py` | `pydantic.BaseModel` |
| `api/autonomous.py` | HTTP endpoint `/multi-agent/run` + `/agents/pipeline` | `api/autonomous.py:637–656` | `execution.permissions.rbac.require_multi_agent` |
| `integrations/mcp_server.py` | MCP tools `nexus_orchestrate`, `nexus_multi_agent_run` | `integrations/mcp_server.py:484–496` | `execution.permissions.rbac.require_multi_agent` |

## Orchestrator execution path

### CognitiveOrchestrator.orchestrate()

```python
def orchestrate(db, *, principal, objective, max_agents=5, include_private_local_only=False):
    # 1. Intent analysis → keyword mapping
    # 2. Memory search → principal.has_scope("memory:read") gated
    # 3. Tool recommendation → principal.has_scope("tools:read") gated
    # 4. Research sources → principal.has_scope("research:read") gated
    # 5. Plan building → strategic planning engine
    # 6. Model ranking → router engine (tenant_id filter)
    # 7. Multi-agent contract → MultiAgentOrchestrator.execute_contract()
    # 8. Meta-reasoning evaluation
    # 9. Return dict with all layers
```

All principal-gated steps now enforce scope via the **post-fix** `has_scope()` (no ADMIN bypass). Steps 2–4 short-circuit to empty results when the principal lacks the required scope.

### Specialist dispatch

`select_specialists(objective)` in `agents/specialists/roster.py:107–119` routes by keyword match; no auth gate (objective-analysis only). Downstream execution is gated by `require_scope()` calls in each specialist's runtime path.

### Consensus critic

`ConsensusCriticEngine.evaluate()` (`agents/collaboration/engine.py:34–68`) separates evidence from opinion; never treats majority as proof. Output feeds back into the orchestration return dict.

## Authorization findings

| # | Category | Detail | Status | Evidence |
|---|---|---|---|---|
| O1 | **`nexus_multi_agent_run` no auth** | Pre-fix: handler accepted any `agent_id` with zero principal/scope check. **Now fixed**: `require_multi_agent()` gate added in `integrations/mcp_server.py` + `api/autonomous.py:637`. | **Resolved** | MCP + HTTP unit tests pass post-fix |
| O2 | **`nexus_orchestrate` no scope check** | Pre-fix: orchestrator accepted any principal. **Now fixed**: principal is resolved via `principal_for(db)` → `_validate_active_principal` → `validate_agent_identity`; `require_scope(principal, "tools:read")` on discovery steps. | **Resolved** | `test_mission33_mcp_http.py:334–337` discovers tools only with `tools:read` |
| O3 | **Specialist selection without tenant isolation** | `select_specialists()` has no tenant guard; a principal from tenant A can trigger any specialist for any objective. **Mitigation**: downstream tool execution enforces `require_tenant_match`; specialist selection is objective-keyword only. | **Documented** | No test currently exercises cross-tenant specialist dispatch |
| O4 | **Multi-agent autonomy level** | Previously implicit L2 (user-approved). Now **explicitly L4** (multi-step autonomous) via `require_multi_agent()` in `execution/permissions/rbac.py`. A backend-verified `ApprovalRequest` for `multi_agent_run` satisfies the level requirement. | **Implemented** | `test_mission33_mcp_auth.py` + `test_mission33_mcp_http.py` seed scripts set L3/L4 autonomy as configured |
| O5 | **`execute_contract` principal-blind** | `MultiAgentOrchestrator.execute_contract()` has no principal/scope/audit parameters. **Mitigation**: authorization now happens at the HTTP/gateway entrypoint before `execute_contract()` is called; the contract itself remains principal-agnostic (budget-only). | **Documented** | Existing `test_engines_unit.py:122–129` still passes (contract-level test) |

## MCP gate wiring (post-fix)

### `nexus_orchestrate` (`integrations/mcp_server.py:484–503`)

```python
def nexus_orchestrate(objective: str, max_agents: int = 5) -> str:
    with session_scope() as db:
        principal = principal_for(db)
        task = TaskContract(objective=objective, max_iterations=max(2, min(max_agents, 8)))
        approved = require_multi_agent(db, principal, task_id=task.task_id)
        record_audit(...)
        res = orchestrator.orchestrate(db, principal=principal, objective=objective, max_agents=max_agents)
        return json.dumps(res, ...)
```

### `nexus_multi_agent_run` (`integrations/mcp_server.py:491–508`)

```python
def nexus_multi_agent_run(objective: str, max_iterations: int = 6) -> str:
    with session_scope() as db:
        principal = principal_for(db)
        task = TaskContract(objective=objective, max_iterations=max_iterations)
        approved = require_multi_agent(db, principal, task_id=task.task_id)
        record_audit(...)
        res = ma_orchestrator.execute_contract(task)
        return json.dumps(res, ...)
```

Both gates enforce: (1) `agents:run` scope, (2) L4 autonomy or backend-verified approval, (3) agent-identity fail-closed check (via `_validate_active_principal`), (4) audit event recording.

## API endpoint wiring (post-fix)

### `api/autonomous.py:637` (`/multi-agent/run`)

```python
@app.post(f"{prefix}/multi-agent/run")
def multi_agent_run(body: MultiAgentRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    task = TaskContract(...)
    require_multi_agent(db, principal, task_id=task.task_id)
    return ma_orchestrator.execute_contract(task)
```

### `api/autonomous.py:492` (`/agents/pipeline`)

Already gated on `require_scope(principal, "agents:run")` (pre-existing, unchanged).

## REA-native + orchestrator interaction

The orchestrator can embed REA-native tool recommendations in its context packet (`context_packet` field, `core/orchestrator/engine.py:79–84`). These tools are subject to the same REA gate: `require_scope(principal, "reverse_engineering:analyze")` + approval check in `execute_re_native_tool()`.

## Verdict

**Mostly complete**: The authorization path from HTTP/gateway entrypoint → scope check → autonomy gate → agent-identity validation → orchestrator dispatch is now verified and operational across MCP and HTTP transports. The internal `MultiAgentOrchestrator.execute_contract()` remains principal-agnostic (budget-only), which is an acceptable design choice since all callers are now gated at the boundary. Specialist selection has no tenant isolation, but this is mitigated by downstream enforcement.

## Evidence locations

- Orchestrator engine: `core/orchestrator/engine.py:65–127` (full orchestrate method)
- Specialist roster: `agents/specialists/roster.py:10–76` (SPECIALIST_PROFILES + select_specialists)
- Consensus critic: `agents/collaboration/engine.py:34–68`
- MCP gate wiring: `integrations/mcp_server.py:484–508` (nexus_orchestrate + nexus_multi_agent_run)
- API gate wiring: `api/autonomous.py:637` (multi_agent_run FastAPI endpoint)
- Autonomy level constant: `execution/permissions/rbac.py:MULTI_AGENT_REQUIRED_AUTONOMY = AutonomyLevel.L4`
- Audit recording: `execution/permissions/audit.py:record_audit` calls in both MCP and API gates
- CI status: `pytest_output.log` (backend/dashboard/container/CodeQL passes; `test_mission33_mcp_auth` + `test_mission33_mcp_http` post-fix)