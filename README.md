<p align="center">
  <img src="assets/readme-hero.svg" alt="NEXUS TOOLX — Universal AI Intelligence and Capability Infrastructure" width="100%">
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+"></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-SDK%20v2-27D9FF?style=for-the-badge" alt="MCP SDK v2"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://react.dev/"><img src="https://img.shields.io/badge/Dashboard-React%20%2B%20TypeScript-3178C6?style=for-the-badge&logo=react&logoColor=white" alt="React TypeScript"></a>
  <img src="https://img.shields.io/badge/Release-1.0.0--rc.1-8B6CFF?style=for-the-badge" alt="Release candidate 1.0.0">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Attribution%20%2B%20Non--Commercial-FFBE55?style=for-the-badge" alt="Attribution non-commercial license"></a>
</p>

<p align="center">
  <strong>CONNECT INTELLIGENCE. ORCHESTRATE CAPABILITIES. GOVERN EVERY TOOL.</strong><br>
  <sub>A modular control plane for MCP connectivity, AI orchestration, specialist profiles, tool intelligence and policy-governed execution.</sub>
</p>

<p align="center">
  <a href="#overview">Overview</a> · <a href="#capabilities">Capabilities</a> · <a href="#architecture">Architecture</a> · <a href="#visual-system">Visual system</a> · <a href="#quick-start">Quick start</a> · <a href="#security">Security</a> · <a href="#documentation">Documentation</a>
</p>

<p align="center">
  <img src="assets/showcase/social-preview.svg" alt="NEXUS TOOLX social preview gallery" width="84%">
</p>

---

## Overview

**NEXUS TOOLX** is a universal AI intelligence and capability infrastructure project. It connects AI clients and compatible agents to a governed tool ecosystem through a central MCP gateway, REST API, orchestration pipeline, persistent memory, multi-agent coordination, workflow composition and secure execution boundary.

The platform is designed to make tool use more structured and observable:

- **Discover** capabilities from a tenant-aware registry and connected MCP servers.
- **Plan** work through the cognitive orchestrator and bounded specialist profiles.
- **Govern** tool use with scoped permissions, trust states and approval gates.
- **Execute** through a central security boundary rather than bypassing controls.
- **Validate** results, retain audit evidence and update eligible memory records.

> **Research integrity:** NEXUS TOOLX is infrastructure for building and governing AI workflows. MCP connectivity, orchestration, memory or tool creation alone does not establish AGI, ASI or autonomous general intelligence. The specialist roster currently contains deterministic role profiles; it does not imply 13 separately hosted LLMs.

## Platform at a glance

| Area | Repository-backed capability |
|---|---|
| 🟦 Connectivity | Official MCP Python SDK v2 server with stdio and Streamable HTTP paths; FastAPI REST gateway |
| 🟪 Orchestration | Cognitive orchestrator, intent pipeline, model router and provider runtime |
| 🧠 Cognition | Reasoning, meta-reasoning, strategic planning, decision, research, synthesis and simulation engines |
| 🟩 Memory | Eight memory categories, tenant isolation, version history, TTL and secret-pattern filtering |
| 🧬 Multi-agent | 13 deterministic specialist profiles, bounded collaboration, critic and consensus support |
| 🟨 Tool intelligence | Discovery, AI-assisted tool factory, imports, MCP federation, composition and lifecycle controls |
| 🛡️ Security | RBAC, trust-state enforcement, AST checks, schema validation, sandboxing, audit and controlled autonomy |
| 📊 Operations | React + TypeScript dashboard, installer CLI, diagnostics, integration checks and registry benchmark |

## Capabilities

<table>
<tr>
<td width="50%" valign="top">

### 🟦 Universal connectivity
- MCP v2 server
- stdio and Streamable HTTP paths
- FastAPI REST gateway
- External MCP federation client
- Scoped API-key authentication
- Client configuration installer

</td>
<td width="50%" valign="top">

### 🟪 Intelligence orchestration
- Cognitive orchestrator
- Intent analysis and planning
- Model/provider routing
- Context intelligence
- Specialist selection
- Bounded task contracts

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🧠 Memory and knowledge
- Eight memory categories
- Tenant-isolated records
- Version history and TTL
- Secret-pattern filtering
- Knowledge graph support
- Deterministic lexical-hash fallback

</td>
<td width="50%" valign="top">

