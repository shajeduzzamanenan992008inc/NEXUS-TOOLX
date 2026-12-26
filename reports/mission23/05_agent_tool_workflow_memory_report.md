# Mission 23 — Agent, Tool, Workflow & Memory Integration Report

## Agent execution pipeline (`agents/pipeline.py`, new)
Implements: User Request → Intent Analysis → Planning → Agent Selection →
Capability Discovery → Tool Selection → Permission Check → Execution → Result
Validation → Memory Update → Final Response.

- Shared deterministic intent analyzer extracted at module level in
  `core/orchestrator/engine.py` (`analyze_intent`) and reused by orchestrator + pipeline.
- Agent selection uses the 13 specialist profiles via `MultiAgentOrchestrator.select_specialists`.
- Capability discovery uses tenant-isolated `UniversalToolDiscoveryEngine.recommend`.
- Tool selection accepts only APPROVED, non-revoked, non-benchmark tools with
  safely derivable parameters (calculator/text metrics/hash/stats only; no guessing).
- Permission check enforces `tools:execute`; missing scope records a
  `agent_tool_permission_denied` security event and skips execution.
- Execution always goes through `SecureExecutionEngine` (RBAC, trust, schema,
  sandbox, audit). Output validation recorded.
- Bounded multi-agent collaboration receives shared context from memory + tool result;
  `majority_is_proof` remains false; loop detection/budgets unchanged.
- Memory update requires `memory:write`; secret blocking applies.
- API: `POST /api/v1/agents/pipeline` (requires `agents:run`).
- Audit: `agent.pipeline_run`.

**Verified** (`test_agent_pipeline_end_to_end_tool_memory_and_tenant_isolation`):
real tool discovery → permission check → calculator `6*7=42.0` execution →
validation → agent memory stored → retrieval → tenant isolation → soft delete →
viewer 403 → restricted principal denied tool execution with security event.

## Tool execution infrastructure
- Unified interface in `SecureExecutionEngine` now handles: native handlers,
  sandboxed stored Python source, and **external MCP tools** (approved only).
- External MCP execution verified end-to-end: imported federated tool executed
  via pooled SDK client → remote NEXUS MCP server → nested governed calculator
  execution → `42.0`, recorded with `sandbox_mode="external_mcp"`.
- `origin_ref` persisted in tool `compatibility` JSON (and provenance fallback).
- Existing enforcement preserved: UNTRUSTED/revoked/quarantined blocked,
  benchmark metadata non-executable, input/output schema validation, audit/metrics.

## Workflow & automation (`engines/composition/engine.py`)
Added/verified:
- **Conditional branching**: restricted non-eval `when` expressions
  (`$steps.<id>.<field> <op> literal`, ops `== != > >= < <= in "not in`).
- **Parallel execution**: topologically grouped levels; independent steps in one
  level run in bounded thread pool (max 4) with per-thread DB sessions; parent
  commits before spawning; SQLite WAL + `busy_timeout=5000`.
- **Retries**: bounded 0–3 attempts per step.
- **Failure handling**: default stop; `on_error: continue` yields `partial` status.
- **Human approval steps**: `requires_approval: true` → 409 `approval_required`
  until an approved `ApprovalRequest(action_type=workflow_execute)` exists;
  added `POST /api/v1/workflows/{id}/request-approval`; admin/operator decides.
- **Cancellation & timeout**: runtime monitor emergency stop/cancel + workflow timeout → `cancelled`/`failed`.
- **History**: `WorkflowExecution` records step results, attempts, output, error, duration.
- **Security**: every step executes through `SecureExecutionEngine`; tenant checks intact.
- **NEEDS**: scheduled execution is **not implemented** (documented as not supported).

**Verified** (`test_workflow_branching_parallel_retry_approval_and_cancellation`):
parallel level + conditional skip; retry attempts=3 + partial continue; approval
gate blocked then approved then succeeded (result 8.0); emergency stop cancelled;
viewer cannot create workflow (403).

## Memory & knowledge integration
- `memory/engine.py`: non-empty search now requires a real lexical/embedding
  match; unrelated records are no longer returned.
- Agent pipeline reads memory into shared context and writes an authorized
  `agent` memory record; retrieval verified.
- Tenant isolation verified (second tenant gets empty results); deletion verified.
- Vector search remains deterministic lexical feature-hash (`embedding_method:
  lexical_hash_v1`), explicitly **not** neural; pgvector/PostgreSQL storage is
  **BLOCKED** (no PostgreSQL runtime here).
- Retrieved memory is used as context items only, never as executable instructions.
- Secret patterns remain blocked with security event + 403.
