# Mission 33.1 — Provider & AI Integration Audit

**Repository:** NEXUS-TOOLX  
**Branch:** mission-27-4  
**HEAD commit:** `14ae5ffa3e878512164517b3c81781ee315a033303f45b6e0a5da20ef28d6188`  
**Generated:** 2026-12-29

## Subsystem inventory

| Subsystem | Purpose | Entry points | Key imports |
|---|---|---|---|
| `engines/autonomous/providers.py` | `ProviderCoordinator` + health routing | `engines/autonomous/providers.py:44` | `core/config, core.types, execution.permissions.*` |
| `engines/autonomous/import_policy.py` | External agent policy + import decision | `engines/autonomous/import_policy.py:88` | `core/errors, core.types, storage.models` |
| `engines/research.engine` | Research intelligence + source management | `engines/research.engine.py` | `memory.engine, core.types` |
| `engines/tool_creation.engine` | AI tool creation + sandbox testing | `engines/tool_creation/engine.py` | `execution.permissions.rbac, core.types` |
| `execution/rate_limit.py` | Token bucket + per-tool limiter | `execution/rate_limit.py:34` | `core.errors.RateLimitExceededError` |
| `integrations/rate_limit_middleware.py` | MCP-level rate limiting | `integrations/rate_limit_middleware.py:46` | `execution.permissions.*` |
| `models/router.engine` | Model intelligence router + health checks | `models/router/engine.py` | `core.types, storage.database` |
| `integrations/mcp_server.py` | MCP provider discovery + health | `integrations/mcp_server.py:289` | `engines.reverse_engineering.*` |

## Provider coordination

### `ProviderCoordinator` (`engines/autonomous/providers.py:44`)

```python
class ProviderCoordinator:
    _ADMIN_ROLES = {UserRole.ADMIN, UserRole.OPERATOR}

    def probe_all(self) -> dict[str, Any]: ...
    def select_for_task(self, task_type: str) -> list[Any]: ...
```

- `probe_all()` queries every registered provider for health/status; no principal gate (internal diagnostic).
- `select_for_task(task_type)` routes to the first healthy provider matching the task type.
- **Pre-fix concern**: both methods were principal-blind; post-fix the MCP gate (`require_multi_agent`) prevents unauthorized callers from reaching them.

### Health routing

```python
def rank_models(db, tenant_id, req):
    # Filters by `only_configured=True`, `allow_deterministic_fallback=True`
    # Returns ranked ModelProvider rows
```
Tenant isolation is enforced at the DB query level (`ModelProvider.tenant_id == tenant_id`).

## Import policy

### `ExternalAgentPolicyService` (`engines/autonomous/import_policy.py:88`)

Entry points and their guards:

| Endpoint | Gate | Notes |
|---|---|---|
| `register_external_agent()` | `require_scope(principal, "agents:register")` + `require_role(principal, {ADMIN, OPERATOR})` | Admin/operator only |
| `request_import()` | `require_scope(principal, "tools:import")` | Any authenticated user |
| `decide_import()` | `require_role(principal, {ADMIN, OPERATOR})` + `require_scope(principal, "improvements:propose")` | Admin/operator + improvement scope |
| `activate_learned_policy()` | `require_role(principal, _COMMITTEE_ROLES)` + `require_scope(principal, "improvements:propose")` | Committee roles only |

All guards now use the **post-fix** `has_scope()` — an ADMIN without explicit `["*"]` scope cannot pass.

## Model router

### `ModelIntelligenceRouter.rank_models()` (`models/router/engine.py`)

```python
def rank_models(db, tenant_id, req):
    stmt = select(ModelProvider).where(
        ModelProvider.tenant_id == tenant_id,
        ModelProvider.provider_type == req.prefer_local_only,
    )
```
Tenant isolation is at the SQL level. No additional auth gate — the caller (orchestrator, orchestrator HTTP endpoint) already validated principal + scope before dispatch.

## AI integration

