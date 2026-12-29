# Repository Baseline Audit

**Date:** 2026-12-28 · **Branch:** `mission-27-4` · **HEAD:** `af9ce61` (`new update`)

## 1. Git State

- Working tree: 12 modified + 26 untracked files from prior mission work
- No commits, pushes, PRs, deploys or publications performed
- All existing user changes preserved (none reset, cleaned, stashed, or overwritten)

## 2. Repository Layout

```
D:/FTP/NEXUS-TOOLX/
├── .claude/                    # Claude Code configuration
├── .git/                       # Git repository
├── src/                        # Main source code (Python/TypeScript)
│   └── engines/                # Core engines
│       ├── autonomous/         # Mission 29 autonomous agent engine
│       └── mission30/          # Mission 30 staged ingestion engine
├── api/                        # FastAPI application
├── registry/                   # Tool registry service
├── engines/                    # Other engines (tool_intelligence, etc.)
├── tests/                      # Test suite (147+ collected tests)
├── reports/                    # Mission reports (mission29, mission30, etc.)
└── dashboard/                  # Admin dashboard (React/TypeScript)
```

## 3. Key Implementation Files (Verified)

| Area | File | Status |
|------|------|--------|
| **Mission 29 Orchestrator** | `engines/autonomous/missions.py` | Implemented; 12 specialist agents |
| **Mission 29 Import Policy** | `engines/autonomous/import_policy.py` | ALL ALLOW / ASK; verified_temporary, never auto-Global |
| **Mission 29 Specialists** | `engines/autonomous/specialists.py` | 12 SPECIALIST_PROFILES with explicit contracts |
| **Mission 29 Provider Coordination** | `engines/autonomous/providers.py` | Provider health probes; configured≠available enforced |
| **Mission 30 Ingestion** | `engines/mission30/ingestion.py` | Staged queue; dedup; verify; benchmark; finalize pipeline |
| **Mission 30 State Machine** | `engines/mission30/state_machine.py` | Registry transitions; append-only ledger |
| **Mission 30 Quarantine** | `engines/mission30/quarantine.py` | Quarantine collaboration; release/block remediation |
| **Mission 30 Remediation** | `engines/mission30/remediation.py` | Auto-fix; temporary quarantine remediation |
| **Mission 30 Learning** | `engines/mission30/learning.py` | Self-learning with verified traces |
| **Registry Service** | `registry/registries.py`, `registry/service.py` | Three-scope registry; promotion gates |
| **Tool Intelligence** | `engines/tool_intelligence/` | Verification; dedup; benchmarking |
| **Sandbox Runner** | `execution/sandbox/runner.py` | Development backend (isolated subprocess); production fails closed |
| **API Routers** | `api/autonomous.py`, `api/registries.py`, `api/tool_center.py` | Mission 29+30 endpoints; RBAC preserved |
| **Dashboard** | `dashboard/src/sections/AdminDashboardSection.tsx` | Admin tabs; Phase 12 gap partially addressed |

## 4. Test Suite Baseline

- **Total collected tests:** 147+ across 20+ test files
- **Mission 29 tests:** `test_mission29_autonomous.py` — 20 tests collected
- **Mission 33 tests:** `test_mission33_*.py` — registry/MCP/sandbox verification
- **Pre-existing environment failures:** 4 tests in `test_mission2_installer.py` (HOME/APPDATA isolation)
- **Known blockers:** No Docker/Podman; no PostgreSQL; no live LLM providers

## 5. Dependency Versions (Pinned)

- `mcp==2.4.1`, `fastapi==0.168.5`, `uvicorn[standard]==0.58.0`, `pydantic==2.14.4`
- `sqlalchemy==2.1.10`, `alembic==1.20.1`, `psycopg[binary]==3.2.11`
- `aiosqlite==0.22.1`, `httpx==0.29.0`, `psutil==7.2.2`
- Dev: `pytest==9.2.0`, `pytest-asyncio==1.5.0`, `ruff==0.17.8`

## 6. Mission 3.3 Carried Blockers

- Hardened sandbox backend: unavailable (no container/microVM isolation)
- PostgreSQL integration: unverified (tests use SQLite fixture)
- MCP gateway rate limiting: not implemented

## 7. REA Tool Registry State

- **6** Global REA tools (verified native adapters)
- **296** Temporary REA tools (non-public, non-executable)
- All 296 Temporary tools remain blocked due to lack of hardened sandbox
- No external REA MCP server launched or connected

## 8. Import Policy Modes

- **ASK:** Submission pending user approval (`pending_user_approval`); no verification before approval
- **ALL ALLOW:** Submission initiated (`submitting`); verification runs; tool stays in Temporary Registry; Global promotion requires backend registry gates

## 9. Registry Scopes and States

| Scope | Status Values |
|-------|--------------|
| **Global** | eligible when: approved/verified metadata, passing tests, clean security status, active lifecycle, enabled execution, no revocation |
| **Temporary** | PENDING_VERIFICATION, AI_LIMIT_PAUSED, PROVIDER_UNAVAILABLE, TESTING_IN_PROGRESS, VERIFICATION_BLOCKED, READY_FOR_PUBLICATION, SECURITY_FAILED, VERIFICATION_FAILED, REJECTED, APPROVED |
| **Quarantine** | SECURITY_FAILED, VERIFICATION_FAILED, REJECTED (revoked tools cannot be released) |
| **Personal/Project** | Private scope; outside three-registry logic |

## 10. Self-Creation + DELEGATE_TO_AGENT

- **182** AgentDelegation records created
- Self-creation-first honored: agent-created tools dispatched via delegation records
- Authorization via ExternalAgentAuthorization with same-agent consent
