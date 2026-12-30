<p align="center">
  <img src="assets/banners/readme-hero.svg" alt="NEXUS TOOLX — Universal AI Intelligence and Capability Infrastructure" width="100%">
</p>

<p align="center">
  <a href="https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX"><img src="https://img.shields.io/badge/PROJECT-NEXUS%20TOOLX-27D9FF?style=for-the-badge&labelColor=080D1B" alt="NEXUS TOOLX"></a>
  <img src="https://img.shields.io/badge/version-1.0.0--rc.1-8B6CFF?style=for-the-badge" alt="Version 1.0.0-rc.1">
  <img src="https://img.shields.io/badge/Python-%3E%3D3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/MCP-SDK%202.4.1-27D9FF?style=for-the-badge" alt="MCP SDK 2.4.1">
  <img src="https://img.shields.io/badge/FastAPI-0.168.5-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-18.3.1-61DAFB?style=for-the-badge&logo=react&logoColor=black" alt="React">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Attribution%20%2B%20Non--Commercial-FFBE55?style=for-the-badge" alt="Non-commercial license"></a>
</p>

<p align="center">
  <strong>ONE CONTROL PLANE. MANY INTELLIGENCE SYSTEMS. GOVERNED CAPABILITY EXECUTION.</strong><br>
  <sub>Connect AI clients, coordinate specialist workflows, discover tools, federate MCP servers and enforce trust before execution.</sub>
</p>

<p align="center">
  <a href="#what-is-nexus-toolx">Overview</a> ·
  <a href="#platform-capabilities">Capabilities</a> ·
  <a href="#system-architecture">Architecture</a> ·
  <a href="#specialist-network">Agents</a> ·
  <a href="#security-model">Security</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#complete-visual-asset-library">Asset library</a>
</p>

<p align="center">
  <img src="assets/previews/social-preview.svg" alt="NEXUS TOOLX product preview" width="88%">
</p>

---

## What is NEXUS TOOLX?

**NEXUS TOOLX** is a modular AI intelligence and capability infrastructure platform. It provides a central control plane for connecting compatible AI clients, coordinating specialist analysis, routing configured model providers, managing tools, federating external MCP servers, composing workflows, maintaining tenant-scoped memory and enforcing security controls around execution.

It is built around a simple engineering principle:

> **A tool should be discoverable before use, authorized before execution, verified before promotion, and observable after every operation.**

NEXUS TOOLX is not a single chatbot or a standalone language model. It is the infrastructure layer that connects clients, providers, agents, tools, data and execution policies.

### The platform lifecycle

```mermaid
flowchart LR
    A["CONNECT<br/>Clients · Providers · MCP"] --> B["UNDERSTAND<br/>Intent · Context · Memory"]
    B --> C["PLAN<br/>Orchestrator · Specialists"]
    C --> D["DISCOVER<br/>Registry · Federation"]
    D --> E{"POLICY GATE"}
    E -->|Allowed| F["EXECUTE<br/>Secure Runtime"]
    E -.->|Denied| X["BLOCK · AUDIT"]
    F --> G["VERIFY<br/>Evidence · Tests · Results"]
    G --> H["OBSERVE<br/>Metrics · History · Memory"]
    classDef c fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef i fill:#211B4B,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef t fill:#3A2C18,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef s fill:#103B35,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    classDef d fill:#401A2A,stroke:#FF5C75,color:#F4F7FC,stroke-width:2px
    class A,B c
    class C,D i
    class E t
    class F,G,H s
    class X d
    linkStyle 5 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
```

## Platform capabilities

<p align="center">
  <img src="assets/banners/banner-intelligence.svg" alt="Intelligence orchestration banner" width="100%">
</p>

| Domain | What it provides |
|---|---|
| **Universal connectivity** | Official MCP Python SDK v2 server, stdio and Streamable HTTP transport paths, FastAPI REST API and local client installer |
| **Cognitive orchestration** | Intent analysis, context assembly, phased planning, decision support, provider routing and execution coordination |
| **Specialist collaboration** | 13 deterministic specialist profiles, bounded delegation, typed collaboration messages, critic and consensus evaluation |
| **Tool intelligence** | Native tool registry, discovery, tool factory, agent tool import, lifecycle management and capability assessment |
| **MCP federation** | External MCP connection registration, capability discovery, health checks, pooled sessions, credential encryption and revocation |
| **Workflow composition** | DAG-based steps, dependency ordering, conditional branches, bounded parallelism, retries, approval gates and cancellation |
| **Memory & knowledge** | Eight memory categories, tenant isolation, version history, TTL, secret filtering and knowledge-graph operations |
| **Secure execution** | RBAC, trust-state checks, schema validation, AST static checks, subprocess sandbox limits and audit events |
| **Engineering intelligence** | Authorized reverse-engineering adapters, source analysis, verification, performance and recovery intelligence |
| **Operations & dashboard** | React/TypeScript dashboard, diagnostics, health/readiness endpoints, installer CLI and operational APIs |

<p align="center">
  <img src="assets/banners/banner-architecture.svg" alt="NEXUS TOOLX architecture section" width="100%">
</p>

## System architecture

NEXUS TOOLX organizes its engine catalogue into **nine logical layers** and **30 documented intelligence engines**. The engine catalogue is defined in `core/intelligence/catalog.py`; runtime availability is exposed separately by the API.

### Nine-layer architecture

<p align="center">
  <img src="assets/flowcharts/animated/nine-layer-architecture.svg" alt="Animated nine-layer NEXUS TOOLX architecture" width="100%">
</p>

<details>
<summary>Static architecture image (for reduced-motion or image clients)</summary>
<p align="center"><img src="assets/flowcharts/architecture/nine-layer-architecture-static.png" alt="Static nine-layer architecture" width="100%"></p>
</details>

| Layer | System domain | Engine entries |
|---|---|---:|
| **L1** | Connectivity & Universal Agent Gateway | 1 |
| **L2** | Orchestration, Context & Model Routing | 3 |
| **L3** | Reasoning, Planning, Research, Synthesis & Simulation | 7 |
| **L4** | Persistent Memory & Knowledge Graph | 2 |
| **L5** | Multi-Agent Orchestration, Collaboration & Critic | 3 |
| **L6** | Tool Discovery, Creation, Import, Federation, Composition & Lifecycle | 6 |
| **L7** | Authorized Reverse Engineering | 1 |
| **L8** | Secure Execution, Security & Recovery | 3 |
| **L9** | Learning, Capability Assessment, Verification & Performance | 4 |
| | **Total catalogue entries** | **30** |

