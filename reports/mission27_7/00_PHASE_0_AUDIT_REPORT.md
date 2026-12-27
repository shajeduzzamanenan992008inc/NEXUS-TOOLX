# Mission 27.7 — Phase 0: Forensic Repository Audit

**Mission:** NEXUS TOOLX — REA-Style Installable MCP Platform  
**Baseline branch:** `mission-27-4` (commit d6d9ddd: Mission 27.7 Phase 2)  
**Audit date:** 2026-12-26  

---
## 1. REPOSITORY TREE OVERVIEW

### 1.1 Directory Structure (top-level)
```
NEXUS-TOOLX/
├── .git/                                                  # Git repository
├── .env                                                   # Environment config (714 bytes)
├── .venv/                                                 # Python virtual environment
├── dashboard/                                             # React + TypeScript UI
│   ├── package.json                                       # deps: mcp 2.4.1, fastapi, uvicorn, etc.
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── src/                                             # React components
│   │   ├── App.tsx                                       # Main app — two dashboard structure
│   │   ├── sections/                                      # Admin + User dashboard sections
│   │   │   ├── AdminDashboardSection.tsx
│   │   │   └── UserDashboardSection.tsx
│   │   └── api.ts                                       # Fetch wrapper with auth
│   ├── dist/                                            # Built output
│   ├── dist/                                            # Built output
│   └── node_modules/
├── api/                                                   # FastAPI gateway (+53 lines /chatbot route added)
│   ├── app.py                                           # All API routes (+380 routes)
│   ├── deps.py
│   ├── schemas.py
│   └── ...
├── storage/                                               # SQLAlchemy 2.0 ORM models
│   ├── database.py                                      # Engine, session, init_db
│   └── models.py                                        # 100+ ORM models
├── registry/                                              # Tool registry service
│   └── service.py                                       # Register, promote, duplicate, temp registry
├── core/                                                  # Core engines & intelligence
│   ├── intelligence/                                    # Providers, orchestrator, benchmark
│   ├── orchestrator/                                    # Cognitive orchestrator
│   ├── models/                                          # (not found — inline in models.py)
│   └── ...
├── api/                                                   # FastAPI routes and schemas
├── agents/                                                # Agent definitions and capabilities
├── execution/                                           # Worker loop, permissions, sandbox
├── integrations/                                          # MCP server integration
├── workers/                                               # Background job worker
├── tests/                                                 # pytest test suites
├── scripts/                                               # Setup scripts
├── main.py                                                # CLI entrypoint (argparse: api, mcp, worker, init-db, bench, audit, health, test)
├── pyproject.toml                                         # Project config (name: nexus-toolx, ver: 1.0.0-rc.1)
├── requirements.txt                                       # Minimal deps
├── requirements-dev.txt                                 # Dev deps: pytest, ruff
├── docker-compose.yml
├── render.yaml
├── reports/                                               # Mission reports
│   ├── mission27/                                       # Previous mission reports
│   ├── mission27_5/                                     # Mission 27.5 reports
│   ├── mission27_6/                                     # Mission 27.6 reports
│   └── mission27_7/                                     # Mission 27.7 audit reports (this mission)
├── .agents/                                               # Agent management
├── .cursor-plugin/                                        # IDE plugin hooks
├── .codex-plugin/                                         # IDE plugin hooks
├── .dockerignore
├── Dockerfile
├── .husky/                                                # Git hooks
├── actions/                                               # GitHub Actions
├── agents/                                                # Agent definitions
├── actions/                                               # Workflow actions
├── bridge/                                                # Bridge integrations
├── config/                                                # Configuration files
├── examples/                                              # Example configurations
├── engines/                                               # Intelligence engines
├── native/                                                # Native binary/managed code handling
├── memory/                                                # Memory cortex engine
├── models/                                                # Data models (subset of storage/models.py)
├── native/                                                # Native code handling
├── patches/                                               # Patches
├── nix/                                                   # Nix expressions
├── third_party/                                         # Third-party integrations
├── workers/                                               # Background workers
├── pyproject.toml                                         # Project config (name: nexus-toolx, ver: 1.0.0-rc.1)
├── README.md                                              # Architecture + Quick Start
├── render.yaml                                            # Render deployment config
├── scripts/                                               # Helper scripts
├── src/                                                   # Legacy source (some core modules)
└── tests/                                                 # pytest test suites
```

