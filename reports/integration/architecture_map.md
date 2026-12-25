# NEXUS TOOLX — Architecture Map (Phase 21.0/21.1)

## Actual current architecture (verified, not assumed)

```
                        ┌─────────────────────────────────────────────┐
                        │            main.py (single CLI)             │
                        │  api · mcp · worker · init-db · benchmark   │
                        └──────────┬──────────────────────┬───────────┘
                                   │                      │
                    ┌──────────────▼──────────┐   ┌──────▼────────────────────┐
                    │  api/app.py (FastAPI)   │   │ integrations/mcp_server.py │
                    │  67 /api/v1 routes +    │   │ official MCP v2 SDK        │
                    │  JWT auth + RBAC deps   │   │ (stdio / streamable-http)  │
                    └──────────────┬──────────┘   │ 9 tools, 2 resources     │
                                   │               └──────┬────────────────────┘
                                   │  dashboard/ (React+TS, 35 api paths)     │
                                   └───────────────────────┬──────────────────┘
                                                          ▼
              ┌───────────────────────────────────────────────────────────────┐
              │            UNIFIED INTELLIGENCE LAYER (mainline A)            │
              │  core/orchestrator/engine.py — CognitiveOrchestrator          │
              │    = intent → memory → tools → reasoning → planning →        │
              │      context → model-router ranking → multi-agent → critic   │
              └───┬──────────┬──────────┬──────────┬──────────┬──────────────┘
                  ▼          ▼          ▼          ▼          ▼
          models/router   memory/     engines/    agents/    execution/
          (Engine #16)    (7,8)       (9-23,25-30) (13-15,18) (19-24)
              │          │            │            │          │
              ▼          ▼            ▼            ▼          ▼
   adapters.py→httpx  storage/    registry/    registry/   permissions/
   (OpenAI/Anthropic/ (models:    service.py   service.py  rbac·audit·
   Gemini/Ollama/     tenants,    3-level      imports     credentials
   Ollama/determin-   tools,      tool         (quaranti- (Fernet)
   istic)             mcp_conn,   dedup,       ned)        + sandbox
                      providers,  versions,
                      agents,     promotion
                      memory, KG)
```

### What is ACTUALLY connected (evidence-verified)
- **MCP server → all major engines:** `integrations/mcp_server.py` imports
  `UniversalToolDiscoveryEngine`, `SecureExecutionEngine`, `PersistentMemoryEngine`,
  `ResearchIntelligenceEngine`, `CognitiveOrchestrator`, `MultiAgentOrchestrator`,
  `AIToolCreationEngine` and exposes 9 tools. Verified: server builds; tools registered.
- **API → all major engines:** `api/app.py` wires every engine group into routes
  (federation discover, model route, multi-agent run, memory, KG, workflows, security).
- **Dashboard → API:** every one of 35 dashboard paths matches a live route
  (checked by listing both sides).

### What is NOT connected (gaps vs mission target architecture)
1. **No unified MCP *client* hub with lifecycle.** `McpFederationEngine` is the only
   mainline MCP client. It is on-demand streamable-http only: no stdio client support,
   no connection pool, no health polling loop, no reconnect/backoff, no capability-change
   (list_changed) handling. Mission §5/§6 require these.
2. **Agents never touch MCP tools end-to-end (Test D gap).** `MultiAgentOrchestrator`
   runs deterministic specialist heuristics; nothing in the agent path selects a
   registry capability and executes it through `SecureExecutionEngine` + federation
   under principal scopes. `CognitiveOrchestrator` recommends tools but never executes.
3. **Model router ranks but only the API route executes.** `route_and_invoke` is wired
   to `/api/v1/models/route` only; the agent path (gap 2) and orchestrator use
   *ranking* for context packets but do not *invoke* the LLM.
4. **Two config systems:** mainline `.env`/pydantic (`core/config.py`) vs legacy B
   `config/api_keys.json` (`memory/config_manager.py`). No migration path between them.
5. **Duplicate provider layers:** mainline `models/providers/adapters.py` vs legacy
   `models/providers/{base,registry,…}.py` + `core/intelligence/router.py`. Only the
   mainline one is exercised.
6. **Events:** no typed internal event bus (mission §12). Audit rows exist
   (`record_audit`) but no `MCP_SERVER_CONNECTED`-style lifecycle events.

### Ecosystem B (OMEGA NEXUS PRIME legacy) — left untouched
- ~150 standalone modules under `core/` + `actions/` (Gemini Live dialect provider
  stack, 100+ desktop tool actions, hand-rolled JSON-RPC MCP manager, cloud, voice,
  HUD). Importable, but **nothing in `main.py`/`api/app.py`/`integrations/` imports
  them**. They are a second, earlier product embedded in this repo. Mission rule:
  preserve; do not merge B into A without explicit user direction (it would mix two
  incompatible config/auth models and duplicate subsystems).

### Ecosystem C (REA vendored) — left untouched
- `src/` (TypeScript REA monorepo with its own MCP server, ~10k lines), `bridge/`
  (GHIDRA/IDA/Cutter/Hopper protocol bridges), `third_party/`, plugin manifests
  (`.claude-plugin/`, `.codex-plugin/`, `.cursor-plugin/`, `.agents/`), and REA test
  suites. Independent Node product; its Python tests fail here for lack of REA
  runtime deps → classified BLOCKED, out of scope for mainline integration.

## Target vs current status (mission §4)
| Mission layer | Current home | Gap |
|---|---|---|
| API Gateway | `api/app.py` ✓ | none |
| Identity/AuthZ | `execution/permissions/` ✓ | none |
| Orchestrator | `core/orchestrator` ✓ | agents don't execute tools |
| Model Router | `models/router` ✓ | not used by agent path |
| MCP Hub | federation engine (partial) | no stdio client, no lifecycle/pooling/health loop |
| Tool Hub | `registry/` + `engines/tool_discovery` ✓ | dedup + promotion exist |
| Plugin Hub | ecosystem B `core/plugin_loader.py` (orphaned) | out of scope unless user directs |
| Secure Execution | `execution/` ✓ | subprocess boundary (documented) |
| Verification | `engines/verification` ✓ | wired to API |
| Event bus | ✗ | none (audit rows only) |