```mermaid
xychart-beta
    title "NEXUS TOOLX engine catalogue by layer"
    x-axis ["L1","L2","L3","L4","L5","L6","L7","L8","L9"]
    y-axis "Documented engine entries" 0 --> 8
    bar [1,3,7,2,3,6,1,3,4]
```

```mermaid
pie showData
    title "30 engine entries · grouped by system domain"
    "Connectivity" : 1
    "Orchestration" : 3
    "Cognition" : 7
    "Memory & Knowledge" : 2
    "Multi-Agent" : 3
    "Tool Intelligence" : 6
    "Engineering" : 1
    "Secure Execution" : 3
    "Evaluation" : 4
```

### Engine catalogue

The 30 entries below are the documented engine descriptors. A catalogue status is not a substitute for a live runtime health check.

<details>
<summary><strong>View all 30 intelligence engines</strong></summary>

| # | Engine | Layer |
|---:|---|---|
| 01 | Cognitive Orchestrator | L2 · Orchestration |
| 02 | Reasoning Support Engine | L3 · Cognition |
| 03 | Meta-Reasoning Evaluation Engine | L3 · Cognition |
| 04 | Strategic Planning Engine | L3 · Cognition |
| 05 | Decision Intelligence Engine | L3 · Cognition |
| 06 | Context Intelligence Engine | L2 · Orchestration |
| 07 | Persistent Memory Engine | L4 · Memory |
| 08 | Knowledge Graph Engine | L4 · Memory |
| 09 | Research Intelligence Engine | L3 · Cognition |
| 10 | Knowledge Synthesis Engine | L3 · Cognition |
| 11 | Learning Intelligence Engine | L9 · Evaluation |
| 12 | Prediction & Simulation Engine | L3 · Cognition |
| 13 | Universal Agent Gateway | L1 · Connectivity |
| 14 | Multi-Agent Orchestrator | L5 · Multi-Agent |
| 15 | Agent Collaboration Engine | L5 · Multi-Agent |
| 16 | Model Intelligence Router | L2 · Orchestration |
| 17 | Capability Assessment Engine | L9 · Evaluation |
| 18 | Consensus & Critic Engine | L5 · Multi-Agent |
| 19 | Universal Tool Discovery Engine | L6 · Tool Intelligence |
| 20 | AI Tool Creation Engine | L6 · Tool Intelligence |
| 21 | Agent Tool Import Engine | L6 · Tool Intelligence |
| 22 | MCP Federation Engine | L6 · Tool Intelligence |
| 23 | Tool Composition Engine | L6 · Tool Intelligence |
| 24 | Authorized Reverse Engineering Engine | L7 · Engineering |
| 25 | Secure Execution Engine | L8 · Security |
| 26 | Verification Intelligence Engine | L9 · Evaluation |
| 27 | Security Intelligence Engine | L8 · Security |
| 28 | Tool Lifecycle Engine | L6 · Tool Intelligence |
| 29 | Performance Intelligence Engine | L9 · Evaluation |
| 30 | Recovery Intelligence Engine | L8 · Security |

</details>

### Runtime request pipeline

```mermaid
flowchart TD
    A["Client request"] --> B["Intent & context analysis"]
    B --> C["Plan + bounded task contract"]
    C --> D["Select specialist profile"]
    D --> E["Discover candidate capabilities"]
    E --> F["Select registered tool"]
    F --> G{"RBAC + trust + approval"}
    G -->|Allowed| H["SecureExecutionEngine"]
    G -.->|Denied| X["Reject + security audit"]
    H --> I["Schema / result validation"]
    I --> J["Execution history + eligible memory update"]
    J --> K["Response"]
    classDef a fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef b fill:#211B4B,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef c fill:#3A2C18,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef d fill:#103B35,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    classDef x fill:#401A2A,stroke:#FF5C75,color:#F4F7FC,stroke-width:2px
    class A a
    class B,C,D,E b
    class F,G c
    class H,I,J,K d
    class X x
    linkStyle 7 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
```

## Specialist network

<p align="center">
  <img src="assets/agents/agent-roster.svg" alt="NEXUS TOOLX specialist agent roster" width="100%">
</p>

NEXUS TOOLX defines **13 deterministic specialist profiles** in `agents/specialists/roster.py`. The profiles provide focused task analysis and structured outputs. They are not 13 separately hosted foundation models; configured model providers are a separate subsystem.

| Specialist profile | Primary focus |
|---|---|
| Chief Orchestrator | Decomposition, delegation, budget control and synthesis |
| Research Agent | Multi-source evidence, citations and credibility |
| Scientist Agent | Hypotheses, experiments and statistical rigor |
| Engineering Agent | Architecture, reliability and systems design |
| Coding Agent | Code generation, debugging and refactoring |
| Security Agent | Threat modeling, permissions and defensive controls |
| Data Agent | Schemas, pipelines, SQL and data quality |
| Strategy Agent | Trade-offs, prioritization and roadmaps |
| Critic Agent | Assumptions, gaps, contradictions and overclaims |
| Verification Agent | Evidence, schemas, tests and assertions |
| Simulation Agent | Scenarios, sensitivity and failure forecasting |
| Memory Agent | Consolidation, deduplication and provenance |
| Tool Architect Agent | Tool contracts, composition and MCP interoperability |

<p align="center">
  <img src="assets/banners/banner-multi-agent.svg" alt="Multi-agent collaboration banner" width="100%">
</p>

## Tool intelligence & registry lifecycle

<p align="center">
  <img src="assets/banners/banner-tool-registry.svg" alt="Tool registry banner" width="100%">
</p>

The registry separates tool discovery from permission to execute. Native, imported, generated and federated tools are subject to trust and lifecycle policy.

### Trust lifecycle

<p align="center">
  <img src="assets/flowcharts/animated/tool-trust-lifecycle.svg" alt="Animated tool trust lifecycle" width="100%">
</p>

<details>
<summary>Static trust lifecycle image</summary>
<p align="center"><img src="assets/flowcharts/workflows/tool-trust-lifecycle-static.png" alt="Static tool trust lifecycle" width="100%"></p>
</details>

### Registry destinations

| Destination | Meaning |
|---|---|
| **Global Registry** | Canonical approved tools available within the applicable registry/tenant policy |
| **Temporary Registry** | Pending, paused or incomplete candidates retained for further review |
| **Quarantine** | Failed, suspicious or explicitly isolated candidates; not executable |