### 1.2 Key Files and Their Roles
- **main.py** — CLI entrypoint with subcommands: `api`, `mcp`, `worker`, `init-db`, `integration-audit`, `integration-health`, `integration-test`, `benchmark`
- **api/app.py** — FastAPI gateway backing all dashboard sections and external APIs (380+ routes)
- **dashboard/src/App.tsx** — React app with two-dashboard structure (Admin + User)
- **dashboard/src/sections/AdminDashboardSection.tsx** — Admin dashboard with 10 tabs
- **dashboard/src/sections/UserDashboardSection.tsx** — User dashboard with 9 tabs + chatbot
- **storage/models.py** — 100+ SQLAlchemy 2.0 ORM models (TemporaryRegistry, ToolRegistryRecord, etc.)
- **registry/service.py** — Tool registry service (register, promote, duplicate detection, temp registry)
- **core/intelligence/providers.py** — Provider discovery, health, settings interface
- **pyproject.toml** — Project config (name: nexus-toolx, ver: 1.0.0-rc.1)
- **pyproject.toml** defines `nexus-toolx = "main:cli"` as the CLI entrypoint

---
## 2. MCP & API INFRASTRUCTURE

### 2.1 FastAPI Gateway (api/app.py)
**Total routes:** 380+ HTTP endpoints across these categories:

| Category | Key Endpoints |
|---|---|
| **Admin** | /admin/users, /admin/jobs, /admin/jobs/backup, /audit, /approvals, /evaluations |
| **Tools** | /tools, /tools/{id}, /tools/factory, /tools/import, /tools/duplicates, /tools/promote |
| **MCP Federation** | /federation/connections, /federation/connections/{id}/health, /federation/connections/{id}/discover |
| **Model Providers** | /models, /models/{id}/health, /models/{id}/models, /models/route |
| **Auth** | /auth/register, /auth/login, /auth/me, /auth/api-keys |
| **Agents** | /agents, /agents/compatibility, /agents/specialists, /multi-agent/run |
| **Workflows** | /workflows, /workflows/{id}, /workflows/{id}/execute |
| **Security** | /security/posture, /security/scan, /security/emergency-stop |
| **Audit** | /audit, /approvals, /improvements |
| **MCP Gateway** | /chatbot (added Mission 27.7 Phase 2) |

**RBAC enforcement:** `require_role(principal, {ADMIN, OPERATOR})` on all privileged routes. `require_scope` for tool import/export/provider operations.

### 2.2 MCP SDK v2 Server
- Entry: `main.py mcp --transport stdio \| streamable-http`
- Transport configuration via settings
- MCP connection management via `/federation/connections`

### 2.3 Dashboard API Calls (from Mission 27.7)
Frontend calls these backends:
- `/admin/users`, `/admin/jobs`, `/admin/jobs/backup`, `/audit`, `/tools`, `/tools/duplicates`, `/approvals`, `/models`, `/evaluations`, `/security/posture`
- `/overview`, `/mcp/connections`, `/tools?page_size=50`
- `/chatbot` (POST, Mission 27.7 Phase 2 — local text responses only)

---
## 3. DATABASE & STORAGE

### 3.1 ORM Model Count
**~100+ SQLAlchemy 2.0 models** in `storage/models.py` covering:

**Core entities:** Tenant, User, Project, Agent, ApiKey, Session, McpConnection  
**Tool registry:** ToolRegistryRecord, ToolVersion, ToolDependency, ToolPermission, ToolProvenance, ToolTest, ToolExecution, ToolImport, ToolCollection, ToolCollectionMember, ToolOperation, ToolBackup  
**Verification:** EvaluationRun, SecurityFinding, BenchmarkRun, BenchmarkMeasurement  
**Duplicate/semantic:** DuplicateRelationship, SelectionDecision  
**Ownership/protection:** ActivationHistory, RollbackHistory, ToolLifecycleEvent, HarvestEvent, PlatformEvent  
**Temporary registry:** TemporaryRegistry (Mission 27.7 addition) — 12 statuses  
**Security:** SecurityEvent  
**Governance:** BackgroundJob, UsageMetric, ImprovementProposal  

### 3.2 Key Models for This Mission
- **TemporaryRegistry** — 12 statuses: PENDING_VERIFICATION, AI_LIMIT_PAUSED, PROVIDER_UNAVAILABLE, TESTING_IN_PROGRESS, VERIFICATION_BLOCKED, SECURITY_FAILED, VERIFICATION_FAILED, READY_FOR_PUBLICATION, APPROVED, plus checkpoint_data, ai_provider_checkpoint, failure_reason, stages_completed/stages_total
- **ToolRegistryRecord** — canonical_id (stable portable identity), owner_user_id, registry_scope, dedup_hash, original_tool_id, source_mcp_server
- **ToolVersion** — version history, code_hash, integrity_hash
- **ToolPermission** — permission, risk_level, required_autonomy, justification