### 🧰 Tool ecosystem
- Native tool registry
- AI-assisted tool factory
- Imported/federated tool lifecycle
- DAG workflow composition
- Retries, parallel branches and cancellation
- Global / Temporary / Quarantine separation

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🛡️ Secure execution
- RBAC and scoped permissions
- Trust lifecycle checks
- AST static audit
- JSON Schema validation
- Isolated sandbox execution
- Timeout, memory and process monitoring

</td>
<td width="50%" valign="top">

### 📈 Engineering and operations
- Authorized reverse-engineering adapters
- Capability and performance assessment
- Verification and recovery intelligence
- Installer and diagnostics CLI
- Integration audit / health / test
- 10,500-record registry benchmark command

</td>
</tr>
</table>

## Architecture

NEXUS TOOLX is documented as a **nine-layer architecture with 30 intelligence engines**. This is a logical map of the repository architecture, not a claim that every engine is an independent model.

### 1. Nine-layer intelligence architecture

~~~mermaid
flowchart TB
    L1["01 · UNIVERSAL CONNECTIVITY<br/>MCP v2 · REST · Agent Gateway"] e1@--> L2["02 · INTELLIGENCE ORCHESTRATION<br/>Cognitive Orchestrator · Context · Model Router"]
    L2 e2@--> L3["03 · COGNITIVE SYSTEMS<br/>Reasoning · Planning · Decision · Research · Simulation"]
    L2 e3@--> L4["04 · MEMORY & KNOWLEDGE<br/>8 Memory Categories · Knowledge Graph"]
    L2 e4@--> L5["05 · MULTI-AGENT NETWORK<br/>13 Specialist Profiles · Collaboration · Critic"]
    L2 e5@--> L6["06 · TOOL INTELLIGENCE<br/>Discovery · Factory · Import · Federation · Composition"]
    L6 e6@--> L7["07 · ENGINEERING INTELLIGENCE<br/>Authorized Reverse Engineering"]
    L6 e7@--> L8["08 · SECURE EXECUTION<br/>RBAC · AST Audit · Sandbox · Audit Trail"]
    L8 e8@--> L9["09 · EVALUATION & EVOLUTION<br/>Verification · Performance · Recovery"]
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

    classDef connect fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef orchestration fill:#201B49,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef cognition fill:#202C49,stroke:#568BFF,stroke-width:2px,color:#F4F7FC
    classDef memory fill:#103C3B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    classDef tools fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef secure fill:#173C32,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    class L1 connect
    class L2 orchestration
    class L3,L5,L7 cognition
    class L4 memory
    class L6 tools
    class L8,L9 secure
~~~

### 2. Intelligence-engine distribution

The chart counts documented engine catalogue entries by architecture layer. Layers 7–9 are combined because the architecture document groups those layers together.

~~~mermaid
xychart-beta
    title "Documented intelligence engines by layer"
    x-axis ["L1","L2","L3","L4","L5","L6","L7–L9"]
    y-axis "Engine entries" 0 --> 8
    bar [1,3,7,2,3,6,8]
~~~

<sub>Layer counts: 1 + 3 + 7 + 2 + 3 + 6 + 8 = 30 documented engine entries. Source: <a href="docs/architecture.md">Architecture Map</a>.</sub>

~~~mermaid
pie showData
    title "30 documented engines · grouped by layer"
    "L1 · Connectivity" : 1
    "L2 · Orchestration" : 3
    "L3 · Cognition" : 7
    "L4 · Memory & Knowledge" : 2
    "L5 · Multi-Agent" : 3
    "L6 · Tool Intelligence" : 6
    "L7–L9 · Engineering, Security, Evaluation" : 8
~~~

### 3. Request-to-result execution flow