```mermaid
flowchart TD
    A["Tool submitted"] --> B["Analyze source + schema"]
    B --> C["AST / policy audit"]
    C --> D["Sandbox smoke test"]
    D --> E["Independent verification"]
    E --> F{"Required checks pass?"}
    F -->|Yes + authorized approval| G["Global Registry"]
    F -.->|Pending / capacity unavailable| H["Temporary Registry"]
    F -.->|Failed / suspicious| I["Quarantine"]
    H --> J["Review / resume"]
    J --> C
    I -.-> J
    classDef source fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef verify fill:#211B4B,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef global fill:#103B35,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    classDef pending fill:#3A2C18,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef blocked fill:#401A2A,stroke:#FF5C75,color:#F4F7FC,stroke-width:2px
    class A source
    class B,C,D,E,F,J verify
    class G global
    class H pending
    class I blocked
    linkStyle 7,9 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
```

## MCP connectivity & federation

<p align="center">
  <img src="assets/banners/banner-intelligence.svg" alt="MCP and intelligence connectivity" width="100%">
</p>

NEXUS TOOLX exposes an MCP server using the official Python SDK v2 (`mcp==2.4.1`) and includes an MCP federation client.

| Connection path | Current documented status |
|---|---|
| NEXUS MCP server · stdio | **Verified** with official SDK client lifecycle tests |
| NEXUS federation client · stdio | **Verified** in repository SDK lifecycle tests |
| NEXUS MCP server · Streamable HTTP | Implemented; compatibility guide currently labels live round-trip as not verified |
| Federation · Streamable HTTP | Implemented; consult the compatibility guide and test evidence |
| Claude Desktop / Cursor / VS Code | Client configuration examples; actual desktop/editor app is not claimed as tested |
| Hosted public cloud gateway | Not deployed in the documented environment |

### MCP request path

```mermaid
flowchart LR
    C["AI client / agent"] --> M["NEXUS MCP v2"]
    R["REST integration"] --> A["FastAPI Gateway"]
    M --> P["Authentication + tenant context"]
    A --> P
    P --> S["Registry + policy checks"]
    S --> X["Secure execution"]
    F["Federation manager"] <--> E["External MCP server"]
    E --> S
    X --> O["Result + audit event"]
    classDef client fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef gateway fill:#211B4B,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef policy fill:#3A2C18,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef safe fill:#103B35,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    class C,R client
    class M,A gateway
    class P,S,F,E policy
    class X,O safe
```

### Exposed MCP capabilities

**Tools**
- `nexus_discover_tools` — search the tenant-isolated tool registry.
- `nexus_recommend_tools` — recommend approved tools for an intent.
- `nexus_execute_tool` — execute a registered tool through the secure executor.
- `nexus_create_tool` — create, audit, sandbox-test and register a tool.
- `nexus_memory_store` / `nexus_memory_search` — tenant-scoped memory operations.
- `nexus_orchestrate` — invoke the central orchestrator.
- `nexus_multi_agent_run` — run bounded specialist collaboration.
- `nexus_research_add` — record an evidence source.

**Resources**
- `nexus://engines/catalog` — documented intelligence engine catalogue.
- `nexus://system/status` — system and runtime status summary.

See [MCP client configuration](docs/mcp_clients.md) for complete configuration examples and compatibility boundaries.

## Workflow composition

<p align="center">
  <img src="assets/banners/banner-workflow.svg" alt="Workflow composition banner" width="100%">
</p>

The Tool Composition Engine supports dependency-aware DAG execution, cycle rejection, bounded parallel execution, conditional branches, retries, persisted approval requests, timeout enforcement and cancellation. Every step routes through the secure execution boundary.

```mermaid
flowchart TD
    I["Workflow input"] --> A["Independent step A"]
    I --> B["Independent step B"]
    A --> C["Dependent step C"]
    B --> C
    C --> D{"Approval required?"}
    D -->|No| E["Secure execution"]
    D -->|Yes| H["Persisted approval request"]
    H --> E
    E --> V["Validate step result"]
    V --> O["Workflow result"]
    classDef input fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef task fill:#211B4B,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef gate fill:#3A2C18,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef done fill:#103B35,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    class I input
    class A,B,C task
    class D,H gate
    class E,V,O done
```

**Not implemented:** scheduled workflow execution. The worker currently provides an extension point rather than a built-in scheduler.

## Memory & knowledge

The Persistent Memory Engine documents eight memory categories, tenant isolation, version history, expiry/TTL, deletion controls and secret-pattern filtering. The Knowledge Graph Engine supports typed entities, weighted relationships, traversal and contradiction flags.

Important implementation boundary: the documented fallback retrieval method is deterministic lexical feature hashing (`lexical_hash_v1`), not a neural embedding model. pgvector support requires PostgreSQL with the extension provisioned; deployment documentation marks PostgreSQL runtime verification as environment-dependent.

## Security model

<p align="center">
  <img src="assets/banners/banner-security.svg" alt="Security and trust banner" width="100%">
</p>

Security is enforced as layered controls, not as a claim that one subprocess sandbox is a complete hostile-code isolation boundary.

| Control | Implementation documented in repository |
|---|---|
| Password storage | Argon2id |
| Session/API authentication | Signed JWT and scoped HMAC-SHA256 API keys |
| External MCP credentials | Fernet encryption at rest |
| Authorization | Role-based access control, scopes and tenant ownership checks |
| Tool trust | UNTRUSTED → ANALYZED → TESTED → VERIFIED → APPROVED, with quarantine/revocation paths |
| Source validation | AST import/call/dunder allowlist checks |
| Execution limits | Minimal environment, isolated temporary directory, hard timeout and memory monitoring |
| Auditability | Persistent audit events and correlation identifiers |
| Memory protection | Secret-pattern filtering before ordinary memory writes |
| Autonomy | L0–L5 controls, persisted approval requests and emergency stop |

### Production security considerations

- Use strong, stable `JWT_SECRET` and `ENCRYPTION_KEY` values.
- Set `APP_ENV=production`, disable tenant self-signup and API docs, restrict CORS and keep sandbox networking disabled.
- Keep PostgreSQL and Redis private; terminate public TLS at a trusted reverse proxy.
- The Streamable HTTP MCP server is documented as lacking per-request HTTP authentication; keep it on loopback/private networking or put an authenticated reverse proxy in front.
- For hostile multi-tenant tool execution, use OS-level isolation such as gVisor, Firecracker or hardened containers. The application subprocess sandbox alone is not a complete security boundary.
- Reverse-engineering functionality is for authorized analysis only. Credential theft, license/authentication bypass, DRM circumvention and unauthorized extraction are prohibited.

See [Security](docs/security.md) and [Production Security Baseline](docs/security_baseline.md).

## Dashboard & API

