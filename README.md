<p align="center">
  <img src="assets/readme-hero.svg" alt="NEXUS TOOLX — Universal AI Intelligence and Capability Infrastructure" width="100%">
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+"></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-SDK%202.4.1-27D9FF?logo=protocols.io&logoColor=080D1B" alt="MCP SDK 2.4.1"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://react.dev/"><img src="https://img.shields.io/badge/Dashboard-React%20%2B%20TypeScript-3178C6?logo=react&logoColor=white" alt="React and TypeScript"></a>
  <img src="https://img.shields.io/badge/Release-1.0.0--rc.1-8B6CFF" alt="Release candidate 1.0.0">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Attribution%20%2B%20Non--Commercial-FFBE55" alt="Attribution non-commercial license"></a>
</p>

<p align="center"><strong>A modular control plane for MCP connectivity, AI orchestration, specialist agents, tool lifecycle management and policy-governed execution.</strong></p>
<p align="center">
  <a href="#why-nexus-toolx">Overview</a> · <a href="#capability-map">Capabilities</a> · <a href="#architecture">Architecture</a> · <a href="#quick-start">Quick start</a> · <a href="docs/">Documentation</a>
</p>

---

## Why NEXUS TOOLX

NEXUS TOOLX is a universal AI intelligence and capability infrastructure project. It brings together a versioned tool registry, MCP gateway, orchestration pipeline, specialist-agent profiles, persistent memory, workflow composition, provider routing and a secure execution boundary.

It is designed to connect AI clients and agents to governed tools and repeatable workflows—while keeping permissions, trust state, approval and audit controls in the execution path.

> **Scope note:** NEXUS TOOLX is infrastructure for building and governing AI workflows. MCP connectivity, orchestration or tool creation alone does not establish AGI, ASI or autonomous general intelligence.

## Capability map

| Area | What is implemented |
|---|---|
| **MCP connectivity** | Official MCP Python SDK v2 server with stdio and Streamable HTTP transport paths. |
| **REST and dashboard** | FastAPI gateway plus a React + TypeScript dashboard. |
| **Intelligence architecture** | Nine architectural layers and a documented catalogue of 30 intelligence engines. |
| **Orchestration** | Cognitive orchestrator, intent-to-execution pipeline, model routing and provider runtime. |
| **Specialist agents** | 13 deterministic specialist profiles spanning research, science, engineering, coding, security, data, strategy, critique, verification, simulation, memory and tool architecture. |
| **Tool lifecycle** | Native tools, AI-assisted tool factory, import, federation, composition, versioning and lifecycle controls. |
| **Registry governance** | Separate Global, Temporary and Quarantine registries. |
| **Secure execution** | RBAC/scope checks, trust-state enforcement, JSON Schema validation, AST checks, sandbox execution and audit records. |
| **Memory and knowledge** | Eight memory categories, tenant isolation, version history, TTL and secret-pattern blocking. |
| **Workflow engine** | DAG execution, conditional branches, bounded parallel steps, retries, approval gates and cancellation. |
| **Engineering intelligence** | Authorized reverse-engineering adapters and capability catalogue; external specialist providers are not bundled. |
| **Operations** | Installer CLI, diagnostics, integration audit/health/test commands and registry benchmark tooling. |

## Architecture

The architecture is organized into nine logical layers. The diagram illustrates the documented dependency flow; implementation details live in [docs/architecture.md](docs/architecture.md).