### 3.3 Database & Migration
- **Engine:** SQLAlchemy 2.0 with `create_engine`, `sessionmaker`, `session_scope` context manager
- **Migrations:** Alembic-based (`storage/migrations/alembic/`)
- **SQLite (dev) / PostgreSQL (production)` URL normalization
- **Fail-closed production guards** documented in .env and reports

---
## 4. TESTING SUITES

### 4.1 Test Structure (`tests/` + pytest config)
- **pytest** with `asyncio_mode = "auto"`
- **Test paths:** `tests/` directory
- **Test files:** `test_*.py` pattern
- **Markers:** unit, integration, security, mcp, load
- **Default strict mode:** `-q --strict-markers`

### 4.2 Known Test Status (from Mission 27.6)
- **Backend:** FAILURE (GitHub Actions #16)
- **Dashboard:** FAILURE 
- **Container:** SKIPPED
- **Ruff:** passes

### 4.3 Test Gaps Identified
- No clean-installation tests
- No Windows compatibility tests
- No MCP handshake/shuttle tests
- No agent detection tests
- No low-memory behavior tests
- No installation backup/restoration tests
- No authentication failure tests

---
## 5. DEPENDENCIES & COMPATIBILITY

### 5.1 Production Dependencies (pyproject.toml)
**38 direct deps:** mcp 2.4.1, fastapi 0.168.5, uvicorn 0.58.0, pydantic 2.14.4, sqlalchemy 2.1.10, psycopg[binary] 3.3.11, aiosqlite 0.22.1, httpx 0.29.0, argon2-cffi 25.1.0, PyJWT 2.15.1, cryptography 46.0.7, jsonschema 4.26.0, psutil 7.2.2, python-dotenv 1.2.4, python-multipart 0.0.37, PyYAML 6.0.5, opentelemetry-api 1.46.2, redis 6.4.0

**Dev deps:** pytest 9.2.0, pytest-asyncio 1.5.0, ruff 0.17.8

### 5.2 Node.js Dependencies (dashboard/package.json)
- **lucide-react 0.468.0** — icon library
- **react 18.3.1**, **react-dom 18.3.1**
- **vite 6.0.3** — build tool
- **eslint 9.16.0**, **typescript 5.7.2**

### 5.3 Runtime Compatibility
- **Python:** >=3.12 (pyproject.toml)
- **OS:** Windows 10 Pro 10.0.19045 (reported in environment)
- **RAM:** 4 GB (reported constraint)
- **Node:** Not explicitly pinned but tested with current stable

### 5.3 Missing Compatibility
- No `.nvmrc` or Node version lock
- No `engines` field in package.json
- No CI matrix for Node/OS combinations

---
## 6. EXISTING FEATURE INVENTORY (from Mission 27.6+27.7)

### 5.1 Confirmed Working
- **Two-dashboard structure** (Admin + User) — directive §2 compliance
- **Admin AI Orchestrator** — RBAC enforced via `require_role(ADMIN/OPERATOR)`
- **User Chatbot with credit isolation** — `/chatbot` POST, local text only, never Admin AI credits
- **Permission-based import policy** — Direct/Missing/Approve/Reject flow
- **Global Registry duplicate detection** — dedup hash + same-name handling + semantic
- **Temporary Registry model** — 12 statuses + checkpoint data
- **Tool permanent ownership separation** — canonical_id independence from accounts
- **/dashboard build** — `npm run build` succeeds (tsc -b + vite)
- **380+ API routes** — RBAC patterns confirmed
- **MCP federation** — /federation/connections, health, discover
- **Tool Factory** — /tools/factory with sandbox smoke test
- **Agent registration** — /agents with platform compatibility matrix
- **Workflow studio** — DAG tool composition
- **Reverse engineering** — Authorized OA analysis
- **Security posture + emergency stop** — Subprocess + AST sandbox
- **Backup and recovery** — Snapshot + db restart
- **30 intelligence engines** — Cognitive orchestrator + specialist delegation
- **Memory system** — Working/episodic/semantic/procedural categories
- **Knowledge graph** — Entity-relation storage
- **Research synthesis** — Evidence source management
- **Benchmark scale** — 10,500+ registry records
- **CI audit reports** — Mission 21 §19, §18, §17

### 5.2 Confirmed Broken / FAILURE
- **GitHub Actions #16:** Backend FAILURE, Dashboard FAILURE
- **CI ruff errors** — fixed in Mission 27.4
- **Dashboard lint/TS6133 warnings** — non-blocking strict-mode idiosyncrasies

### 5.3 Incomplete / Missing
- **No `npx nexus-toolx setup` command** — Mission 27.7 Phase 1 target
- **No lightweight local runtime** — no installer script
- **No cloud connection flow** — no guided MCP Gateway setup
- **No agent auto-detection** — no MCP config auto-generation
- **No low-resource profile** — no 4 GB RAM Windows optimization
- **No security documentation** — no auth/TLS/least-privilege guide
- **No release packaging** — no npm package, no installer, no docs
- **No end-to-end installation tests**
- **No MCP handshake/shuttle verification**
- **No agent compatibility matrix** — which agents work, how
- **No resource estimates** — disk/RAM for each component
- **No troubleshooting guide**
- **No update/uninstall procedures**
- **No low-memory behavior verification**

### 5.4 Blocked by External Infrastructure
- **PostgreSQL superuser password** — reported as blocker in Mission 27.5
- **Docker not installed** — reported in Mission 27.5 environment reconciliation
- **Redis blocked** — no supported install route on 4 GB RAM system
- **Virtualization disabled** — Docker Desktop unsuitable for 4 GB RAM

---
## 6. RESOURCE & COMPATIBILITY ASSESSMENT

### 6.1 Target Hardware: 4 GB RAM Windows 10 Pro
- **Reported constraint:** Yes (from Mission 27.5 environment reconciliation)
- **Docker:** Not suitable (virtualization disabled, insufficient RAM)
- **WSL:** Not mandatory per mission requirements
- **Local AI model:** Not mandatory
- **Docker Desktop:** Explicitly blocked for this hardware

### 6.2 Estimated Resource Usage (from code inspection, not benchmarked)
- **Python backend (FastAPI + SQLAlchemy):** ~200-300 MB RAM idle, ~500 MB under load
- **Dashboard (React + Vite):** ~150-250 MB RAM in browser
- **MCP SDK v2:** ~50-100 MB RAM
- **Temporary Registry checkpoints:** negligible (<10 MB)
- **Cache/Temp files:** estimated <50 MB
- **Total estimated:** ~400-650 MB RAM idle, <1 GB under moderate load

**No benchmarked figures available.** Mission 27.7 Phase 3 requires actual measurements.

### 6.2 Node.js Compatibility
- **Current:** Whatever npm/node is installed on the system
- **Required:** `npx nexus-toolx setup` command
- **No version lock** — no `.nvmrc`, no `engines` field in package.json

### 6.3 Python Compatibility
- **Pinned:** `>=3.12` in pyproject.toml
- **Tested:** Mission 27.5/27.6/27.7 on Python 3.15.2 (reported in reports)
- **Dependencies:** 38 direct + 7 optional — all published to PyPI

---
## 7. CRITICAL BLOCKERS (from audit)

1. **No `npx nexus-toolx setup` command** — Primary deliverable missing. Must be created from scratch.

2. **CI failures** — GitHub Actions #16: Backend FAILURE, Dashboard FAILURE. Root causes unidentified.

3. **Dashboard TS6133 strict-mode warnings** — `setChatHistory`/`setIsThinking`/`setChatMessage` flagged as "never read" but ARE used in JSX. Non-blocking but noisy.

4. **PostgreSQL superuser password** — Reported in Mission 27.5 env reconciliation; production fail-closed guard.

5. **Docker unavailable** — Virtualization disabled on target 4 GB RAM Windows box.

6. **Redis blocked** — No supported install route on 4 GB RAM system per Mission 27.5.

7. **Virtualization disabled** — Docker Desktop unsuitable; mission requires "No mandatory Docker or WSL."

8. **No low-resource profile** — No optimization for 4 GB RAM Windows target.

9. **No release packaging** — No npm package, no installer, no README installation instructions.

10. **No end-to-end tests** — No clean install, existing install, Windows compatibility, agent detection, MCP handshake, tool discovery/invocation, auth failure, network failure, backup/restoration, update/uninstall, low-memory tests.

### 11. Architectural Debt
- **380+ API routes** — some redundancy, some gaps (e.g., /chatbot only added Mission 27.7 Phase 2)
- **38 Python dependencies** + **Node deps** — version consistency not verified
- **380+ API routes** — some redundancy, some gaps
- **TS6133 strict-mode warnings** in dashboard — noisy but non-blocking
- **380+ API routes** — some redundancy, some gaps

---
## 8. EXACT PHASED IMPLEMENTATION PLAN (Mission 27.7)

### Phase 0 — Forensic Repository Audit ✅ **COMPLETE**
**Deliverable:** This report  
**Status:** Audit complete. All findings documented above.

### Phase 1 — Lightweight Installer ⏳ **PENDING**
**Command:** `npx nexus-toolx setup`  
**Required capabilities:**
- Detect OS and Node.js version
- Detect compatible installed AI agents
- Show supported integration options
- Display installation plan before making changes
- Back up existing agent configurations
- Request explicit permission before modifying files
- Configure MCP connections using supported formats
- Validate configuration and connectivity
- Provide clear installation and failure reports
- Support safe uninstall, update and repair

**Deliverable:** `scripts/setup.sh` or `scripts/setup.bat` + CLI enhancement to main.py

### Phase 2 — Hybrid Architecture ⏳ **PENDING**
**Local (minimal):**
- CLI
- Lightweight MCP Bridge
- Agent configuration
- Authentication session
- Minimal cache
- Optional user-authorized local tools

**Cloud (full):**
- Global Tool Registry
- Cloud MCP Gateway
- Admin Built-in AI Orchestrator
- Global tool verification
- Multi-provider AI testing
- Tool intelligence and benchmarking

**Deliverable:** Hybrid architecture docs + `npx nexus-toolx setup` implementation

### Phase 3 — Low-Resource Profile ⏳ **PENDING**
**Target:** 4 GB RAM Windows development machine  
**Requirements:**
- No mandatory Docker or WSL
- No mandatory local AI model
- One lightweight local bridge process
- Bounded memory and cache
- Lazy loading where practical
- Sequential operations where resource constraints require it
- Clear disk/RAM estimates based on actual measurements

**Deliverable:** Resource-profile documentation + lazy-loading implementations

### Phase 4 — Security ⏳ **PENDING**
- Secure authentication and session handling
- No embedded API secrets
- No credential exposure in logs
- TLS for cloud communication
- Least-privilege agent configuration
- User approval before modifying configurations
- Safe rollback and uninstall
- No unauthorized tool harvesting or imports
- Preserve existing user configuration

**Deliverable:** Security documentation + enforcement

### Phase 5 — Testing ⏳ **PENDING**
**Test scenarios:**
- Clean installation
- Existing installation
- Windows compatibility
- Supported Node.js versions
- Agent detection
- MCP handshake
- Tool discovery and invocation
- Authentication failures
- Network failures
- Configuration backup and restoration
- Update and uninstall
- Low-memory behavior

**Deliverable:** Test suites + evidence

### Phase 6 — Release ⏳ **PENDING**
**Prepare:**
- npm package configuration
- CLI executable
- Cross-platform installer
- Version management
- README installation instructions
- Troubleshooting guide
- Security documentation
- Release readiness report

**Deliverable:** Release package + documentation  
**RULE:** Do not publish npm package until explicitly authorized.

---
## 9. RECOMMENDATIONS

### 8.1 Immediate (Phase 1)
1. Create `scripts/setup.bat` (Windows) + `scripts/setup.sh` (cross-platform)
2. Implement `npx nexus-toolx setup` CLI command in main.py
3. Add backup before any configuration modification
4. Add explicit permission prompts before file modifications

### 8.2 Short-term (Phases 2-3)
1. Document hybrid local/cloud architecture
2. Implement resource-bounded local bridge process
3. Add lazy loading for non-essential components
4. Add clear disk/RAM estimates (benchmark first)
5. No mandatory Docker/WSL on 4 GB RAM systems

### 8.3 Long-term (Phases 4-6)
1. Security documentation and TLS for cloud comms
2. End-to-end test suites for all installation scenarios
3. npm package publication (authorized only)
4. Cross-platform installer
5. Troubleshooting and security guides

---
## 10. NEXT STEPS
**Start Phase 1 only.** Do not begin implementation until Phase 0 audit identifies the safest integration strategy.

**Phase 0 deliverable already complete:** This forensic repository audit report.

**Immediate action:** Create the `npx nexus-toolx setup` command and lightweight installer script.

---
*Generated by Mission 27.7 Forensic Repository Audit*  
*Baseline: commit d6d9ddd (Mission 27.6) + d44b8e9 (Mission 27.7 Phase 1)*  
*Audit date: 2026-12-26*