The FastAPI application backs the React 18 + TypeScript dashboard and exposes versioned REST endpoints under `/api/v1`.

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/health` | Runtime health snapshot |
| `GET /api/v1/ready` | Readiness probe; returns 503 when the database is unavailable |
| `GET /api/v1/version` | Version and optional build provenance |
| `GET /api/v1/diagnostics` | Authenticated component diagnostics |
| `GET /api/v1/engines` | Engine descriptors plus runtime status |
| `POST /api/v1/agents/pipeline` | Intent-to-execution agent pipeline |
| `POST /api/v1/multi-agent/run` | Bounded specialist collaboration |
| `POST /api/v1/models/route` | Provider/model routing |
| `POST /api/v1/tools/{id}/execute` | Policy-controlled tool execution |
| `POST /api/v1/workflows/{id}/execute` | Workflow execution |
| `GET /api/v1/audit` | Tenant audit trail |

The full endpoint summary is in [docs/api.md](docs/api.md).

## Quick start

<p align="center">
  <img src="assets/banners/banner-architecture.svg" alt="Quick start" width="100%">
</p>

### Requirements

| Requirement | Version / notes |
|---|---|
| Python | **3.12+** |
| Node.js | **18+**, only for dashboard or npm launcher workflows |
| Database | SQLite for local development; PostgreSQL recommended for production |
| Redis | Optional locally; recommended for shared multi-worker cache/queue behavior |
| Docker | Optional for container deployment |
| AI provider | Optional; configure supported providers and credentials if needed |

### 1. Clone

```bash
git clone https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX.git
cd NEXUS-TOOLX
```

### 2. Create the environment

**Windows PowerShell**
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux**
```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

### 3. Initialize the database

```bash
python main.py init-db
```

On Windows, use `.venv\Scripts\python.exe main.py init-db`.

### 4. Start the API

```bash
python main.py api --host 127.0.0.1 --port 8000
```

### 5. Start the MCP server

In a separate terminal:

```bash
python main.py mcp --transport stdio
```

For local Streamable HTTP:

```bash
python main.py mcp --transport streamable-http --host 127.0.0.1 --port 8765
```

Keep the HTTP MCP transport on loopback/private networking unless an authenticated reverse proxy is configured.

### 6. Start the dashboard

```bash
cd dashboard
npm ci
npm run dev
```

Production dashboard build:

```bash
npm run build
npm run lint
```

### Optional: configure AI clients automatically

The installer detects supported client configurations, previews changes, backs up existing configuration, asks for approval and validates the bridge handshake.

```bash
# Preview changes first
python main.py setup --dry-run

# Apply with interactive approval
python main.py setup

# Check installation and environment
python main.py status
python main.py doctor
```

Supported configuration targets include Claude Desktop, Claude Code, Cursor, VS Code, Windsurf and Gemini CLI. The actual desktop/editor applications are not claimed as tested merely because configuration files are validated.

## CLI reference

Run `python main.py --help` for the authoritative command list.

| Command | Description |
|---|---|
| `python main.py api` | Start the FastAPI REST gateway and dashboard host |
| `python main.py mcp --transport stdio` | Start MCP v2 over stdio |
| `python main.py mcp --transport streamable-http` | Start Streamable HTTP MCP |
| `python main.py worker` | Run the background job worker |
| `python main.py init-db` | Initialize schema and seed default tenant data |
| `python main.py setup --dry-run` | Preview local AI-client configuration changes |
| `python main.py setup` | Apply approved installer changes |
| `python main.py status` | Inspect local installer/client status |
| `python main.py connect --help` | Inspect cloud connection options |
| `python main.py disconnect --help` | Inspect credential revocation options |
| `python main.py doctor` | Run environment and bridge diagnostics |
| `python main.py update --dry-run` | Preview managed client configuration refresh |
| `python main.py uninstall --dry-run` | Preview removal of managed client entries |
| `python main.py integration-audit` | Run architecture consistency audit |
| `python main.py integration-health` | Run integration health summary |
| `python main.py integration-test` | Run integration workflow |
| `python main.py benchmark --count 10500` | Run registry metadata scale benchmark |

## Configuration

Copy `.env.example` to `.env` and review settings before running. Common variables:

| Variable | Purpose |
|---|---|
| `APP_ENV` | Development or strict production configuration |
| `APP_HOST` / `APP_PORT` | API bind address and port |
| `DATABASE_URL` | SQLite or PostgreSQL connection |
| `REDIS_URL` | Optional shared cache/queue |
| `JWT_SECRET` | Stable signing secret; required in production |
| `ENCRYPTION_KEY` | Fernet credential encryption key; required in production |
| `ALLOW_TENANT_SELF_SIGNUP` | Disable open tenant registration in production |
| `ENABLE_API_DOCS` | Disable interactive API docs in production |
| `CORS_ORIGINS` | Explicit allowed browser origins |
| `SANDBOX_ALLOW_NETWORK` | Keep disabled for production execution |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | Optional provider credentials |
| `MCP_TRANSPORT`, `MCP_HOST`, `MCP_PORT` | MCP transport configuration |

Never commit a real `.env`, API key, password, signing secret or private credential. Full reference: [docs/configuration.md](docs/configuration.md).

## Compatibility & verification boundaries

NEXUS TOOLX distinguishes implemented code, repository test evidence and external-client validation.

| Integration / environment | Status in repository documentation |
|---|---|
| Official MCP SDK client ↔ NEXUS stdio server | **Verified** end-to-end lifecycle test |
| NEXUS stdio federation client | **Verified** SDK lifecycle test |
| Streamable HTTP MCP | Implemented; compatibility guide marks live round-trip as not tested |
| Claude Desktop / Cursor / VS Code | Configuration examples; actual apps not run |
| Installer client config changes | Automated config tests and bridge handshake |
| Windows installer path | Tested on Windows |
| macOS / Linux installer paths | Implemented; not live-tested in documented environment |
| Public hosted cloud deployment | Not deployed in documented environment |
| npm registry package | Not published; local tarball launcher only |

For current evidence, read [MCP compatibility](docs/mcp_clients.md), [Installer guide](docs/install.md) and [Deployment guide](docs/deployment.md). Do not infer a live integration from a configuration example.

## CI & engineering workflow

The GitHub Actions workflow defines three jobs: backend quality, dashboard quality and a container job that depends on both.

```mermaid
flowchart TD
    P["Push / Pull request"] --> B["Backend job"]
    P --> D["Dashboard job"]
    B --> R["Ruff lint"]
    R --> T["Pytest"]
    T --> M["Alembic upgrade / downgrade / upgrade"]
    M --> I["Integration audit + test"]
    I --> S["10,500-record benchmark"]
    D --> DB["npm ci"]
    DB --> TB["Type-check + build"]
    TB --> DL["ESLint"]
    S --> C["Container build + readiness"]
    DL --> C
    C --> F["Workflow result"]
    classDef trigger fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef backend fill:#211B4B,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef frontend fill:#3A2C18,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef final fill:#103B35,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    class P trigger
    class B,R,T,M,I,S backend
    class D,DB,TB,DL frontend
    class C,F final
```

