# NEXUS TOOLX — Dependency & Interface Map (Phase 21.1)

## 1. Import graph of the mainline (who depends on whom)

Verified by reading actual imports (no fabricated edges).

```
main.py
 ├── api.app.create_app                      (REST + dashboard static)
 ├── integrations.mcp_server.run_mcp_server  (MCP v2 SDK server)
 ├── workers.worker.run_worker_loop          (background jobs)
 ├── storage.database.init_db/session_scope
 ├── execution.permissions.auth (bootstrap)
 ├── registry.metadata.native_tools (seed)
 └── models.capability_profiles.defaults (seed)

api/app.py  ── imports all engine families ──►  (see architecture_map)
integrations/mcp_server.py
 ├── agents.collaboration.engine (MultiAgentOrchestrator, TaskContract)
 ├── core.orchestrator.engine (CognitiveOrchestrator)
 ├── engines.{research,tool_creation,tool_discovery}.engine
 ├── execution.permissions.{auth,rbac}
 ├── execution.runtime.executor (SecureExecutionEngine)
 ├── memory.engine (PersistentMemoryEngine)
 └── storage.{database,models}

models/router/engine.py
 ├── models.providers.adapters (invoke_provider / is_provider_configured)
 ├── storage.models (ModelProfile, ModelProvider, UsageMetric)
 └── core.errors

core/orchestrator/engine.py (CognitiveOrchestrator)
 ├── agents.collaboration.engine
 ├── core.context.engine, core.planning.engine, core.reasoning.engine
 ├── memory.engine, engines.research.engine, engines.tool_discovery.engine
 └── models.router.engine

agents/collaboration/engine.py
 ├── agents.specialists.roster (SPECIALIST_PROFILES, run_specialist_analysis)
 ├── core.config (get_settings: budgets)
 └── execution.monitoring.monitor (runtime_monitor)

engines/federation/engine.py
 ├── mcp (ClientSession, streamable_http_client)      ← MCP v2 SDK client
 ├── registry.service (ToolRegistryService)
 ├── execution.permissions.{credentials,rbac,audit}
 └── storage.models (McpConnection, ToolRegistryRecord)
```

**Cycle check:** no circular imports detected in the mainline at module level
(the 27 key modules import cleanly in one pass — verified in Phase 21.0).

## 2. Runtime connection points (data flows)

| Flow | From | To | Mechanism | Status |
|---|---|---|---|---|
| User → REST → engines | `api/app.py` | each engine | direct method call + DB session | OPERATIONAL |
| MCP client → MCP server → engines | `mcp_server.py` tools | engines | in-process method call + `session_scope` | OPERATIONAL |
| Mainline → external LLM | `models/providers/adapters.py` | OpenAI/Anthropic/Gemini/Ollama | `httpx.AsyncClient` (async) | BLOCKED (no API keys in env) |
| Mainline → external MCP server | `engines/federation/engine.py` | remote streamable-http MCP | `mcp.ClientSession` (async) | CONNECTED (e2e pending) |
| Engines → persistence | all | `storage/database.py` | SQLAlchemy session scope | OPERATIONAL (SQLite) |
| Workers → jobs | `workers/worker.py` | `storage.models.BackgroundJob` | DB polling | OPERATIONAL |
| Dashboard → API | `dashboard/src` | `/api/v1` | `fetch` + Bearer token | CONNECTED |

## 3. Interface contracts (stable internal APIs)

- **ModelProvider** (adapters): `invoke_provider(provider_type, base_url, api_key_env,
  timeout_seconds, req: CompletionRequest) -> CompletionResponse`;
  `is_provider_configured(provider_type, api_key_env, is_local) -> bool`.
  *Note:* this is an adapter-function contract, NOT the `initialize()/health_check()/
  list_models()/get_capabilities()/stream()/embed()/close()` lifecycle the mission §7
  sketches. **Gap:** no streaming, no embeddings, no capability discovery call, no
  per-provider `close()`. (Mission explicitly allows adapting to the existing interface,
  but the current one is narrower than the target — flagged for Phase 21.3.)
- **Engine** (mission target vs actual): mainline engines are per-domain classes
  (`UniversalToolDiscoveryEngine.search/recommend`, `SecureExecutionEngine.execute_tool`,
  `PersistentMemoryEngine.create_memory/search_memories`, `McpFederationEngine.
  register_connection/discover_remote_tools/revoke_connection`,
  `MultiAgentOrchestrator.execute_contract`). All are **DB-session + principal**
  scoped. No shared `ModelProvider`-style base across engines.
- **Principal / RBAC**: every engine method takes `principal: Principal`;
  `require_scope(principal, "x:y")` / `require_role` / `require_tenant_match` are the
  authorization choke points (consistent across all engines). This is the single
  authorization boundary the mission §16 requires — **verified present and used
  uniformly**.

## 4. Configuration dependencies

| Concern | System | File | Status |
|---|---|---|---|
| Mainline env config | pydantic-settings | `core/config.py` (.env) | OPERATIONAL |
| Legacy B config | JSON | `config/api_keys.json` + `memory/config_manager.py` | ORPHANED |
| MCP legacy config | JSON | user app dir `config/mcp_servers.json` | ORPHANED |
| REA config | Node | `src/config/*`, `.codex-plugin/mcp.json` | ECOSYSTEM C |
| Sandbox limits | env | `core/config.py` `sandbox_*` | OPERATIONAL |
| Agent budgets | env | `core/config.py` `max_agent_*` | OPERATIONAL |

**No conflicting env-var names found** between mainline and legacy (they use
different storage). Documented per mission §14.

## 5. Missing / broken references found

- `.codex-plugin/mcp.json` → `./scripts/plugin-mcp-launcher.mjs` **does not exist** at
  repo root (REA launcher script absent). Classified CONFIGURED_ONLY/BROKEN-REF (ecosystem C).
- No `reports/` dir existed before this audit (created it for deliverables).
- No `integration-audit`/`integration-health`/`integration-test` CLI (mission §19) — to be added.
- No typed event bus (mission §12).

## 6. Provenance of the "13 specialists" claim

`README.md` states "13 Specialists". `agents/specialists/roster.py` defines **13**
`SpecialistRole` profiles (CHIEF_ORCHESTRATOR, RESEARCH, SCIENTIST, ENGINEERING,
CODING, SECURITY, DATA, STRATEGY, CRITIC, VERIFICATION, SIMULATION, MEMORY,
TOOL_ARCHITECT). Verified: 13/13 present. ✓ (The README "30 engines" also verified:
30/30.)
