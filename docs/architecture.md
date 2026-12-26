# NEXUS TOOLX Architecture

## 9 Architectural Layers & 30 Intelligence Engines

```mermaid
flowchart LR
    subgraph L1["Layer 1: Connectivity"]
        MCP["MCP v2 Server (stdio / streamable-http)"]
        API["FastAPI REST Gateway"]
        GW["#13 Universal Agent Gateway"]
    end
    subgraph L2["Layer 2: Orchestration"]
        CO["#1 Cognitive Orchestrator"]
        CTX["#6 Context Intelligence"]
        MR["#16 Model Intelligence Router"]
    end
    subgraph L3["Layer 3: Cognition"]
        RS["#2 Reasoning Support"]
        MRS["#3 Meta-Reasoning"]
        SP["#4 Strategic Planning"]
        DI["#5 Decision Intelligence"]
        RI["#9 Research Intelligence"]
        KS["#10 Knowledge Synthesis"]
        SIM["#12 Prediction & Simulation"]
    end
    subgraph L4["Layer 4: Memory & KG"]
        MEM["#7 Persistent Memory (8 categories)"]
        KG["#8 Knowledge Graph"]
    end
    subgraph L5["Layer 5: Multi-Agent"]
        MAO["#14 Multi-Agent Orchestrator"]
        COL["#15 Agent Collaboration"]
        CON["#18 Consensus & Critic"]
    end
    subgraph L6["Layer 6: Tool Intelligence"]
        TD["#19 Tool Discovery"]
        TC["#20 AI Tool Creation"]
        TI["#21 Agent Tool Import"]
        FED["#22 MCP Federation"]
        CMP["#23 Tool Composition"]
        LC["#28 Tool Lifecycle"]
    end
    subgraph L7L8L9["Layers 7-9: Engineering, Security, Eval"]
        RE["#24 Authorized Reverse Eng."]
        EX["#25 Secure Execution Sandbox"]
        VER["#26 Verification"]
        SEC["#27 Security Intelligence"]
        CAP["#17 Capability Assessment"]
        LRN["#11 Learning Intelligence"]
        PRF["#29 Performance Intelligence"]
        REC["#30 Recovery Intelligence"]
    end

    L1 --> L2
    L2 --> L3
    L2 --> L4
    L2 --> L5
    L2 --> L6
    L6 --> L7L8L9
```

## Runtime Integration (Mission 23)

```mermaid
flowchart TD
    Client["MCP Clients / REST Clients"] --> MCP["MCP v2 Server: stdio | streamable-http"]
    Client --> API["FastAPI Gateway + Dashboard"]
    MCP --> EXEC["SecureExecutionEngine (RBAC, trust, schema, sandbox, audit)"]
    API --> EXEC
    API --> PIPE["AgentExecutionPipeline: intent -> plan -> agents -> discovery -> permission -> execute -> validate -> memory"]
    PIPE --> EXEC
    PIPE --> MEM["PersistentMemoryEngine (tenant isolated, lexical hash fallback)"]
    PIPE --> MA["MultiAgentOrchestrator (bounded, critic, loop detection)"]
    API --> WF["ToolCompositionEngine: DAG branching, parallel, retries, approval, cancellation"]
    WF --> EXEC
    API --> PROV["Provider Runtime: health, discovery, retry, streaming, classification"]
    PROV --> ROUTER["ModelIntelligenceRouter (failover, rate limit, usage metrics)"]
    FED["McpFederationEngine + McpSessionPool"] --> MCPREMOTE["External MCP servers (stdio / streamable-http)"]
    FED --> EXEC
    EXEC --> FED
    API --> DIAG["Diagnostics: database, cache, MCP, providers, tools, agents, workflows, security"]
    DIAG --> DASH["Dashboard real status (no hard-coded active badges)"]
```

## Database Migrations
- PostgreSQL SQL migrations: `storage/migrations/sql/001_initial_schema.{up,down}.sql` and `002_pgvector_extension.{up,down}.sql`.
- Alembic migrations: `alembic.ini` and `storage/migrations/alembic/versions/0001_initial_schema.py`.
- All 27 required core tables plus `api_keys`, `sessions`, `memory_versions`, `improvement_proposals`, and `evaluation_runs` are normalized with tenant scoping, foreign keys, unique constraints, and indexes.