This diagram describes the configured workflow, not the status of a particular commit. See [GitHub Actions](https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX/actions) for actual run results.

### Run checks locally

```bash
# Python test suite
python -m pytest -v

# Ruff (same principal source areas as CI)
ruff check api integrations main.py models agents core engines execution memory registry storage workers tests

# Dashboard
cd dashboard
npm ci
npm run build
npm run lint
```

## Deployment

The canonical deployment guide describes a Docker Compose stack with FastAPI, a worker, PostgreSQL/pgvector, optional Redis and a TLS-terminating reverse proxy. Render is documented as a secondary option.

**No staging or production deployment is claimed by this README.** Review:
- [Production deployment](docs/deployment.md)
- [Operations, backup & rollback](docs/operations.md)
- [Production security baseline](docs/security_baseline.md)
- [Release process](docs/release_process.md)

## Repository map

```text
NEXUS-TOOLX/
├── actions/                 # Action contracts and execution helpers
├── agents/                  # Specialist profiles, collaboration, gateway, pipeline
├── api/                     # FastAPI routes, schemas, auth dependencies
├── assets/                  # Official brand, agent, banner, flowchart and state artwork
├── core/                    # Types, configuration, orchestration and 30-engine catalogue
├── dashboard/               # React + TypeScript operations dashboard
├── engines/                 # Research, simulation, discovery and reverse engineering
├── execution/               # Permissions, approvals, runtime and secure executor
├── integrations/            # MCP server, federation, provider and diagnostics integrations
├── memory/                  # Persistent memory and knowledge graph
├── models/                  # Provider profiles, adapters and model router
├── nexus_installer/         # Local client installer, bridge and cloud connection CLI
├── registry/                # Tool metadata, lifecycle and native tool catalogue
├── storage/                 # SQLAlchemy models, database and migrations
├── tests/                   # Unit, integration, security and protocol tests
├── workers/                 # Background worker loop
├── docs/                    # Architecture, API, security, install and operations guides
├── main.py                  # Unified CLI entry point
├── pyproject.toml            # Python package metadata and console script
├── requirements.txt          # Runtime dependencies
├── requirements-dev.txt      # Test and lint dependencies
├── Dockerfile                # Production container build
└── docker-compose.yml        # Local/production stack definition
```

## Documentation

| Document | Description |
|---|---|
| [Architecture](docs/architecture.md) | Nine layers, engine catalogue and runtime integration |
| [API Reference](docs/api.md) | REST endpoints, authentication and capability groups |
| [MCP Clients](docs/mcp_clients.md) | Transport, client configuration, federation and compatibility |
| [Installer](docs/install.md) | Setup, status, connect, disconnect, doctor and uninstall |
| [Configuration](docs/configuration.md) | Environment variables, database, providers and diagnostics |
| [Security](docs/security.md) | Tool trust lifecycle and defense-in-depth controls |
| [Security Baseline](docs/security_baseline.md) | Production hardening and residual risks |
| [Deployment](docs/deployment.md) | Docker Compose, Render, TLS and staging plan |
| [Operations](docs/operations.md) | Health, monitoring, backup, recovery and rollback |
| [Development](docs/development.md) | Agents, tools, workflows, memory and testing |
| [Release Process](docs/release_process.md) | Versioning, provenance and release checklist |
| [Changelog](CHANGELOG.md) | Project changes and release history |
| [Contributing](CONTRIBUTING.md) | Contribution requirements and security expectations |
| [Third-party Notices](THIRD_PARTY_NOTICES.md) | Vendored source and upstream license provenance |

## Complete visual asset library

All **112 files under `assets/`** were enumerated from the current Git tree. The visual artwork is presented below by category. Each original image is linked to its source path; SVG and PNG variants are both retained and referenced. The ICO favicon is linked directly because GitHub Markdown does not reliably render ICO files.

<details>
<summary><strong>Open complete visual asset catalogue</strong> · 111 visual files + asset guide</summary>