~~~mermaid
flowchart LR
    L1["L1 · Connectivity<br/>MCP v2 / FastAPI"] e1@--> L2["L2 · Orchestration<br/>Cognitive Router"]
    L2 e2@--> L3["L3 · Cognition<br/>Reasoning / Planning"]
    L2 e3@--> L4["L4 · Memory & Knowledge<br/>8 Categories / KG"]
    L2 e4@--> L5["L5 · Multi-Agent<br/>13 Specialist Profiles"]
    L2 e5@--> L6["L6 · Tool Intelligence<br/>Discovery / Factory / Federation"]
    L6 e6@--> L7["L7 · Engineering<br/>Authorized Analysis"]
    L6 e7@--> L8["L8 · Secure Execution<br/>RBAC / Sandbox / Audit"]
    L8 e8@--> L9["L9 · Evaluation & Evolution<br/>Verification / Performance / Recovery"]
    L9 e9@--> L2

    e1@{ animation: fast }
    e2@{ animation: slow }
    e3@{ animation: slow }
    e4@{ animation: slow }
    e5@{ animation: fast }
    e6@{ animation: slow }
    e7@{ animation: fast }
    e8@{ animation: fast }
    e9@{ animation: slow }

    classDef layer fill:#111C33,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef cognition fill:#171A3A,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef safe fill:#102C2B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    class L1,L2,L6,L7 layer
    class L3,L4,L5 cognition
    class L8,L9 safe
~~~

### Runtime request path

~~~mermaid
flowchart TD
    C["AI Client / External Agent"] e1@--> T["MCP v2 Server or REST API"]
    T e2@--> G["Gateway + Authentication"]
    G e3@--> P["Agent Execution Pipeline"]
    P e4@--> O["Cognitive Orchestrator"]
    O e5@--> S["Specialist Selection"]
    O e6@--> M["Memory Context"]
    O e7@--> R["Model / Provider Router"]
    S e8@--> D["Capability & Tool Discovery"]
    D e9@--> X["Secure Execution Engine"]
    X e10@--> V["Validation + Audit"]
    V e11@--> F["Result / Evidence / Memory Update"]

    e1@{ animation: fast }
    e2@{ animation: fast }
    e3@{ animation: slow }
    e4@{ animation: slow }
    e5@{ animation: slow }
    e6@{ animation: slow }
    e7@{ animation: slow }
    e8@{ animation: fast }
    e9@{ animation: fast }
    e10@{ animation: fast }
    e11@{ animation: slow }

    classDef entry fill:#111C33,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef brain fill:#171A3A,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef guarded fill:#102C2B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    class C,T,G entry
    class P,O,S,M,R,D brain
    class X,V,F guarded
~~~

### Tool trust lifecycle

Imported and federated tools do not become executable merely because they were discovered. The documented lifecycle requires analysis, sandbox smoke testing, verification and operator/admin approval. Unsafe or revoked paths are deliberately static.

~~~mermaid
flowchart LR
    U["UNTRUSTED"] e1@--> A["ANALYZED<br/>AST Static Audit"]
    A e2@--> T["TESTED<br/>Sandbox Smoke Test"]
    T e3@--> V["VERIFIED<br/>Verification Suite"]
    V e4@--> P["APPROVED<br/>Operator/Admin"]
    P e5@--> E["EXECUTABLE<br/>Policy Checked"]

    U e6@-.-> Q["QUARANTINED"]
    A e7@-.-> Q
    T e8@-.-> Q
    V e9@-.-> Q
    P e10@-.-> R["REVOKED"]
    Q e11@-.-> R
    Q e12@--> A

    e1@{ animation: slow }
    e2@{ animation: slow }
    e3@{ animation: fast }
    e4@{ animation: fast }
    e5@{ animation: fast }
    e6@{ animate: false }
    e7@{ animate: false }
    e8@{ animate: false }
    e9@{ animate: false }
    e10@{ animate: false }
    e11@{ animate: false }
    e12@{ animation: slow }

    classDef active fill:#111C33,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef verified fill:#102C2B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    classDef pending fill:#302719,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef blocked fill:#321B27,stroke:#FF5C75,stroke-width:2px,color:#F4F7FC
    class U,A,T active
    class V,P,E verified
    class Q pending
    class R blocked
    linkStyle 5,6,7,8,9,10 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
~~~

### Registry separation

| Registry | Purpose | Typical contents |
|---|---|---|
| **Global** | Trusted, verified and approved tools available for wider use. | Approved canonical implementations. |
| **Temporary** | Holds submissions that are pending, unverified or paused before required checks finish. | Verification waiting, AI-capacity/credit pause, review pending. |
| **Quarantine** | Isolates submissions that fail checks or trigger suspicious/blocked conditions. | Failed, unsafe or rejected candidates. |

