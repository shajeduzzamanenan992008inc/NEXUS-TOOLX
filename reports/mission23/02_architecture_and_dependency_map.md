# Mission 23 — Updated Architecture & Module Dependency Map

## System architecture

```mermaid
flowchart TD
    C1["MCP Clients (official SDK stdio verified; desktop/editor config-only)"] --> MCP["MCP v2 Server — stdio / streamable-http<br/>integrations/mcp_server.py"]
    C2["REST / Dashboard Clients"] --> API["FastAPI Gateway — api/app.py"]
    MCP --> EXEC["SecureExecutionEngine<br/>execution/runtime/executor.py<br/>RBAC · trust · schema · sandbox · audit"]
    API --> EXEC
    API --> PIPE["AgentExecutionPipeline<br/>agents/pipeline.py<br/>intent → plan → agents → discovery → permission → execute → validate → memory"]
    PIPE --> EXEC
    PIPE --> MA["MultiAgentOrchestrator<br/>agents/collaboration/engine.py"]
    PIPE --> MEM["PersistentMemoryEngine<br/>memory/engine.py"]
    API --> COMP["ToolCompositionEngine<br/>engines/composition/engine.py<br/>DAG · when · parallel · retries · approval · cancellation"]
    COMP --> EXEC
    API --> PROV["Provider Runtime<br/>models/providers/adapters.py<br/>health · models · retry · classify · stream"]
    PROV --> ROUTER["ModelIntelligenceRouter<br/>models/router/engine.py<br/>rank · rate-limit · failover · usage"]
    FED["McpFederationEngine + McpSessionPool<br/>engines/federation/*"] --> EXT["External MCP servers<br/>stdio verified / streamable-http not live-tested"]
    EXEC --> BRIDGE["external MCP bridge<br/>engines/federation/bridge.py"]
    BRIDGE --> FED
    API --> DIAG["Diagnostics<br/>integrations/diagnostics.py"]
    DIAG --> DASH["Dashboard — real status from /diagnostics and /engines runtime_status"]
    API --> STORE["SQLAlchemy / SQLite (WAL, busy_timeout) / PostgreSQL-ready"]
    API --> CACHE["Cache — Redis optional, explicit memory fallback"]
    API --> AUDIT["AuditEvent / SecurityEvent / UsageMetric / ToolExecution / WorkflowExecution"]
```

## Runtime dependency edges (verified by imports)

| Module | Depends on | Verified behaviour |
|---|---|---|
| `main.py` | `api.app`, `integrations.mcp_server`, `workers.worker`, `storage.database`, seeds | CLI: `api`, `mcp`, `worker`, `init-db`, `integration-audit/health/test`, `benchmark` |
| `api/app.py` | all engines, `agents.pipeline`, `integrations.diagnostics`, provider adapters, router, composition, federation | 70+ `/api/v1` routes; diagnostics, provider health/models, agents pipeline, federation health, workflow approval |
| `integrations/mcp_server.py` | orchestrator, discovery, executor, memory, research, tool factory, collaboration | 9 tools, 2 resources; verified through real stdio client |
| `agents/pipeline.py` | orchestrator intent, planning, collaboration, discovery, executor, memory, audit | Full pipeline with tool permission enforcement |
| `engines/composition/engine.py` | executor, runtime_monitor, ApprovalRequest, session_scope | Branching, parallel levels, retries, approval, cancellation |
| `engines/federation/engine.py` | `McpSessionPool`, registry, credentials, rbac, audit, `McpConnection` | Register/discover/health/revoke; imports tools UNTRUSTED |
| `engines/federation/session_pool.py` | official `mcp` SDK client transports | Real stdio session open/ping/execute/close |
| `engines/federation/bridge.py` | session pool, `McpConnection`, errors | Sync execution bridge used by `SecureExecutionEngine` |
| `execution/runtime/executor.py` | rbac, monitor, audit, sandbox, native handlers, external MCP bridge | Native / sandbox / external MCP execution paths |
| `models/providers/adapters.py` | httpx, config, errors | Health, model discovery, invoke, retry, stream, classify |
| `models/router/engine.py` | adapters, `ModelProvider/Profile/UsageMetric` | Failover with classified status updates, deterministic label |
| `integrations/diagnostics.py` | database/cache health, engines catalog, executor handlers, models, monitor | Verifiable per-component states |
| `memory/engine.py` | rbac, audit/security events, `MemoryRecord/Version` | Tenant isolation, secret block, relevance-filtered search |
| `dashboard/src` | `/api/v1/*` | Overview uses `/diagnostics` + engine `runtime_status`; Model Center health/models; Federation health |

**Cycle check:** no new module-level import cycles introduced. All mainline modules
import cleanly (`main.py integration-audit` → modules check PASS).

## Dependency map of external services
- Provider adapters → OpenAI/Anthropic/Gemini/Ollama HTTP endpoints (real credentials absent → BLOCKED; mock endpoint tests only).
- Federation client → external MCP servers (NEXUS server subprocess verified; other servers unavailable).
- Storage → SQLite verified; PostgreSQL/pgvector not available.
- Cache → in-memory fallback; Redis not available.