~~~mermaid
flowchart TD
    A["USER OBJECTIVE"] e1@--> B["INTENT ANALYSIS"]
    B e2@--> C["PLANNING & TASK CONTRACT"]
    C e3@--> D["SPECIALIST SELECTION"]
    D e4@--> E["CAPABILITY DISCOVERY"]
    E e5@--> F["TOOL SELECTION"]
    F e6@--> G{"PERMISSION ALLOWED?"}
    G e7@-->|Yes| H["SECURE EXECUTION ENGINE"]
    G e8@-.->|No| X["DENIED · SECURITY EVENT"]
    H e9@--> I["RESULT VALIDATION"]
    I e10@--> J["AUDIT + ELIGIBLE MEMORY UPDATE"]
    J e11@--> K["FINAL RESPONSE"]

    e1@{ animation: fast }
    e2@{ animation: slow }
    e3@{ animation: slow }
    e4@{ animation: fast }
    e5@{ animation: fast }
    e6@{ animation: slow }
    e7@{ animation: fast }
    e8@{ animate: false }
    e9@{ animation: fast }
    e10@{ animation: slow }
    e11@{ animation: fast }

    classDef start fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef thinking fill:#201B49,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef tool fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef success fill:#103C3B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    classDef denied fill:#3D1827,stroke:#FF5C75,stroke-width:2px,color:#F4F7FC
    class A,B start
    class C,D,E thinking
    class F,G tool
    class H,I,J,K success
    class X denied
    linkStyle 7 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
~~~

### 4. Multi-agent collaboration

~~~mermaid
flowchart LR
    R["REQUEST"] e1@--> O["CHIEF ORCHESTRATOR"]
    O e2@--> P["TASK DECOMPOSITION"]
    P e3@--> A["SPECIALIST PROFILES"]
    A e4@--> W["BOUNDED TASK CONTRACTS"]
    W e5@--> C["COLLABORATION"]
    C e6@--> K["CRITIC / CONSENSUS"]
    K e7@--> V["VERIFICATION"]
    V e8@--> S["SYNTHESIS"]

    e1@{ animation: fast }
    e2@{ animation: slow }
    e3@{ animation: fast }
    e4@{ animation: slow }
    e5@{ animation: slow }
    e6@{ animation: slow }
    e7@{ animation: fast }
    e8@{ animation: fast }

    classDef input fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef brain fill:#201B49,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef review fill:#3B2C17,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef result fill:#103C3B,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    class R input
    class O,P,A,W,C brain
    class K,V review
    class S result
~~~

### 5. Tool trust lifecycle

Imported and federated tools do not become executable merely because they were discovered. The documented lifecycle requires AST analysis, sandbox smoke testing, verification and operator/admin approval. Blocked paths stay static.

~~~mermaid
flowchart LR
    U["UNTRUSTED"] e1@--> A["ANALYZED<br/>AST STATIC AUDIT"]
    A e2@--> T["TESTED<br/>SANDBOX SMOKE TEST"]
    T e3@--> V["VERIFIED<br/>VERIFICATION SUITE"]
    V e4@--> P["APPROVED<br/>OPERATOR / ADMIN"]
    P e5@--> E["EXECUTABLE<br/>POLICY CHECKED"]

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

    classDef active fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef verified fill:#103C3B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    classDef pending fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef blocked fill:#3D1827,stroke:#FF5C75,stroke-width:2px,color:#F4F7FC
    class U,A,T active
    class V,P,E verified
    class Q pending
    class R blocked
    linkStyle 5,6,7,8,9,10 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
~~~

### 6. Global / Temporary / Quarantine registry routing

~~~mermaid
flowchart TD
    S["NEW TOOL SUBMISSION"] e1@--> I["IMPORT / FACTORY / FEDERATION"]
    I e2@--> U["UNTRUSTED CANDIDATE"]
    U e3@--> A["STATIC ANALYSIS"]
    A e4@--> T["SANDBOX TEST"]
    T e5@--> V["VERIFICATION"]
    V e6@--> G{"ALL REQUIRED CHECKS PASS?"}
    G e7@-->|Yes + approval| GL["GLOBAL REGISTRY"]
    G e8@-.->|Pending / paused| TMP["TEMPORARY REGISTRY"]
    G e9@-.->|Failed / suspicious| Q["QUARANTINE"]
    TMP e10@--> R["REVIEW / RESUME"]
    R e11@--> A
    Q e12@-.->|Remediation review| R

    e1@{ animation: fast }
    e2@{ animation: slow }
    e3@{ animation: slow }
    e4@{ animation: fast }
    e5@{ animation: fast }
    e6@{ animation: slow }
    e7@{ animation: fast }
    e8@{ animate: false }
    e9@{ animate: false }
    e10@{ animation: slow }
    e11@{ animation: slow }
    e12@{ animate: false }

    classDef source fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef review fill:#201B49,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef global fill:#103C3B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    classDef temporary fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef quarantine fill:#3D1827,stroke:#FF5C75,stroke-width:2px,color:#F4F7FC
    class S,I,U source
    class A,T,V,G,R review
    class GL global
    class TMP temporary
    class Q quarantine
    linkStyle 7,8,11 stroke:#FF5C75,stroke-width:2px,stroke-dasharray:5 5