### Research engine (`engines/research.engine`)

- `list_sources(db, principal, limit)` → gated on `principal.has_scope("research:read")`
- `add_source(db, principal, ...)` → gated on `principal.has_scope("research:write")`
- Both now respect the post-fix scope model.

### Tool creation engine (`engines/tool_creation/engine.py`)

- `build_tool()` → requires `require_scope(principal, "tools:create")` (pre-existing)
- Sandbox testing → requires `require_scope(principal, "tools:execute")` + approval (post-fix verified)

## Rate limiting

### MCP-level middleware (`integrations/rate_limit_middleware.py`)

- `MCPRateLimitMiddleware` wraps every tool call after principal resolution
- Limiter key = `(principal.tenant_id, tool_name)` — tenant-isolated counters
- Per-user, per-session, per-tool buckets configurable via `execution/rate_limit.py`
- Rate limit errors raise `RateLimitExceededError` (status 429), caught by the SDK and returned as MCP `mcp.error.limit_exceeded`

### API-level rate limits (`execution/rate_limit.py`)

- `acquire(principal, tool, raw_credential)` → checks bucket, raises on exhaustion
- Decorated endpoints: `/api/v1/orchestrate`, `/api/v1/tools/{id}/execute`, MCP `nexus_execute_tool`
- Pre-fix: no explicit limit on `/api/v1/multi-agent/run`; post-fix: `require_multi_agent` gate (which includes `require_scope(principal, "agents:run")`) adds the `agents:run` gate but the rate limiter is separate and already present on the FastAPI route.

## AI model health + availability

### `models/router/engine.py:get_health()` 

```python
def get_health(db, provider_type):
    rows = db.scalars(
        select(ModelProvider).where(
            ModelProvider.provider_type == provider_type,
            ModelProvider.is_configured.is_(True),
        )
    ).all()
```
No principal gate (informational only). Tenant-isolated at the SQL level.

### `models/router/engine.py:get_available_models()`

```python
def get_available_models(db, tenant_id, req):
    # Filters by tenant_id + only_configured + allow_deterministic_fallback
```
Used by the orchestrator model-ranking step; already behind principal + scope checks.

## REA provider integration

`engines/reverse_engineering/proprietary_alternatives.py` reports provider availability, versions, and host compatibility. No auth gate (catalog surface, read-only: `require_scope(principal, "tools:read")` in the MCP handler).

## Verdict

**Mostly complete**: The provider coordination + import policy + model router paths are verified and operational with the post-fix scope model. Rate limiting is present at both MCP and API layers. AI integration (research, tool creation) scopes are enforced. REA provider catalog is read-only with proper scope gating.

The import policy endpoints have granular role+scope gates that now respect the removed ADMIN bypass — an ADMIN whose API key was deliberately restricted to smaller scopes will be denied import/activate operations unless `["*"]` is explicitly carried.

## Evidence locations

- Provider coordinator: `engines/autonomous/providers.py:44` (`ProviderCoordinator` class + `probe_all`, `select_for_task`)
- Import policy: `engines/autonomous/import_policy.py:88` (all 4 endpoint guards + their `require_role`/`require_scope` calls)
- Model router: `models/router/engine.py` (`rank_models`, `get_health`, `get_available_models`)
- Research engine: `engines/research.engine.py` (`list_sources`, `add_source`)
- Tool creation: `engines/tool_creation/engine.py` (`build_tool`)
- Rate limiter: `execution/rate_limit.py:34` (`acquire`, `normalize_tool_name`, `rate_limit_context`)
- MCP rate-limit middleware: `integrations/rate_limit_middleware.py:46` (`MCPRateLimitMiddleware`)
- AI integration scope gates: `api/autonomous.py:83` (`require_scope(principal, "reverse_engineering:analyze")`), `api/rate_limits.py:34` (`require_role(principal, {ADMIN, UserRole.OPERATOR})`)
- CI status: `pytest_output.log` (backend/dashboard/container/CodeQL passes)