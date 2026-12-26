# Mission 24.6 — Agent & Tool Execution Validation

## Implementation audit
- `agents/pipeline.py` runs: intent analysis (`core/orchestrator/engine.py::analyze_intent`) → plan (`StrategicPlanningEngine`) → specialist selection (13 deterministic roles) → memory context (tenant-isolated, scope-checked) → tool discovery (`UniversalToolDiscoveryEngine.recommend`) → tool selection (APPROVED, non-revoked, non-benchmark, derivable params only) → permission check (`tools:execute`) → `SecureExecutionEngine.execute_tool` (RBAC, trust, autonomy, input/output JSON Schema, sandbox/external MCP, audit, metrics) → validation → bounded multi-agent collaboration → memory update (`memory:write`, secret blocking) → final response + audit (`agent.pipeline_run`).
- Agents cannot bypass `SecureExecutionEngine`: the pipeline holds only the executor instance; no direct sandbox calls.
- Tool parameter derivation is limited to known deterministic shapes: `nexus.math.calculator`, `nexus.text.text_metrics`, `nexus.security.digest_hash`, `nexus.data.stats_summary`; required-param tools without a safe shape are not guessed.
- Multi-agent specialists are deterministic algorithms, not LLM calls; the report explicitly does not treat them as real AI reasoning. Model-driven specialist execution remains a future capability.

## Verified end-to-end (real local API/DB/tool)
`test_agent_pipeline_end_to_end_tool_memory_and_tenant_isolation` (existing, re-run PASS):
- request `calculator: calculate 6*7` → real calculator execution `42.0` → validation → agent memory stored/retrieved → second tenant isolation → soft delete → viewer 403;
- restricted principal (API key agent without `tools:execute`) → tool execution skipped, `agent_tool_permission_denied` security event recorded;
- audit `agent.pipeline_run` present.

`test_client_has_approval_flag_cannot_bypass_tool_or_workflow_approval` (PASS):
- UNTRUSTED tool execution with forged client flag → 403;
- dev requests tool approval → viewer/developer decide 403 → admin approves → execution succeeds `2+2=4.0`;
- second decide rejected 409;
- cross-tenant approval access rejected.

`test_federation_streamable_http_discover_health_approval_and_remote_execute` (PASS):
- imported UNTRUSTED external MCP tool blocked with forged approval → approval requested by developer → admin approves → execution via external MCP bridge returns remote result `64.0`, `sandbox_mode=external_mcp`.

`test_tool_approval_cannot_be_used_by_wrong_actor` (PASS): approval granted to developer A not usable by developer B.

## Enforcement matrix
| Control | Status | Evidence |
|---|---|---|
| Agent permission (`agents:run`, `memory:write`) | PASS | scope checks + tests |
| Tool permission (`tools:execute`) | PASS | denial test + security event |
| UNTRUSTED/revoked/quarantine block | PASS | executor tests + forged-approval test |
| Input JSON Schema validation | PASS | executor code + existing tool tests |
| Output validation | PASS | executor schema check; `output_invalid` status; pipeline validation flag |
| Execution timeout | PASS (code/existing tests) | sandbox timeout; external MCP read timeout; API param limited 0.5–60s |
| Cancellation | PASS | runtime monitor emergency stop blocks tool/workflow; test cancellation |
| Error propagation | PASS | execution status/error recorded; pipeline returns error info; no fabricated success |
| Retry limits | PASS | provider retries 2; workflow retries 0–3; MCP pool 3 attempts |
| Memory update authorization | PASS | requires `memory:write`; secret blocking test |
| Tenant boundaries | PASS | second-tenant memory/workflow/tool isolation tests |
| Audit history | PASS | audit + security events + ToolExecution persisted |

## Warnings / limits
- Agent pipeline cannot execute arbitrary/untrained tools from natural language; only approved tools with safe parameter derivation. This is a deliberate honesty/safety constraint.
- No real LLM-driven planning or specialist reasoning was validated (no provider credentials).
- Tool approval self-approval by an admin is currently allowed (admin requests and approves own request); separation-of-duties for single-admin deployments is acceptable, but multi-admin organisations may want an explicit no-self-approval policy later (documented as a possible enhancement, not a vulnerability in the current role model).