~~~

The Global registry is not a shortcut around verification. Pending candidates are not presented as production-approved tools.

### 7. MCP connection and federation

~~~mermaid
flowchart LR
    C["MCP CLIENTS<br/>Claude · Cursor · VS Code · Custom"] e1@--> N["NEXUS MCP v2"]
    C2["REST CLIENTS"] e2@--> API["FASTAPI GATEWAY"]
    N e3@--> AUTH["AUTH · RBAC · TENANT CONTEXT"]
    API e4@--> AUTH
    AUTH e5@--> EX["SECURE EXECUTION"]
    FED["FEDERATION MANAGER"] e6@--> REM["REMOTE MCP SERVERS"]
    REM e7@--> FED
    FED e8@--> EX
    EX e9@--> AUD["AUDIT + RESULT"]

    e1@{ animation: fast }
    e2@{ animation: fast }
    e3@{ animation: slow }
    e4@{ animation: slow }
    e5@{ animation: fast }
    e6@{ animation: slow }
    e7@{ animation: slow }
    e8@{ animation: fast }
    e9@{ animation: fast }

    classDef client fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef gateway fill:#201B49,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef federation fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef safe fill:#103C3B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    class C,C2 client
    class N,API,AUTH gateway
    class FED,REM federation
    class EX,AUD safe
~~~

### 8. Workflow composition and controlled execution

~~~mermaid
flowchart TD
    I["WORKFLOW INPUT"] e1@--> A["STEP A"]
    I e2@--> B["STEP B"]
    A e3@--> C["STEP C"]
    B e4@--> C
    C e5@--> D{"APPROVAL REQUIRED?"}
    D e6@-->|No| E["SECURE STEP EXECUTION"]
    D e7@-->|Yes| H["PERSISTED APPROVAL REQUEST"]
    H e8@--> E
    E e9@--> V["RESULT VALIDATION"]
    V e10@--> F["WORKFLOW RESULT"]

    e1@{ animation: fast }
    e2@{ animation: fast }
    e3@{ animation: slow }
    e4@{ animation: slow }
    e5@{ animation: slow }
    e6@{ animation: fast }
    e7@{ animation: slow }
    e8@{ animation: fast }
    e9@{ animation: fast }
    e10@{ animation: fast }

    classDef input fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef steps fill:#201B49,stroke:#8B6CFF,stroke-width:2px,color:#F4F7FC
    classDef gate fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef execute fill:#173C32,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    class I input
    class A,B,C steps
    class D,H gate
    class E,V,F execute
~~~

The workflow engine documents topological execution, bounded parallel steps, conditional branches, retries, approval gates, timeout and cancellation. Scheduled execution is **not implemented**.

### 9. Memory and knowledge lifecycle

~~~mermaid
flowchart LR
    Q["REQUEST CONTEXT"] e1@--> P["TENANT + PERMISSION CHECK"]
    P e2@--> F["SECRET PATTERN FILTER"]
    F e3@--> W["ELIGIBLE MEMORY WRITE"]
    Q e4@--> R["LEXICAL RETRIEVAL"]
    R e5@--> C["CONTEXT AS DATA"]
    C e6@--> O["ORCHESTRATION"]
    W e7@--> H["VERSION / TTL / RETENTION"]

    e1@{ animation: fast }
    e2@{ animation: slow }
    e3@{ animation: fast }
    e4@{ animation: slow }
    e5@{ animation: fast }
    e6@{ animation: fast }
    e7@{ animation: slow }

    classDef input fill:#102C48,stroke:#27D9FF,stroke-width:2px,color:#F4F7FC
    classDef guard fill:#3B2C17,stroke:#FFBE55,stroke-width:2px,color:#F4F7FC
    classDef memory fill:#103C3B,stroke:#36E6B0,stroke-width:2px,color:#F4F7FC
    class Q input
    class P,F guard
    class W,R,C,O,H memory
~~~

**Memory implementation note:** the default fallback retrieval method is deterministic lexical feature hashing, called lexical_hash_v1, not a neural embedding model. pgvector support requires PostgreSQL with the extension provisioned.

## Specialist profile network