<details>
<summary><strong>Brand identity</strong> · 34 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/brand/apple-touch-icon.png"><img src="assets/brand/apple-touch-icon.png" alt="apple touch icon" width="130"></a><br><sub>apple touch icon</sub></td><td align="center" valign="top"><a href="assets/brand/brand-identity-reference.png"><img src="assets/brand/brand-identity-reference.png" alt="brand identity reference" width="190"></a><br><sub>brand identity reference</sub></td><td align="center" valign="top"><a href="assets/brand/brand-identity-reference.svg"><img src="assets/brand/brand-identity-reference.svg" alt="brand identity reference" width="190"></a><br><sub>brand identity reference</sub></td><td align="center" valign="top"><a href="assets/brand/favicon-16.png"><img src="assets/brand/favicon-16.png" alt="favicon 16" width="130"></a><br><sub>favicon 16</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/favicon-32.png"><img src="assets/brand/favicon-32.png" alt="favicon 32" width="130"></a><br><sub>favicon 32</sub></td><td align="center" valign="top"><a href="assets/brand/favicon-48.png"><img src="assets/brand/favicon-48.png" alt="favicon 48" width="130"></a><br><sub>favicon 48</sub></td><td align="center" valign="top"><a href="assets/brand/favicon.ico"><strong>favicon</strong></a><br><sub>ICO favicon · open file</sub></td><td align="center" valign="top"><a href="assets/brand/favicon.svg"><img src="assets/brand/favicon.svg" alt="favicon" width="130"></a><br><sub>favicon</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/icon-192.png"><img src="assets/brand/icon-192.png" alt="icon 192" width="130"></a><br><sub>icon 192</sub></td><td align="center" valign="top"><a href="assets/brand/icon-512.png"><img src="assets/brand/icon-512.png" alt="icon 512" width="130"></a><br><sub>icon 512</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-dark.png"><img src="assets/brand/nexus-toolx-horizontal-dark.png" alt="nexus toolx horizontal dark" width="130"></a><br><sub>nexus toolx horizontal dark</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-dark.svg"><img src="assets/brand/nexus-toolx-horizontal-dark.svg" alt="nexus toolx horizontal dark" width="130"></a><br><sub>nexus toolx horizontal dark</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-light.png"><img src="assets/brand/nexus-toolx-horizontal-light.png" alt="nexus toolx horizontal light" width="130"></a><br><sub>nexus toolx horizontal light</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-light.svg"><img src="assets/brand/nexus-toolx-horizontal-light.svg" alt="nexus toolx horizontal light" width="130"></a><br><sub>nexus toolx horizontal light</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-mono-black.png"><img src="assets/brand/nexus-toolx-horizontal-mono-black.png" alt="nexus toolx horizontal mono black" width="130"></a><br><sub>nexus toolx horizontal mono black</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-mono-black.svg"><img src="assets/brand/nexus-toolx-horizontal-mono-black.svg" alt="nexus toolx horizontal mono black" width="130"></a><br><sub>nexus toolx horizontal mono black</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-mono-white.png"><img src="assets/brand/nexus-toolx-horizontal-mono-white.png" alt="nexus toolx horizontal mono white" width="130"></a><br><sub>nexus toolx horizontal mono white</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-horizontal-mono-white.svg"><img src="assets/brand/nexus-toolx-horizontal-mono-white.svg" alt="nexus toolx horizontal mono white" width="130"></a><br><sub>nexus toolx horizontal mono white</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-dark.png"><img src="assets/brand/nexus-toolx-icon-dark.png" alt="nexus toolx icon dark" width="130"></a><br><sub>nexus toolx icon dark</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-dark.svg"><img src="assets/brand/nexus-toolx-icon-dark.svg" alt="nexus toolx icon dark" width="130"></a><br><sub>nexus toolx icon dark</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-light.png"><img src="assets/brand/nexus-toolx-icon-light.png" alt="nexus toolx icon light" width="130"></a><br><sub>nexus toolx icon light</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-light.svg"><img src="assets/brand/nexus-toolx-icon-light.svg" alt="nexus toolx icon light" width="130"></a><br><sub>nexus toolx icon light</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-mono-black.png"><img src="assets/brand/nexus-toolx-icon-mono-black.png" alt="nexus toolx icon mono black" width="130"></a><br><sub>nexus toolx icon mono black</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-mono-black.svg"><img src="assets/brand/nexus-toolx-icon-mono-black.svg" alt="nexus toolx icon mono black" width="130"></a><br><sub>nexus toolx icon mono black</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-mono-white.png"><img src="assets/brand/nexus-toolx-icon-mono-white.png" alt="nexus toolx icon mono white" width="130"></a><br><sub>nexus toolx icon mono white</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-icon-mono-white.svg"><img src="assets/brand/nexus-toolx-icon-mono-white.svg" alt="nexus toolx icon mono white" width="130"></a><br><sub>nexus toolx icon mono white</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-dark.png"><img src="assets/brand/nexus-toolx-vertical-dark.png" alt="nexus toolx vertical dark" width="130"></a><br><sub>nexus toolx vertical dark</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-dark.svg"><img src="assets/brand/nexus-toolx-vertical-dark.svg" alt="nexus toolx vertical dark" width="130"></a><br><sub>nexus toolx vertical dark</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-light.png"><img src="assets/brand/nexus-toolx-vertical-light.png" alt="nexus toolx vertical light" width="130"></a><br><sub>nexus toolx vertical light</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-light.svg"><img src="assets/brand/nexus-toolx-vertical-light.svg" alt="nexus toolx vertical light" width="130"></a><br><sub>nexus toolx vertical light</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-mono-black.png"><img src="assets/brand/nexus-toolx-vertical-mono-black.png" alt="nexus toolx vertical mono black" width="130"></a><br><sub>nexus toolx vertical mono black</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-mono-black.svg"><img src="assets/brand/nexus-toolx-vertical-mono-black.svg" alt="nexus toolx vertical mono black" width="130"></a><br><sub>nexus toolx vertical mono black</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-mono-white.png"><img src="assets/brand/nexus-toolx-vertical-mono-white.png" alt="nexus toolx vertical mono white" width="130"></a><br><sub>nexus toolx vertical mono white</sub></td><td align="center" valign="top"><a href="assets/brand/nexus-toolx-vertical-mono-white.svg"><img src="assets/brand/nexus-toolx-vertical-mono-white.svg" alt="nexus toolx vertical mono white" width="130"></a><br><sub>nexus toolx vertical mono white</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Specialist agents</strong> · 28 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/agents/agent-chief-orchestrator.png"><img src="assets/agents/agent-chief-orchestrator.png" alt="agent chief orchestrator" width="130"></a><br><sub>agent chief orchestrator</sub></td><td align="center" valign="top"><a href="assets/agents/agent-chief-orchestrator.svg"><img src="assets/agents/agent-chief-orchestrator.svg" alt="agent chief orchestrator" width="130"></a><br><sub>agent chief orchestrator</sub></td><td align="center" valign="top"><a href="assets/agents/agent-coding.png"><img src="assets/agents/agent-coding.png" alt="agent coding" width="130"></a><br><sub>agent coding</sub></td><td align="center" valign="top"><a href="assets/agents/agent-coding.svg"><img src="assets/agents/agent-coding.svg" alt="agent coding" width="130"></a><br><sub>agent coding</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/agents/agent-critic.png"><img src="assets/agents/agent-critic.png" alt="agent critic" width="130"></a><br><sub>agent critic</sub></td><td align="center" valign="top"><a href="assets/agents/agent-critic.svg"><img src="assets/agents/agent-critic.svg" alt="agent critic" width="130"></a><br><sub>agent critic</sub></td><td align="center" valign="top"><a href="assets/agents/agent-data.png"><img src="assets/agents/agent-data.png" alt="agent data" width="130"></a><br><sub>agent data</sub></td><td align="center" valign="top"><a href="assets/agents/agent-data.svg"><img src="assets/agents/agent-data.svg" alt="agent data" width="130"></a><br><sub>agent data</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/agents/agent-engineering.png"><img src="assets/agents/agent-engineering.png" alt="agent engineering" width="130"></a><br><sub>agent engineering</sub></td><td align="center" valign="top"><a href="assets/agents/agent-engineering.svg"><img src="assets/agents/agent-engineering.svg" alt="agent engineering" width="130"></a><br><sub>agent engineering</sub></td><td align="center" valign="top"><a href="assets/agents/agent-memory.png"><img src="assets/agents/agent-memory.png" alt="agent memory" width="130"></a><br><sub>agent memory</sub></td><td align="center" valign="top"><a href="assets/agents/agent-memory.svg"><img src="assets/agents/agent-memory.svg" alt="agent memory" width="130"></a><br><sub>agent memory</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/agents/agent-research.png"><img src="assets/agents/agent-research.png" alt="agent research" width="130"></a><br><sub>agent research</sub></td><td align="center" valign="top"><a href="assets/agents/agent-research.svg"><img src="assets/agents/agent-research.svg" alt="agent research" width="130"></a><br><sub>agent research</sub></td><td align="center" valign="top"><a href="assets/agents/agent-roster.png"><img src="assets/agents/agent-roster.png" alt="agent roster" width="170"></a><br><sub>agent roster</sub></td><td align="center" valign="top"><a href="assets/agents/agent-roster.svg"><img src="assets/agents/agent-roster.svg" alt="agent roster" width="170"></a><br><sub>agent roster</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/agents/agent-scientist.png"><img src="assets/agents/agent-scientist.png" alt="agent scientist" width="130"></a><br><sub>agent scientist</sub></td><td align="center" valign="top"><a href="assets/agents/agent-scientist.svg"><img src="assets/agents/agent-scientist.svg" alt="agent scientist" width="130"></a><br><sub>agent scientist</sub></td><td align="center" valign="top"><a href="assets/agents/agent-security.png"><img src="assets/agents/agent-security.png" alt="agent security" width="130"></a><br><sub>agent security</sub></td><td align="center" valign="top"><a href="assets/agents/agent-security.svg"><img src="assets/agents/agent-security.svg" alt="agent security" width="130"></a><br><sub>agent security</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/agents/agent-simulation.png"><img src="assets/agents/agent-simulation.png" alt="agent simulation" width="130"></a><br><sub>agent simulation</sub></td><td align="center" valign="top"><a href="assets/agents/agent-simulation.svg"><img src="assets/agents/agent-simulation.svg" alt="agent simulation" width="130"></a><br><sub>agent simulation</sub></td><td align="center" valign="top"><a href="assets/agents/agent-strategy.png"><img src="assets/agents/agent-strategy.png" alt="agent strategy" width="130"></a><br><sub>agent strategy</sub></td><td align="center" valign="top"><a href="assets/agents/agent-strategy.svg"><img src="assets/agents/agent-strategy.svg" alt="agent strategy" width="130"></a><br><sub>agent strategy</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/agents/agent-tool-architect.png"><img src="assets/agents/agent-tool-architect.png" alt="agent tool architect" width="130"></a><br><sub>agent tool architect</sub></td><td align="center" valign="top"><a href="assets/agents/agent-tool-architect.svg"><img src="assets/agents/agent-tool-architect.svg" alt="agent tool architect" width="130"></a><br><sub>agent tool architect</sub></td><td align="center" valign="top"><a href="assets/agents/agent-verification.png"><img src="assets/agents/agent-verification.png" alt="agent verification" width="130"></a><br><sub>agent verification</sub></td><td align="center" valign="top"><a href="assets/agents/agent-verification.svg"><img src="assets/agents/agent-verification.svg" alt="agent verification" width="130"></a><br><sub>agent verification</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Section banners & dividers</strong> · 10 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/banners/banner-architecture.svg"><img src="assets/banners/banner-architecture.svg" alt="banner architecture" width="130"></a><br><sub>banner architecture</sub></td><td align="center" valign="top"><a href="assets/banners/banner-intelligence.svg"><img src="assets/banners/banner-intelligence.svg" alt="banner intelligence" width="130"></a><br><sub>banner intelligence</sub></td><td align="center" valign="top"><a href="assets/banners/banner-multi-agent.svg"><img src="assets/banners/banner-multi-agent.svg" alt="banner multi agent" width="130"></a><br><sub>banner multi agent</sub></td><td align="center" valign="top"><a href="assets/banners/banner-security.svg"><img src="assets/banners/banner-security.svg" alt="banner security" width="130"></a><br><sub>banner security</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/banners/banner-tool-registry.svg"><img src="assets/banners/banner-tool-registry.svg" alt="banner tool registry" width="130"></a><br><sub>banner tool registry</sub></td><td align="center" valign="top"><a href="assets/banners/banner-workflow.svg"><img src="assets/banners/banner-workflow.svg" alt="banner workflow" width="130"></a><br><sub>banner workflow</sub></td><td align="center" valign="top"><a href="assets/banners/divider-signal.svg"><img src="assets/banners/divider-signal.svg" alt="divider signal" width="130"></a><br><sub>divider signal</sub></td><td align="center" valign="top"><a href="assets/banners/divider.svg"><img src="assets/banners/divider.svg" alt="divider" width="130"></a><br><sub>divider</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/banners/docs-header.svg"><img src="assets/banners/docs-header.svg" alt="docs header" width="130"></a><br><sub>docs header</sub></td><td align="center" valign="top"><a href="assets/banners/readme-hero.svg"><img src="assets/banners/readme-hero.svg" alt="readme hero" width="130"></a><br><sub>readme hero</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Animated signal & backgrounds</strong> · 3 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/animations/logo-signal.svg"><img src="assets/animations/logo-signal.svg" alt="logo signal" width="130"></a><br><sub>logo signal</sub></td><td align="center" valign="top"><a href="assets/backgrounds/deep-space-grid.svg"><img src="assets/backgrounds/deep-space-grid.svg" alt="deep space grid" width="130"></a><br><sub>deep space grid</sub></td><td align="center" valign="top"><a href="assets/backgrounds/neural-mesh.svg"><img src="assets/backgrounds/neural-mesh.svg" alt="neural mesh" width="130"></a><br><sub>neural mesh</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Architecture & workflow diagrams</strong> · 4 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/flowcharts/animated/nine-layer-architecture.svg"><img src="assets/flowcharts/animated/nine-layer-architecture.svg" alt="nine layer architecture" width="210"></a><br><sub>nine layer architecture</sub></td><td align="center" valign="top"><a href="assets/flowcharts/animated/tool-trust-lifecycle.svg"><img src="assets/flowcharts/animated/tool-trust-lifecycle.svg" alt="tool trust lifecycle" width="210"></a><br><sub>tool trust lifecycle</sub></td><td align="center" valign="top"><a href="assets/flowcharts/architecture/nine-layer-architecture-static.png"><img src="assets/flowcharts/architecture/nine-layer-architecture-static.png" alt="nine layer architecture static" width="210"></a><br><sub>nine layer architecture static</sub></td><td align="center" valign="top"><a href="assets/flowcharts/workflows/tool-trust-lifecycle-static.png"><img src="assets/flowcharts/workflows/tool-trust-lifecycle-static.png" alt="tool trust lifecycle static" width="210"></a><br><sub>tool trust lifecycle static</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Registry illustrations</strong> · 6 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/registry/registry-global.png"><img src="assets/registry/registry-global.png" alt="registry global" width="130"></a><br><sub>registry global</sub></td><td align="center" valign="top"><a href="assets/registry/registry-global.svg"><img src="assets/registry/registry-global.svg" alt="registry global" width="130"></a><br><sub>registry global</sub></td><td align="center" valign="top"><a href="assets/registry/registry-quarantine.png"><img src="assets/registry/registry-quarantine.png" alt="registry quarantine" width="130"></a><br><sub>registry quarantine</sub></td><td align="center" valign="top"><a href="assets/registry/registry-quarantine.svg"><img src="assets/registry/registry-quarantine.svg" alt="registry quarantine" width="130"></a><br><sub>registry quarantine</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/registry/registry-temporary.png"><img src="assets/registry/registry-temporary.png" alt="registry temporary" width="130"></a><br><sub>registry temporary</sub></td><td align="center" valign="top"><a href="assets/registry/registry-temporary.svg"><img src="assets/registry/registry-temporary.svg" alt="registry temporary" width="130"></a><br><sub>registry temporary</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Security & trust states</strong> · 18 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/security/trust-analyzed.png"><img src="assets/security/trust-analyzed.png" alt="trust analyzed" width="130"></a><br><sub>trust analyzed</sub></td><td align="center" valign="top"><a href="assets/security/trust-analyzed.svg"><img src="assets/security/trust-analyzed.svg" alt="trust analyzed" width="130"></a><br><sub>trust analyzed</sub></td><td align="center" valign="top"><a href="assets/security/trust-approved.png"><img src="assets/security/trust-approved.png" alt="trust approved" width="130"></a><br><sub>trust approved</sub></td><td align="center" valign="top"><a href="assets/security/trust-approved.svg"><img src="assets/security/trust-approved.svg" alt="trust approved" width="130"></a><br><sub>trust approved</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/security/trust-pending.png"><img src="assets/security/trust-pending.png" alt="trust pending" width="130"></a><br><sub>trust pending</sub></td><td align="center" valign="top"><a href="assets/security/trust-pending.svg"><img src="assets/security/trust-pending.svg" alt="trust pending" width="130"></a><br><sub>trust pending</sub></td><td align="center" valign="top"><a href="assets/security/trust-quarantined.png"><img src="assets/security/trust-quarantined.png" alt="trust quarantined" width="130"></a><br><sub>trust quarantined</sub></td><td align="center" valign="top"><a href="assets/security/trust-quarantined.svg"><img src="assets/security/trust-quarantined.svg" alt="trust quarantined" width="130"></a><br><sub>trust quarantined</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/security/trust-rejected.png"><img src="assets/security/trust-rejected.png" alt="trust rejected" width="130"></a><br><sub>trust rejected</sub></td><td align="center" valign="top"><a href="assets/security/trust-rejected.svg"><img src="assets/security/trust-rejected.svg" alt="trust rejected" width="130"></a><br><sub>trust rejected</sub></td><td align="center" valign="top"><a href="assets/security/trust-revoked.png"><img src="assets/security/trust-revoked.png" alt="trust revoked" width="130"></a><br><sub>trust revoked</sub></td><td align="center" valign="top"><a href="assets/security/trust-revoked.svg"><img src="assets/security/trust-revoked.svg" alt="trust revoked" width="130"></a><br><sub>trust revoked</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/security/trust-tested.png"><img src="assets/security/trust-tested.png" alt="trust tested" width="130"></a><br><sub>trust tested</sub></td><td align="center" valign="top"><a href="assets/security/trust-tested.svg"><img src="assets/security/trust-tested.svg" alt="trust tested" width="130"></a><br><sub>trust tested</sub></td><td align="center" valign="top"><a href="assets/security/trust-untrusted.png"><img src="assets/security/trust-untrusted.png" alt="trust untrusted" width="130"></a><br><sub>trust untrusted</sub></td><td align="center" valign="top"><a href="assets/security/trust-untrusted.svg"><img src="assets/security/trust-untrusted.svg" alt="trust untrusted" width="130"></a><br><sub>trust untrusted</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/security/trust-verified.png"><img src="assets/security/trust-verified.png" alt="trust verified" width="130"></a><br><sub>trust verified</sub></td><td align="center" valign="top"><a href="assets/security/trust-verified.svg"><img src="assets/security/trust-verified.svg" alt="trust verified" width="130"></a><br><sub>trust verified</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Showcase & social previews</strong> · 7 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/previews/social-preview.png"><img src="assets/previews/social-preview.png" alt="social preview" width="130"></a><br><sub>social preview</sub></td><td align="center" valign="top"><a href="assets/previews/social-preview.svg"><img src="assets/previews/social-preview.svg" alt="social preview" width="130"></a><br><sub>social preview</sub></td><td align="center" valign="top"><a href="assets/showcase/architecture-and-ui.gallery.svg"><img src="assets/showcase/architecture-and-ui.gallery.svg" alt="architecture and ui.gallery" width="130"></a><br><sub>architecture and ui.gallery</sub></td><td align="center" valign="top"><a href="assets/showcase/architecture-and-ui.svg"><img src="assets/showcase/architecture-and-ui.svg" alt="architecture and ui" width="130"></a><br><sub>architecture and ui</sub></td></tr>
<tr><td align="center" valign="top"><a href="assets/showcase/brand-and-agents.gallery.svg"><img src="assets/showcase/brand-and-agents.gallery.svg" alt="brand and agents.gallery" width="130"></a><br><sub>brand and agents.gallery</sub></td><td align="center" valign="top"><a href="assets/showcase/registry-and-security.gallery.svg"><img src="assets/showcase/registry-and-security.gallery.svg" alt="registry and security.gallery" width="130"></a><br><sub>registry and security.gallery</sub></td><td align="center" valign="top"><a href="assets/showcase/social-preview.svg"><img src="assets/showcase/social-preview.svg" alt="social preview" width="130"></a><br><sub>social preview</sub></td></tr>
</table>
</details>

