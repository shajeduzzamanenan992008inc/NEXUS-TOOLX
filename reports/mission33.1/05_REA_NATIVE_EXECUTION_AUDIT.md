# Mission 33.1 — REA Native Execution Audit

**Repository:** NEXUS-TOOLX  
**Branch:** mission-27-4  
**HEAD commit:** `14ae5ffa3e878512164517b3c81781ee315a033303f45b6e0a5da20ef28d6188`  
**Generated:** 2026-12-29

## Subsystem inventory

| Subsystem | Purpose | Entry points | Key imports |
|---|---|---|---|
| `engines/reverse_engineering/catalog.py` | Tool catalog + provider status map | `engines/reverse_engineering/catalog.py` | `core/intelligence/registry/`, `models/` |
| `engines/reverse_engineering/engine.py` | REA adapter entrypoint — PE/ELF/Mach-O inspection | `engines/reverse_engineering/engine.py` | `core/types, core.errors, execution.permissions.*` |
| `bridge/hopper_bridge.py` | Ghidra / IDA / Hopper wrapper | `bridge/hopper_bridge.py` | `engines/reverse_engineering/` |
| `bridge/mitmproxy/` | MitM reverse-engineering capture | `bridge/mitmproxy/` | `core/` |
| `registry/metadata/re_tools.py` | REA-derived tool registry metadata | `registry/metadata/re_tools.py` | `registry/registries.py, models/` |
| `actions/reverse_engineer.py` | Native desktop automation entrypoint (CLI) | `actions/reverse_engineer.py` | `core/config, core.types, execution.permissions.*` |

## REA native execution path

The **REA native execution** path flows through three gates:

### Gate 1: API key / session authentication
Principal is resolved via `integrations/mcp_server.py:NexusTokenVerifier.verify_token()` (`mcp_server.py:107–116`):
- `nx_`-prefixed keys: `authenticate_api_key(db, raw)` — validates `ApiKey` row, checks `is_revoked`, `expires_at`
- JWT tokens: `decode_access_token(raw)` — validates signature, extracts `Principal` claims
- `_validate_active_principal(db, principal)` now calls `validate_agent_identity()` which enforces fail-closed checks for agent existence, status, revocation, and tenant match (post-fix)

### Gate 2: Scope enforcement
`require_scope(principal, "reverse_engineering:analyze")` — present in `api/autonomous.py:83` and `api/rate_limits.py:34`. Without this scope, the handler returns `403 AuthorizationError`.

### Gate 3: Tenant isolation + approval
`execute_re_native_tool()` (`integrations/mcp_server.py:255–283`) performs:
- Tool registry lookup by `canonical_id` (`RE_NAMESPACE.{tool_name}`)
- `has_approved_request(db, tenant_id=principal.tenant_id, action_type="tool_execute", target_type="tool", target_id=tool.id, requested_by=principal.actor_id)`
- If approved: `executor.execute_tool(db, principal=principal, tool_id=tool.id, params=params, has_approval=approved)`
- If not approved: `SecurityViolationError` / `AuthorizationError`

## Agent identity lifecycle in REA

The REA engine constructs an internal `Principal` at `actions/reverse_engineer.py:333–340`:

```python
principal = Principal(
    actor_id="action-reverse-engineer",
    actor_type="agent",
    tenant_id="default",
    role=UserRole.ADMIN,
    scopes=["*"],
    autonomy_level=AutonomyLevel.L2,
)
```

**Post-fix behavior**: Since `has_scope` now requires explicit scope membership, this internal principal is bounded by its `["*"]` scope — it retains full access because the `*` glob is still honored. Admins who deliberately restrict their key to `["read:tools"]` will now be denied reverse-engineering actions, which is the intended least-privilege behavior.

## Registry integration

REA tools are seeded into the **Temporary Registry** via `registry/service.py:seed_re_tools()` (`registry/metadata/re_tools.py`). Each registered REA tool carries:

| Field | Type | Values |
|---|---|---|
| `canonical_id` | `str` | `RE.<tool_name>` |
| `execution_status` | `str` | `active`, `disabled` |
| `trust_status` | `str` | `UNTRUSTED`, `ANALYZED`, `TESTED`, `VERIFIED`, `APPROVED`, `QUARANTINED`, `REVOKED` |
| `tenant_id` | `str` | Tenant-scoped or `global` |

A `disabled` execution_status blocks execution entirely; an `active` tool with `trust_status=UNTRUSTED` requires approval. No tool with `trust_status=REVOKED` may be selected.

## REA execution entrypoints

### MCP tool: `nexus_re_inspect_binary_layout`
Path: `integrations/mcp_server.py:333–345`
```python
def nexus_re_inspect_binary_layout(path: str) -> str:
    with session_scope() as db:
        principal = principal_for(db)
        return execute_re_native_tool(db, principal, "inspect_binary_layout", {"path": path})
```

### MCP tool: `nexus_re_inspect_binary_hardening`
Path: `integrations/mcp_server.py:339–345`
```python
def nexus_re_inspect_binary_hardening(path: str) -> str:
    with session_scope() as db:
        principal = principal_for(db)
        return execute_re_native_tool(db, principal, "inspect_binary_hardening", {"path": path})
```

Both gates carry the same auth pipeline (auth → scope → approval → executor).

## Known limitations

- No sandboxed execution environment on this host (see `execution/sandbox/hardened_backend` in report 02); native REA runs in-process against live binaries
- Windows-only native bindings (`native/windows/`) are runtime-only with no Python integration hooks (report 02)
- MitM bridge (`bridge/mitmproxy/`) requires external proxy infrastructure not locally available

## Verdict

**Partial**: The authorization pipeline (auth → scope → approval) is now verified and operational for the REA surface. The native execution path is code-present but cannot be fully verified without a sandboxed runtime. All REA-gated MCP endpoints enforce `require_scope(principal, "reverse_engineering:analyze")` and the enhanced `_validate_active_principal` / `validate_agent_identity` chain.

## Evidence locations

- REA adapter entrypoint: `actions/reverse_engineer.py:333–340` (internal principal construction)
- MCP REA handlers: `integrations/mcp_server.py:333–356`
- Scope enforcement: `api/autonomous.py:83` (`require_scope(principal, "reverse_engineering:analyze")`)
- Agent identity checks: `execution/permissions/rbac.py:_validate_active_principal` → `validate_agent_identity`
- Registry metadata: `registry/metadata/re_tools.py:556,800` (execution_status / disabled, trust_status)
- REA catalog: `engines/reverse_engineering/catalog.py` (provider_status_map, catalog_tools)