The repository defines 13 deterministic specialist profiles. These are focused task-analysis and collaboration roles, not independently hosted LLM instances.

| Specialist | Core responsibility | Signal |
|---|---|---|
| Chief Orchestrator | Decomposition, delegation, budget and synthesis | 🟦 COORDINATE |
| Research Agent | Sources, citations and credibility | 🔎 RESEARCH |
| Scientist Agent | Hypotheses, experiments and statistics | 🧪 SCIENCE |
| Engineering Agent | Architecture and reliability | ⚙️ ENGINEERING |
| Coding Agent | Code generation, debugging and refactoring | 💻 CODING |
| Security Agent | Threat model, authorization and sandboxing | 🛡️ SECURITY |
| Data Agent | Schemas, pipelines and data quality | 🗃️ DATA |
| Strategy Agent | Trade-offs, risk and roadmap | 🟪 STRATEGY |
| Critic Agent | Assumptions, gaps and contradictions | 🟠 CRITIC |
| Verification Agent | Evidence, schemas and assertions | ✅ VERIFY |
| Simulation Agent | Scenarios and failure forecasting | 🔮 SIMULATION |
| Memory Agent | Consolidation, deduplication and provenance | 🧠 MEMORY |
| Tool Architect Agent | Tool contracts and MCP composition | 🔧 TOOL DESIGN |

<p align="center">
  <img src="assets/showcase/brand-and-agents.gallery.svg" alt="Brand variants and all supplied specialist icon previews" width="46%">
</p>

## Visual system and supplied assets

The README uses a photo-free visual identity built from the supplied archive. Three preview galleries embed compact previews of **all 105 supplied visual artwork variants**: logos and brand treatments, the specialist icon set, banners and dividers, backgrounds, architecture and trust diagrams, registry cards, security states and social-preview artwork.

<p align="center">
  <img src="assets/showcase/architecture-and-ui.gallery.svg" alt="Architecture flowcharts, UI art, backgrounds and section banner gallery" width="75%">
</p>
<p align="center">
  <img src="assets/showcase/registry-and-security.gallery.svg" alt="Global, Temporary, Quarantine registry and security-state artwork gallery" width="75%">
</p>

### Colour tokens

| Token | Hex | Intended use |
|---|---|---|
| ⬛ Obsidian | #080D1B | Core backgrounds |
| 🟦 Deep Navy | #111C33 | Elevated panels |
| 🟦 Quantum Cyan | #27D9FF | Active route / primary signal |
| 🟪 Neural Violet | #8B6CFF | Intelligence / orchestration |
| 🟩 Signal Mint | #36E6B0 | VERIFIED / APPROVED only |
| ⬜ Ice White | #F4F7FC | Primary text |
| 🩶 Muted Blue | #91A3C2 | Secondary text / grid |
| 🟨 Warning Amber | #FFBE55 | Pending / caution |
| 🟥 Danger Red | #FF5C75 | Blocked / rejected / revoked |

### Animation and status semantics

- **Active routes:** animated cyan or violet.
- **Verified and approved:** mint status; approval still requires the documented gate.
- **Pending:** amber; pending is not the same as verified.
- **Blocked, denied, quarantined, rejected or revoked:** static dashed red path, never animated as a success flow.
- Respect reduced-motion preferences for decorative artwork.
- Do not use mint for untrusted or quarantined states.

## Security and trust boundaries

Tool execution is designed to pass through the Secure Execution Engine. Documented controls include:

- Argon2id password hashing.
- Signed JWTs and scoped HMAC-SHA256 API keys.
- Fernet encryption for external MCP credentials.
- Tenant ownership checks and scoped RBAC authorization.
- AST import/call/dunder allowlist checks.
- Minimal environment, isolated temporary work directory and hard timeout.
- psutil memory monitoring and process-tree termination.
- JSON Schema validation and persistent audit records.
- Secret-pattern screening before ordinary memory writes.
- Controlled autonomy levels L0–L5, approval gates and emergency stop.
- Rejection and logging of prohibited actions such as credential theft and license/authentication bypass.

For multi-tenant production, review the security guide and deployment configuration rather than assuming a local sandbox alone is a complete isolation boundary.

## Quick start

### Requirements