<details>
<summary><strong>Root hero</strong> · 1 files</summary>

<table>
<tr><td align="center" valign="top"><a href="assets/readme-hero.svg"><img src="assets/readme-hero.svg" alt="readme hero" width="130"></a><br><sub>readme hero</sub></td></tr>
</table>
</details>

<p><a href="assets/README.md">Open the asset palette, animation and usage guide</a></p>
</details>

<p align="center">
  <img src="assets/banners/divider-signal.svg" alt="" width="100%">
</p>

## License & attribution

NEXUS TOOLX is distributed under the **NEXUS-TOOLX Public Attribution Non-Commercial License v1.0**.

- Non-commercial use is permitted only within the exact terms of [LICENSE](LICENSE).
- Attribution to the original project and author is required for permitted copies and modifications.
- Commercial use, hosted commercial services, paid API access and monetized redistribution require separate prior written permission from the applicable rights holder.
- Third-party components and vendored materials remain subject to their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

This is **not** an MIT or Apache-2.0 licensed project. Read the full license before using, modifying or redistributing the repository.

<p align="center">
  <img src="assets/brand/nexus-toolx-horizontal-dark.svg" alt="NEXUS TOOLX" width="340">
  <br>
  <strong>INTELLIGENCE · CONNECTIVITY · TOOLING · SECURITY · VERIFICATION</strong><br>
  <sub>Connect systems. Govern capabilities. Verify execution.</sub>
</p>
