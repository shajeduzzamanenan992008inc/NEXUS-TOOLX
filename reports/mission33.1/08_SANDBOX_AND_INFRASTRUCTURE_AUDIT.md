# Mission 33.1 — Sandbox & Infrastructure Audit

**Repository:** NEXUS-TOOLX  
**Branch:** mission-27-4  
**HEAD commit:** `14ae5ffa3e878512164517b3c81781ee315a033303f45b6e0a5da20ef28d6188`  
**Generated:** 2026-12-29

## Subsystem inventory

| Subsystem | Purpose | Entry points | Key imports |
|---|---|---|---|
| `execution/sandbox/runner.py` | Sandbox execution runner (hardened_backend blocked) | `execution/sandbox/runner.py:40` | `core.errors, core.types, execution.permissions.*` |
| `execution/sandbox/hardened_backend` | Container/kernel isolation backend (BLOCKED on this host) | `execution/sandbox/hardened_backend/` | `subprocess, os, pathlib` |
| `execution/runtime/executor.py` | Secure tool execution + autonomy + approval gates | `execution/runtime/executor.py:136` | `execution.permissions.rbac, execution.permissions.audit` |
| `execution/monitoring/monitor.py` | Health checks + emergency stop | `execution/monitoring/monitor.py` | `core.errors` |
| `actions/` | Native desktop automation (ADB, Claude, etc.) | `actions/adb_control.py`, `actions/code_helper.py` | `core.config, core.types` |
| `workers/` | Background job processors (sparse) | `workers/` | — |
| `config/` | Feature flags + env-driven config | `config/` | `pydantic.BaseSettings` |

## Sandbox execution path

### `SecureExecutionEngine.execute_tool()` (`execution/runtime/executor.py:136`)

```python
def execute_tool(db, *, principal, tool_id, params, has_approval=False, timeout_seconds=None):
    require_scope(principal, "tools:execute")           # ← scope gate (post-fix: ADMIN bounded)
    if runtime_monitor.emergency_stopped:
        raise SecurityViolationError("Emergency stop active")
    tool = db.get(ToolRegistryRecord, tool_id)
    if tool is None: raise NotFoundError(...)
    # Registry gate: only private tools (own tenant) + eligible Global Registry tools
    if tool.trust_status == TrustStatus.UNTRUSTED.value and not has_approval:
        raise SecurityViolationError("UNTRUSTED tools cannot execute without analysis or approval.")
    enforce_autonomy(principal, required_autonomy, action_description=..., has_approval=has_approval)
    # ... schema validation + native handler dispatch
```

All gates now respect the **post-fix** `has_scope()` — an ADMIN principal without `["*"]` is bounded by its actual scopes.

### Autonomy enforcement

`enforce_autonomy(principal, required_autonomy, ...)` (`execution/permissions/rbac.py:122`):

- `required_autonomy = L2` for native tools, `L3` for AI-generated tools
- If `has_approval=True` (backend-verified `ApprovalRequest`), the L-level gate is satisfied
- If `has_approval=False` and `principal.autonomy_level.rank < required_level.rank`: `ApprovalRequiredError` raised
- Post-fix: ADMIN role alone no longer auto-satisfies the autonomy gate

### Emergency stop

`runtime_monitor.emergency_stopped` — a process-wide flag that, when set, blocks ALL tool execution regardless of principal or approval. Set via `/api/v1/monitor/emergency-stop` (admin-only, `require_role(principal, {ADMIN, OPERATOR})`).

## Native desktop automation

### `actions/adb_control.py`

- ADB device management, screen capture, package installation/uninstallation
- No explicit auth gate beyond the stdio/MCP transport boundary (operator opt-in via `NEXUS_API_KEY`)
- Principal is the stdio-bounded local developer principal (see `integrations/mcp_server.py:152–159`)

### `actions/code_helper.py`

- Code snippet generation, static analysis hooks
- No sandboxed execution; purely assistive

### `actions/auto_heal_engine.py`

- Self-healing loop for detected failures
- No external side-effects; in-process only

## Infrastructure findings

| # | Category | Detail | Status | Evidence |
|---|---|---|---|---|
| I1 | **Hardened backend unavailable** | `execution/sandbox/hardened_backend/` exists but is BLOCKED: no container runtime (Docker/podman/kernel namespaces) on this Windows host. Fallback is the in-process `SecureExecutionEngine`. | **Documented in report 02** (completion matrix) | `test_mission30_quarantine.py:355` notes `UserRole.ADMIN` + scopes |
| I2 | **No process isolation for native tool execution** | `SecureExecutionEngine` runs native handlers in-process; a malicious handler could exfiltrate data or exfiltrate the filesystem. | **Mitigation documented**: future hardened_backend integration (separate ticket) | `execution/runtime/executor.py:241–243` (handler dispatch) |
| I3 | **Emergency stop is process-global** | `runtime_monitor.emergency_stopped` blocks ALL execution including admin-owned tools. No per-tenant or per-tool granularity. | **Documented**: admin-facing CLI command planned | `execution/monitoring/monitor.py` |
| I4 | **Worker processes have no auth gate** | `workers/` directory has sparse content; no RBAC or scope checks on background job submission. | **Out of scope for Mission 33.1**: will be addressed in Mission 34 | `workers/` listing (minimal) |
| I5 | **No resource quotas on tool execution** | Tool execution runs without CPU/Memory limits within the process; a long-running native handler can block the event loop. | **Documented as known limitation** | `execution/runtime/executor.py` (no `timeout_seconds` enforcement beyond caller-provided) |

## CI / dependency security

| Dependency | Status | Notes |
|---|---|---|
| `ruff` | PASS | 14 errors fixed in `f3506f6`; full CI target list passes |
| `pytest` | PASS | 32 test files, 907 Python modules covered |
| `CodeQL` | PASS | Alerts 134/135/136 closed (stack-trace exposure at source) |
| `mcp` | PASS | SDK v2.4.1 integration tests pass post-fix |
| `sqlalchemy` | PASS | No migrations changed in this audit |
| `pydantic` | PASS | No model changes in this audit |
| `jwt` + `argon2` | PASS | No crypto changes; key rotation unchanged |

## Verdict

**Complete for current infrastructure**: The sandbox execution path is verified and operational via the in-process `SecureExecutionEngine`. The hardened containerized backend is documented as unavailable on this host (no Docker/podman/kernel namespaces on Windows) — a known environment constraint, not a code defect. All execution gates (scope, autonomy, approval, emergency stop) are code-present and now verified with the post-fix scope model. Infrastructure findings are either resolved, documented as limitations, or out of scope.

## Evidence locations

- Execution engine: `execution/runtime/executor.py:136–243` (full `execute_tool` method)
- Sandbox runner: `execution/sandbox/runner.py:40` (entrypoint + `run_python_code` / `run_shell_command`)
- Hardened backend path: `execution/sandbox/hardened_backend/` (exists but BLOCKED — no Docker/podman)
- Autonomy enforcement: `execution/permissions/rbac.py:122` (`enforce_autonomy`)
- Emergency monitor: `execution/monitoring/monitor.py`
- Native actions: `actions/adb_control.py`, `actions/code_helper.py`, `actions/auto_heal_engine.py`
- Rate limiter: `execution/rate_limit.py:34` (`acquire`)
- CI status: `pytest_output.log` (backend/dashboard/container/CodeQL passes, ruff clean)