| Component | Requirement | Notes |
|---|---|---|
| Python | 3.12 or newer | Required runtime |
| Node.js | 18 or newer | Needed only for dashboard/npm launcher tasks |
| Operating system | Windows, macOS, Linux | Windows installer path tested; macOS/Linux paths not live-tested in current guide |
| Docker / WSL | Not required | Not used by the local CLI/MCP path |
| Local AI model | Not required | NEXUS does not download one automatically |

### 1 · Clone the repository

~~~bash
git clone https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX.git
cd NEXUS-TOOLX
~~~

### 2 · Create a virtual environment and install dependencies

**Windows PowerShell**

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
~~~

**macOS / Linux**

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
~~~

Before shared or production use, set strong unique JWT and encryption secrets, review environment values and configure a suitable database. Never commit a real .env file, API key, password or private credential.

### 3 · Initialize the database

~~~bash
python main.py init-db
~~~

### 4 · Start the API gateway

~~~bash
python main.py api
~~~

### 5 · Start the MCP server

Run in a separate terminal:

~~~bash
python main.py mcp --transport stdio
~~~

Or start the Streamable HTTP transport path:

~~~bash
python main.py mcp --transport streamable-http
~~~

See [MCP Client Configuration](docs/mcp_clients.md) for transport setup, authentication and client-specific configuration.

### 6 · Start the dashboard

~~~bash
cd dashboard
npm install
npm run dev
~~~

For a production frontend build:

~~~bash
npm run build
~~~

### Windows setup helper

~~~powershell
.\scripts\setup.ps1
~~~

The helper creates the Python environment, prepares .env, initializes the database and installs/builds the dashboard.

## CLI operations

Run **python main.py --help** to see all available commands.

| Command | Purpose |
|---|---|
| **python main.py api** | Start the FastAPI gateway and dashboard host |
| **python main.py mcp --transport stdio** | Start MCP v2 over stdio |
| **python main.py mcp --transport streamable-http** | Start the Streamable HTTP path |
| **python main.py worker** | Run the background worker loop |
| **python main.py init-db** | Initialize schema and seed verified native tools/providers |
| **python main.py setup --dry-run** | Preview installer changes without applying them |
| **python main.py status** | Inspect installer/client connection status |
| **python main.py doctor** | Run local diagnostics |
| **python main.py integration-audit** | Run architecture consistency checks |
| **python main.py integration-health** | Summarize integration health |
| **python main.py integration-test** | Run integration test workflow |
| **python main.py benchmark --count 10500** | Run the registry metadata scale benchmark |

Run the backend tests from the repository root:

~~~bash
python -m pytest -v
~~~

For dashboard build and lint commands, see [docs/development.md](docs/development.md).

## Compatibility and verification status

Implementation status is not the same as a live-tested integration. This table follows the repository's MCP and installer documentation.

| Integration | Documented status |
|---|---|
| NEXUS MCP server with official SDK client over stdio | 🟩 **VERIFIED** end-to-end in repository tests |
| NEXUS federation client over stdio | 🟩 **VERIFIED** in SDK lifecycle tests |
| NEXUS MCP Streamable HTTP | 🟨 **IMPLEMENTED · NOT TESTED LIVE** |
| Federation over Streamable HTTP | 🟨 **IMPLEMENTED · NOT TESTED LIVE** |
| Claude Desktop / Cursor / VS Code | 🟪 **CONFIGURATION-ONLY**; actual desktop/editor apps not run |
| Windows installer flow | Tested in documented environment |
| macOS / Linux installer paths | Implemented; not live-tested in documented environment |
| npm registry package | **NOT PUBLISHED**; use Python CLI or an authorized local tarball |

See [docs/mcp_clients.md](docs/mcp_clients.md) and [docs/install.md](docs/install.md) for evidence and exact boundaries.

## Memory and retrieval notes

- Eight memory categories with tenant isolation.
- Version history, TTL and delete/retention controls.
- Secret-pattern blocking before ordinary memory writes.
- Retrieved memory is treated as contextual data, not privileged instructions.
- Default retrieval fallback is deterministic lexical feature hashing, called lexical_hash_v1.
- pgvector is optional and requires PostgreSQL plus the pgvector extension to be provisioned.

The current default is **not a neural embedding model**. See [docs/development.md](docs/development.md).

## Build and quality workflow

The CI workflow documents these stages:

