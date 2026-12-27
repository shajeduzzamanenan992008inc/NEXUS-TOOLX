# NEXUS TOOLX

**Universal AI Intelligence & Capability Infrastructure**  
*Discover. Think. Create. Collaborate. Execute. Evolve.*

> **Research Integrity Note:** NEXUS TOOLX provides measurable capability amplification, orchestration, memory, tool governance, and secure execution infrastructure for AI models and MCP-compatible agents. It does **not** claim that MCP infrastructure alone creates Artificial Superintelligence.

## Architecture Overview

```mermaid
flowchart TD
    Clients["AI Agents (ChatGPT, Claude, Gemini, Local, Custom)"] --> L1["L1: Universal Connectivity (MCP v2, FastAPI, Auth, RBAC)"]
    L1 --> L2["L2: Intelligence Orchestration (Cognitive Orchestrator, Model Router, Context)"]
    L2 --> L3["L3: Cognitive Support (Reasoning, Meta-Reasoning, Planning, Decision, Research, Simulation)"]
    L2 --> L4["L4: Memory & Knowledge (8-Category Memory, pgvector, Knowledge Graph)"]
    L2 --> L5["L5: Multi-Agent Network (13 Specialists, Collaboration, Consensus/Critic)"]
    L2 --> L6["L6: Tool Intelligence (3-Level Registry, Factory, Import, Federation, Composition)"]
    L2 --> L7["L7: Engineering Intelligence (AST Analysis, Authorized Reverse Engineering)"]
    L6 --> L8["L8: Secure Execution (AST Static Audit, Subprocess Sandbox, Autonomy L0-L5, Audit)"]
    L5 --> L9["L9: Evaluation & Controlled Self-Improvement (Verification, Metrics, Approval Rollouts)"]
```

## Quick Start

### 1. Backend & MCP Server (Python 3.12+)
```powershell
.\scripts\setup.ps1
.\.venv\Scripts\python.exe main.py api
```
Run the official MCP Python SDK v2 server (`stdio` or `streamable-http`):
```powershell
.\.venv\Scripts\python.exe main.py mcp --transport stdio
```
Run the background worker:
```powershell
.\.venv\Scripts\python.exe main.py worker
```

### 2. React + TypeScript Dashboard
```bash
cd dashboard
npm install
npm run dev
```
Production builds (`npm run build`) are served automatically by FastAPI from `dashboard/dist/`.

### 3. Tests & Scale Benchmark
```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe main.py benchmark --count 10500
```

### 4. Lightweight Installer CLI (local bridge + agent setup)
```powershell
.\.venv\Scripts\python.exe main.py setup --dry-run
.\.venv\Scripts\python.exe main.py setup
.\.venv\Scripts\python.exe main.py status
.\.venv\Scripts\python.exe main.py doctor
```
Commands: `setup`, `status`, `connect`, `disconnect`, `doctor`, `update`,
`uninstall`, `bridge`. The `npx nexus-toolx setup` npm launcher is in
`npm/nexus-toolx/`; it is not published to the npm registry yet. See
[Lightweight Installer & Cloud Connection](docs/install.md) for details.

## Documentation
- [Architecture Map](docs/architecture.md)
- [Security & Trust Lifecycle](docs/security.md)
- [MCP Client Configuration & Compatibility](docs/mcp_clients.md)
- [Lightweight Installer & Cloud Connection](docs/install.md)
- [Configuration, Database & Deployment](docs/configuration.md)
- [Developer Guide (Agents, Tools, Workflows, Tests)](docs/development.md)
- [API Reference](docs/api.md)
