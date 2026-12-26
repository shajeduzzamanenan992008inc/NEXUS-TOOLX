# Developer Guide — Agents, Tools, Workflows, Tests

## Agent execution pipeline

`agents/pipeline.py` implements the full lifecycle:
User Request -> Intent Analysis -> Planning -> Agent Selection -> Capability
Discovery -> Tool Selection -> Permission Check -> Execution -> Result
Validation -> Memory Update -> Final Response.

API: `POST /api/v1/agents/pipeline` (requires `agents:run`):
```json
{
  "objective": "calculator: calculate 6*7 using the calculator tool",
  "max_agents": 5,
  "allowed_tool_names": null
}
```
- Tool execution always goes through `SecureExecutionEngine` (RBAC, trust state,
  schema validation, sandbox, audit). The pipeline only derives parameters for
  known deterministic tool shapes (`nexus.math.calculator`, `nexus.text.text_metrics`,
  `nexus.security.digest_hash`, `nexus.data.stats_summary`) and never guesses
  arbitrary inputs.
- An agent without `tools:execute` is denied execution and a security event is recorded.
- Memory updates require `memory:write`; secrets are blocked by the memory engine.
- Multi-agent collaboration uses bounded `TaskContract` budgets, loop detection,
  and `majority_is_proof = False`.

Specialist roles live in `agents/specialists/roster.py` (13 deterministic profiles).
Multi-agent endpoint: `POST /api/v1/multi-agent/run`.
External agent registration: `POST /api/v1/agents` (scoped API keys).

## Tool development

Native tools: add a spec and handler in `registry/metadata/native_tools.py` and
register via `register_native_handler`; seed is idempotent.

AI/sandboxed tools: `POST /api/v1/tools/factory` (or MCP `nexus_create_tool`).
The factory runs AST static analysis, a sandbox smoke test, registers a
personal-scope tool in `TESTED` state, and stores source in `ToolVersion`.
Promotion to `APPROVED`/`global` requires verification and admin/operator approval.

Security rules:
- Tools start `UNTRUSTED` when imported/federated; execution is blocked until reviewed/approved.
- Input and output are validated against JSON Schema.
- Benchmark metadata records are non-executable.
- Execution records (`ToolExecution`), usage metrics, and audit events are persisted.

## Workflow development

Create with `POST /api/v1/workflows`; execute with `POST /api/v1/workflows/{id}/execute`.

Step fields:
- `id` (unique), `tool_id` (registered tool), `depends_on` (list of step ids)
- `input_mapping`: literal values or `$input.x` / `$steps.<id>.<field>` references
- `when`: restricted condition, e.g. `"$steps.s1.result == 2"`, `"$input.flag == false"`, `"$steps.s1.words > 0"`; operators `== != > >= < <= in "not in"`
- `retries`: 0–3 attempts
- `on_error`: `"stop"` (default) or `"continue"` (final status `partial` if a step failed)
- `requires_approval`: `true` blocks execution (409 `approval_required`) until an
  ApprovalRequest is approved:
  1. `POST /api/v1/workflows/{id}/request-approval`
  2. admin/operator: `POST /api/v1/approvals/{approval_id}/decide` with `{"decision": "approved"}`

Approval is enforced only from persisted `ApprovalRequest` rows (server-side);
client-supplied `has_approval` fields are removed/ignored. Tool execution approval
uses `POST /api/v1/tools/{id}/request-approval` and the same decide endpoint.

Execution engine behaviour: topological levels; independent steps in the same
level run in bounded parallel threads (max 4, each with its own DB session);
cycles rejected; emergency stop / cancellation marks execution `cancelled`;
workflow timeout enforced. Every step executes through `SecureExecutionEngine`,
so workflows cannot bypass authorization.

Scheduled execution is **not implemented**; the background worker supports
extension point `workers/worker.py`.

## Memory & knowledge

- 8 categories; tenant isolation enforced on every query; secret patterns blocked
  with security events; soft/hard delete; version history; TTL expiry.
- Retrieval uses a deterministic lexical feature-hash embedding (`embedding_method:
  lexical_hash_v1`), explicitly **not** a neural embedding. pgvector is supported
  only when PostgreSQL + pgvector is provisioned (unverified here).
- Non-empty searches only return records with an actual lexical/embedding match.
- Retrieved memory is treated as context data, never as privileged instructions.

## MCP federation

See `docs/mcp_clients.md`. Connection registration validates transport, blocks
SSRF/metadata endpoints and shell metacharacters, encrypts credentials and
`stdio_env` values. Discovery imports tools as `UNTRUSTED` with `mcp.<connection>`
namespace isolation and collision detection. Approved external tools execute
through the pooled SDK client.

## Testing

```bash
# mainline test suite (isolated SQLite per test)
.venv/Scripts/python.exe -m pytest -v

# lint mainline
.venv/Scripts/python.exe -m ruff check api integrations main.py models/router models/providers/adapters.py ... tests/test_*.py

# integration commands
.venv/Scripts/python.exe main.py integration-audit
.venv/Scripts/python.exe main.py integration-health
.venv/Scripts/python.exe main.py integration-test

# dashboard
cd dashboard && npm ci && npm run build && npm run lint
```

New tests (Mission 23):
- `tests/test_mission23_provider_runtime.py` — mock OpenAI-compatible server: health, models, auth failure, retry, streaming, deterministic label.
- `tests/test_mission23_mcp_client.py` — real stdio MCP SDK client lifecycle + real federation discover/health/execute/revoke + config file validation.
- `tests/test_mission23_platform.py` — diagnostics/dashboard data, provider API lifecycle (mock), agent pipeline + tool execution + memory isolation, workflow branching/parallel/retry/approval/cancellation, security isolation.

New tests (Mission 24/25):
- `tests/test_mission24_security_and_release.py` — approval bypass rejection, role escalation guard, production config validation, tenant signup guard, encryption rotation/invalid ciphertext, security headers/version/readiness, backup/restore integrity and isolated recovery, worker graceful shutdown, external MCP output bounds.
- `tests/test_mission24_mcp_http.py` — real Streamable HTTP MCP server + official SDK client lifecycle/reconnect/error handling and federation over HTTP (discover, ping, approval-gated remote execute, revoke).

Mocks are always identified as mocks in test docstrings; tests without credentials
report real-provider execution as BLOCKED.