The Global registry is not a shortcut around verification. Temporary submissions must not be presented as production-approved tools.

## Specialist profile catalogue

The current roster contains 13 deterministic specialist profiles:

| Profile | Focus |
|---|---|
| Chief Orchestrator | Task decomposition, delegation, budgets and synthesis |
| Research Agent | Evidence gathering, citations and source credibility |
| Scientist Agent | Hypotheses, experiments and statistical rigor |
| Engineering Agent | Architecture, reliability and systems design |
| Coding Agent | Code generation, debugging and refactoring |
| Security Agent | Threat modelling, authorization and sandbox controls |
| Data Agent | Schemas, SQL, pipelines and data quality |
| Strategy Agent | Trade-offs, prioritization and roadmaps |
| Critic Agent | Assumptions, gaps and contradictions |
| Verification Agent | Evidence, schemas and test assertions |
| Simulation Agent | Scenarios, sensitivity and failure forecasting |
| Memory Agent | Consolidation, deduplication and provenance |
| Tool Architect Agent | Tool contracts, composition and MCP interoperability |

These are deterministic role profiles in the current codebase; this description does not claim that each profile is an independently hosted LLM.

## Quick start

**Requirements:** Python 3.12 or newer. Node.js 18+ is only needed for the dashboard/npm launcher workflow. Docker and WSL are not required for the local CLI/MCP path.

### 1. Clone and create an environment

**Windows PowerShell**

~~~powershell
git clone https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX.git
cd NEXUS-TOOLX
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
~~~

**macOS / Linux**

~~~bash
git clone https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX.git
cd NEXUS-TOOLX
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
~~~

Review .env and set strong, unique production secrets before any shared or production deployment. Never commit real API keys, passwords, signing secrets or encryption keys.

### 2. Initialize the database

~~~bash
python main.py init-db
~~~

### 3. Start the API

~~~bash
python main.py api
~~~

The FastAPI service uses the configured host and port. See [docs/configuration.md](docs/configuration.md).

### 4. Start the MCP server

Run in a separate terminal:

~~~bash
python main.py mcp --transport stdio
~~~

For a Streamable HTTP server path:

~~~bash
python main.py mcp --transport streamable-http
~~~

See [docs/mcp_clients.md](docs/mcp_clients.md) for client configuration and authentication. Use scoped API keys for shared environments.

### 5. Start the dashboard in development mode

~~~bash
cd dashboard
npm install
npm run dev
~~~

To create a production dashboard build:

~~~bash
npm run build
~~~

### Windows helper

The repository also includes a PowerShell setup helper:

~~~powershell
.\scripts\setup.ps1
~~~

It creates the Python environment, prepares .env, initializes the database and builds the dashboard.

## CLI and developer commands

Run **python main.py --help** to see available commands.

| Command | Purpose |
|---|---|
| **python main.py api** | Start the FastAPI gateway and dashboard host. |
| **python main.py mcp --transport stdio** | Start the MCP v2 stdio server. |
| **python main.py mcp --transport streamable-http** | Start the MCP Streamable HTTP path. |
| **python main.py worker** | Start the background worker loop. |
| **python main.py init-db** | Initialize database and seed verified native tools/providers. |
| **python main.py integration-audit** | Run architecture consistency checks. |
| **python main.py integration-health** | Summarize integration health. |
| **python main.py integration-test** | Run the integration workflow. |
| **python main.py benchmark --count 10500** | Benchmark registry metadata scale. |

Run the test suite from the repository root:

~~~bash
python -m pytest -v
~~~

## Compatibility and verification status

Please distinguish implemented paths from live-tested integrations.

