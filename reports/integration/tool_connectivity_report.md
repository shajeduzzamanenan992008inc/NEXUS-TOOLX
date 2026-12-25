# Tool Connectivity Report (Mission 21 §9/§10)

**Status: CONNECTED — three-level registry + secure execution bridge + composition all wired.**

## Capability registry (universal, §9)
- **Three-level ToolRegistryService** (`registry/service.py`): personal / project /
  global-verified scopes. Never auto-promotes private tools to global without
  admin/operator + explicit approval (`request_global_promotion` → `ApprovalRequest`).
- **Dedup + versioning + provenance:** `compute_dedup_hash` (namespace:name:desc:
  schema-keys), `ToolVersion` history with rollback, `ToolProvenance` (origin type,
  license, author, artifact SHA-256), `ToolDependency` (with approval gate),
  `ToolPermission` (risk level, required autonomy).
- **Discovery** (`engines/tool_discovery/engine.py`, Engine #19): tokenized SQL
  search, category/scope/trust filters, relevance ranking, `find_duplicates`.
  Tenant-isolated (own tenant OR approved-global) — verified in tests.
- **Tool sources represented** (`ToolSource`): native, ai_generated, agent_generated,
  imported, external_mcp, composed, benchmark_metadata. Each carries provenance + trust.

## Execution bridge (universal governance, §10)
`SecureExecutionEngine` (`execution/runtime/executor.py`, Engine #25) enforces, in order:
identity (principal) → RBAC `require_scope("tools:execute")` → emergency-stop check →
tenant-match (non-global) → revoked/quarantined block → UNTRUSTED-without-approval block →
autonomy-level enforcement (`enforce_autonomy`) → JSON-Schema input validation →
native-handler OR sandbox execution → timeout/resource limits → audit + security events.
- **Sandbox** (`execution/sandbox/runner.py` + `static_analyzer.py`): AST pre-audit blocks
  `subprocess`/`eval`/class-hierarchy-escape/`open('/etc/passwd')`; isolated-subprocess
  execution with CPU/mem/network policy and hard timeout. **Honest classification:**
  this is a *boundary control*, not a kernel-isolated sandbox (documented per §10).
- Verified: e2e stage `secure_execution_governance` executes `nexus.math.calculator`
  in-process (native handler) → `10/4 = 2.5`, `success`.

## Composition & federation (composed + external tools)
- **ToolCompositionEngine** (`engines/composition/engine.py`, Engine #23): DAG workflow
  validation, cycle detection, field mapping, retries, execution history.
- **MCP federation** (see mcp_connectivity_report): external tools import as UNTRUSTED.
- **Tool factory** (`engines/tool_creation/engine.py`, Engine #20): create → AST audit →
  sandbox smoke test → register; exposed as `nexus_create_tool` MCP tool.
- **Agent tool import** (`engines/agent_import/engine.py`, Engine #21): quarantined import.

## Duplicate-registration control
- Registry `register_tool` raises `ConflictError` on same (tenant, scope, namespace, name).
- `find_duplicates` surfaces dedup-hash collisions for operator review.
- Seed is idempotent (verified: second run seeded 0).