~~~mermaid
flowchart TD
    P["PUSH / PULL REQUEST"] e1@--> L["RUFF LINT"]
    L e2@--> T["PYTEST SUITE"]
    T e3@--> M["MIGRATION CYCLE"]
    M e4@--> I["INTEGRATION AUDIT + TEST"]
    I e5@--> B["10,500 RECORD BENCHMARK"]
    P e6@--> D["DASHBOARD TYPECHECK + BUILD"]
    D e7@--> DL["DASHBOARD LINT"]
    B e8@--> C["CONTAINER BUILD + READINESS"]
    DL e9@--> C
    C e10@--> R["CI RESULT"]

    e1@{ animation: fast }
    e2@{ animation: slow }
    e3@{ animation: slow }
    e4@{ animation: fast }
    e5@{ animation: fast }
    e6@{ animation: slow }
    e7@{ animation: slow }
    e8@{ animation: fast }
    e9@{ animation: fast }
    e10@{ animation: fast }

    classDef trigger fill:#102C48,stroke:#27D9FF,color:#F4F7FC,stroke-width:2px
    classDef backend fill:#201B49,stroke:#8B6CFF,color:#F4F7FC,stroke-width:2px
    classDef frontend fill:#3B2C17,stroke:#FFBE55,color:#F4F7FC,stroke-width:2px
    classDef final fill:#103C3B,stroke:#36E6B0,color:#F4F7FC,stroke-width:2px
    class P trigger
    class L,T,M,I,B backend
    class D,DL frontend
    class C,R final
~~~

This is a map of the configured workflow, not a statement that the current commit's CI has passed. Check the [Actions tab](https://github.com/shajeduzzamanenan992008inc/NEXUS-TOOLX/actions) for the actual run state.

## Documentation

| Guide | What it covers |
|---|---|
| [Architecture Map](docs/architecture.md) | Nine architectural layers, 30 engines and runtime integration |
| [Security & Trust Lifecycle](docs/security.md) | Trust states, sandbox and defense-in-depth controls |
| [MCP Clients](docs/mcp_clients.md) | MCP transports, configuration, authentication and federation |
| [Installer & Cloud Connection](docs/install.md) | Local client setup, status, doctor, connect and uninstall |
| [Configuration & Deployment](docs/configuration.md) | Environment variables, databases, deployment and runtime settings |
| [Developer Guide](docs/development.md) | Specialist profiles, tool factory, workflows, memory and tests |
| [Third-party Notices](THIRD_PARTY_NOTICES.md) | Third-party provenance and license notices |
| [Changelog](CHANGELOG.md) | Release and change history |
| [License](LICENSE) | Project permissions and commercial-use restrictions |

## Project asset map

The supplied design archive contains 105 visual artwork variants, represented in the committed README galleries:

| Gallery | Previewed visual families |
|---|---|
| [Brand and Agents](assets/showcase/brand-and-agents.gallery.svg) | Brand/logo variants, roster identity and all 13 specialist icon families |
| [Architecture and UI](assets/showcase/architecture-and-ui.gallery.svg) | Animated logo signal, backgrounds, six section banners, dividers, docs header and architecture/trust diagrams with static fallbacks |
| [Registry and Security](assets/showcase/registry-and-security.gallery.svg) | Global, Temporary and Quarantine cards plus trust, verification, pending, rejected, revoked and related security states |
| [Social Preview](assets/showcase/social-preview.svg) | Supplied social preview variants |
| [README Hero](assets/readme-hero.svg) | Original photo-free geometric title artwork |
| [Asset Guide](assets/README.md) | Palette, motion and usage rules |

**Asset note:** the gallery SVGs embed compact thumbnail previews of the supplied artwork. They are visual catalogues for the README, not a replacement for the original full-resolution source files from the uploaded ZIP. No personal photograph is used.

## License

NEXUS TOOLX is distributed under the **NEXUS-TOOLX Public Attribution Non-Commercial License v1.0**.

- Non-commercial use is permitted only under the conditions in the project license.
- Clear attribution to the original project and author is required.
- Commercial use requires separate prior written permission from the applicable rights holder.
- Third-party components, fonts, icons and artwork remain subject to their own licenses.

This is **not** an MIT or Apache-2.0 licensed project. Read [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before reuse or redistribution.

---

<p align="center">
  <strong>NEXUS TOOLX</strong><br>
  <sub>AI · ENGINEERING · TOOL INTELLIGENCE · SECURITY · EVOLUTION</sub><br><br>
  <sub>Connect intelligence. Govern capabilities. Verify every execution.</sub>
</p>