| Integration | Current documented status |
|---|---|
| NEXUS MCP server via official SDK client over stdio | **VERIFIED** end to end in repository tests. |
| NEXUS MCP Streamable HTTP server | **IMPLEMENTED · NOT TESTED LIVE**. |
| NEXUS federation client over stdio | **VERIFIED** through the official SDK lifecycle tests. |
| NEXUS federation client over Streamable HTTP | **IMPLEMENTED · NOT TESTED LIVE**. |
| Claude Desktop / Cursor / VS Code configuration generation | **CONFIGURATION-ONLY**; the actual desktop/editor apps were not run in the test environment. |
| Windows installer flow | **TESTED** in the documented environment. |
| macOS / Linux installer paths | Implemented, but **NOT TESTED LIVE** in the documented environment. |

For exact evidence and scope, see [docs/mcp_clients.md](docs/mcp_clients.md) and [docs/install.md](docs/install.md).

## Memory and retrieval notes

The memory subsystem provides eight categories, tenant-isolated access, version history, TTL handling and secret-pattern blocking.

The current default retrieval fallback is a deterministic lexical feature-hash method named lexical_hash_v1, **not a neural embedding model**. pgvector is an optional deployment capability and requires PostgreSQL with the pgvector extension provisioned. See [docs/development.md](docs/development.md) and [docs/configuration.md](docs/configuration.md).

## Security model

NEXUS TOOLX routes tool execution through a policy-enforcing execution boundary:

- Scoped authentication and role-based authorization.
- Tool trust state and approval gates.
- AST-based static checks and sandbox smoke tests.
- JSON Schema input/output validation.
- Isolated execution workspace, timeouts and resource monitoring.
- Tenant ownership checks and audit events.
- Controlled autonomy levels and emergency-stop controls.
- Secret-pattern filtering before ordinary memory writes.

Unauthorized reverse engineering, credential theft, license/authentication bypass and other prohibited activities are explicitly rejected and logged. External specialist providers are not bundled; users must supply and be authorized to use the relevant tools. Read [docs/security.md](docs/security.md).

## Design system

The README artwork uses a photo-free geometric identity based on the supplied project palette:

| Token | Hex | Usage |
|---|---|---|
| Obsidian | #080D1B | Main background |
| Deep Navy | #111C33 | Elevated surfaces |
| Quantum Cyan | #27D9FF | Primary active signal |
| Neural Violet | #8B6CFF | Secondary intelligence signal |
| Signal Mint | #36E6B0 | Verified / approved |
| Ice White | #F4F7FC | Primary text |
| Muted Blue | #91A3C2 | Secondary text |
| Warning Amber | #FFBE55 | Pending / caution |
| Danger Red | #FF5C75 | Blocked / revoked |

The supplied design archive contains additional logo variants, banners, 13-agent icons, registry cards, trust-state badges, animated flowchart artwork, static fallbacks, backgrounds and social-preview artwork. The committed README hero is original SVG illustration, not a personal photograph. See [assets/README.md](assets/README.md) for palette and motion rules.

## Documentation map

| Document | Contents |
|---|---|
| [Architecture](docs/architecture.md) | Nine layers, 30 engines and runtime integration. |
| [Security](docs/security.md) | Trust lifecycle and defense-in-depth controls. |
| [MCP clients](docs/mcp_clients.md) | MCP transports, client configuration, authentication and federation. |
| [Installation](docs/install.md) | Local installer, supported clients and CLI commands. |
| [Configuration](docs/configuration.md) | Environment variables, database and deployment. |
| [Development](docs/development.md) | Agents, tools, workflows, memory and test guidance. |
| [Third-party notices](THIRD_PARTY_NOTICES.md) | Upstream provenance and third-party license notices. |
| [License](LICENSE) | Public Attribution Non-Commercial License. |

## License

NEXUS TOOLX is distributed under the **NEXUS-TOOLX Public Attribution Non-Commercial License v1.0**. It is not an MIT or Apache-2.0 project license. Non-commercial permissions require attribution; commercial use requires separate prior written permission from the applicable rights holder. Third-party components remain subject to their own licenses.

Read [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before redistributing or integrating the project.

---

<p align="center"><strong>NEXUS TOOLX</strong><br><sub>AI • Engineering • Tool Intelligence • Security • Evolution</sub></p>
