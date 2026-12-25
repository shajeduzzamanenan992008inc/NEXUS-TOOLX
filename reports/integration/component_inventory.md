# NEXUS TOOLX — Component Inventory (Phase 21.0 Forensic Baseline)

**Generated:** 2026-12-26 · **Method:** read-only forensic audit (no code changed) ·
**Repo state:** branch `main`, HEAD `f8b0746` ("Initial commit" — only `README.md` tracked;
the entire ecosystem is untracked working-tree content and was preserved as-is).

## 0. Headline finding: TWO distinct ecosystems coexist in this repository

| Ecosystem | Roots | Style | Wired into `main.py`/`api.app`? |
|---|---|---|---|
| **A — NEXUS mainline** (the unified architecture) | `api/ core/{config,types,errors,orchestrator,reasoning,planning,context} agents/ models/router models/providers/adapters.py registry/ engines/ execution/ memory/engine.py memory/knowledge_graph storage/ integrations/mcp_server.py workers/ main.py` | DB-backed (SQLAlchemy + alembic), FastAPI gateway, official MCP v2 SDK, tenant/RBAC | **YES** |
| **B — Legacy "OMEGA NEXUS PRIME"** (imported standalone desktop assistant) | `core/gemini.py core/llm_client.py core/local_llm.py core/mcp_manager.py core/cloud.py core/intelligence/{router,providers,registry,learning_engine,…} models/providers/{base,registry,llm_openai,stt_whisper,tts_*,engine_pipeline} actions/* memory/config_manager.py` | Hand-rolled JSON-RPC, `config/api_keys.json` file config, Gemini Live dialect, 100+ desktop tool actions | **NO** (orphaned, importable but unused by A) |
| **C — REA (Reverse-Engineer-Anything) vendored suite** | `src/` (~10k TS lines), `bridge/{ghidra,ida,cutter,…}` , `third_party/*`, `models/{android,cutter,…}` (REA), `nix/`, `patches/`, `.claude-plugin/ .codex-plugin/ .cursor-plugin/ .agents/`, REA test suites in `tests/{acceptance,boundary,conformance,composition,evaluation,fixtures,support}` | Node/TypeScript MCP plugin ecosystem | **NO** (independent; its tests fail in this env — see §6) |

**Unification rule applied:** repairs target ecosystem A (the operational core). B and C are
inventoried, status-classified, and left untouched (mission rule: *do not delete or replace
working modules; do not create duplicate subsystems*). Where B's capabilities duplicate A's
(consumer provider calling, MCP stdio management), the existing A implementation is kept as
the single integration point.

## 1. MCP components

| ID | Component | Location | Type | Status (verified) |
|---|---|---|---|---|
| MCP-SRV-01 | NEXUS official MCP v2 server | `integrations/mcp_server.py` (mcp==2.4.1 `MCPServer`) | Server (stdio + streamable-http) | **OPERATIONAL** — builds cleanly; 9 tools + 2 resources; auth via `NEXUS_API_KEY` or bootstrap admin |
| MCP-CLI-01 | MCP Federation Engine | `engines/federation/engine.py` | Client (streamable-http, `mcp.ClientSession`) | **CONNECTED** — full lifecycle: register/discover/revoke, SSRF block, encrypted credentials, tools imported as `UNTRUSTED`; not yet exercised against a live server (e2e pending) |
| MCP-CLI-02 | Legacy MCP Manager | `core/mcp_manager.py` | Client (hand-rolled JSON-RPC stdio) | **ORPHANED** (ecosystem B) — config in user app dir `config/mcp_servers.json`; not imported by mainline |
| MCP-CLI-03 | Playwright MCP client | `actions/playwright_mcp_client.py` | Client (npx stdio) | **ORPHANED** (ecosystem B) |
| MCP-CLI-04 | REA MCP client | `actions/rea_mcp_client.py` | Client (npx stdio) | **ORPHANED** (ecosystem B) |
| MCP-CFG-01 | Codex plugin manifest | `.codex-plugin/mcp.json` | Config (REA `node` launcher) | **CONFIGURED_ONLY** — references `./scripts/plugin-mcp-launcher.mjs` (REA ecosystem) |
| MCP-CFG-02 | Claude/Cursor/Codex plugin manifests | `.claude-plugin/ .cursor-plugin/ .codex-plugin/ .agents/` | Config | **CONFIGURED_ONLY** |
| MCP-DB-01 | `mcp_connections` table | `storage/models.py:352` | Persistence | **OPERATIONAL** — tenant-isolated, Fernet-encrypted `credential_ref`, health tracking |

## 2. AI model providers

| ID | Component | Location | Status |
|---|---|---|---|
| PRV-RT-01 | Model Intelligence Router | `models/router/engine.py` (Engine #16) | **OPERATIONAL** — scoring, rate limit, failover; DB-backed candidates |
| PRV-AD-01 | Provider adapters (OpenAI / OpenAI-compat / Anthropic / Gemini / Ollama / local-deterministic) | `models/providers/adapters.py` | **OPERATIONAL** (code-level) — real HTTP; `local_deterministic` is honestly labeled as non-LLM fallback |
| PRV-SEED-01 | Seed provider profiles (openai gpt-4.1, anthropic claude-sonnet-4, gemini, ollama-local, nexus-local-deterministic) | `models/capability_profiles/defaults.py` | **CONFIGURED_ONLY** — no API keys in environment → external providers cannot execute (BLOCKED, per Test C rule) |
| PRV-LEG-01 | Legacy Gemini Live dialect provider system | `models/providers/{base,registry,audio,engine_pipeline,llm_openai,stt_whisper,tts_*}.py` | **ORPHANED** (ecosystem B; file-config via `config/api_keys.json`) |
| PRV-LEG-02 | OMEGA NEXUS provider discovery + router | `core/intelligence/{providers,router}.py`, `core/gemini.py`, `core/llm_client.py`, `core/local_llm.py` | **ORPHANED** (ecosystem B) |
| PRV-LEG-03 | OMEGA NEXUS local LLM downloader | `models/download_lfm.py` | **ORPHANED** |

Note: `models/providers/` is a **hybrid directory** — mainline `adapters.py` coexists with legacy
modules; no code-path collision observed (mainline imports only `adapters`; legacy uses its own
`registry`), but the directory must not be "unified" by mixing the two schemes.

## 3. AI agents

| ID | Component | Location | Status |
|---|---|---|---|
| AGT-ORCH-01 | MultiAgentOrchestrator + ConsensusCritic + Collaboration (loop detection, budgets) | `agents/collaboration/engine.py` (Engines #14/#15/#18) | **OPERATIONAL** — budgets enforced vs `Settings`; **specialists are deterministic rule-based** (no model-router call today → flagged as repair, not a failure) |
| AGT-ROST-01 | 13 specialist profiles | `agents/specialists/roster.py` | **OPERATIONAL** — honest heuristics, epistemic labels, no LLM |
| AGT-GW-01 | UniversalAgentGateway (external agent registration, scoped keys, platform profiles) | `agents/gateway/engine.py` (Engine #13) | **OPERATIONAL** (code-level; API wired) |
| AGT-EVAL-01 | CapabilityAssessmentEngine | `agents/evaluation/engine.py` (Engine #17) | **OPERATIONAL** |
| AGT-IMP-01 | AgentToolImportEngine | `engines/agent_import/engine.py` (Engine #21) | **OPERATIONAL** |
| AGT-LEG-01 | Legacy agent modules (coding_agent, dev_agent, shopping_agent, subagent_orchestrator, …) | `actions/*.py`, `core/…` | **ORPHANED** (ecosystem B) |

## 4. Engines (30-item authoritative catalog)

`core/intelligence/catalog.py` → `ALL_30_ENGINES` = **30** verified entries (count confirmed at
runtime). Catalog status claims were spot-checked against actual module imports:
- **27/30** import cleanly at module level (verified).
- Engines 11 (learning), 12 (simulation), 17 (assessment), 19–30 (tool intelligence, execution,
  verification, etc.) all exist in `engines/`, `agents/`, `execution/`, `memory/` and are wired into
  `api/app.py` and `integrations/mcp_server.py`.
- Catalog references module paths that match on-disk layout (no broken `module_path` pointers found
  in the 30 entries).

## 5. Tool registry, execution, memory, knowledge

| ID | Component | Location | Status |
|---|---|---|---|
| REG-01 | Three-level ToolRegistryService (personal/project/global, dedup hash, versions, promotion, revocation, quarantine) | `registry/service.py` | **OPERATIONAL** — API + MCP wired |
| REG-02 | Native tool seeding | `registry/metadata/native_tools.py` | **OPERATIONAL** (idempotent seed verified in tests) |
| EXE-01 | SecureExecutionEngine (schema validation, trust gates, audit, sandbox runner) | `execution/runtime/executor.py` | **OPERATIONAL** — sandbox = subprocess + resource limits + AST pre-audit; **documented as a boundary, not a hard kernel sandbox** (mission §10 acknowledged) |
| EXE-PER-01 | RBAC / API-key auth / audit / Fernet credentials | `execution/permissions/*` | **OPERATIONAL** — tenant isolation tested |
| MON-01 | Runtime monitor (cancel/emergency stop) + ops engines | `execution/monitoring/monitor.py`, `core/intelligence/ops_engines.py` | **OPERATIONAL** |
| MEM-01 | PersistentMemoryEngine (8 categories, secret blocking, cosine retrieval, versioning) | `memory/engine.py` (Engine #7) | **OPERATIONAL** |
| MEM-02 | KnowledgeGraphEngine (typed entities/edges, BFS, contradiction flags) | `memory/knowledge_graph/engine.py` (Engine #8) | **OPERATIONAL** |
| MEM-LEG-01 | Legacy memory (config_manager, memory_cortex, SQLite) | `memory/config_manager.py`, `core/memory_cortex.py` | **ORPHANED** (ecosystem B) |
| RES-01 | ResearchIntelligenceEngine + KnowledgeSynthesisEngine | `engines/research/engine.py` | **OPERATIONAL** |
| VER-01 | VerificationIntelligenceEngine | `engines/verification/engine.py` | **OPERATIONAL** |
| SEC-01 | SecurityIntelligenceEngine (posture, scan, emergency stop) | `engines/security/engine.py` | **OPERATIONAL** |
| SIM-01 | PredictionSimulationEngine (seeded Monte Carlo) | `engines/simulation/engine.py` | **OPERATIONAL** |
| CMP-01 | ToolCompositionEngine (DAG workflows, cycle detection) | `engines/composition/engine.py` | **OPERATIONAL** |
| CRT-01 | AIToolCreationEngine (AST audit + sandbox smoke test + factory) | `engines/tool_creation/engine.py` | **OPERATIONAL** |
| DSC-01 | UniversalToolDiscoveryEngine | `engines/tool_discovery/engine.py` | **OPERATIONAL** |
| RE-01 | AuthorizedReverseEngineeringEngine | `engines/reverse_engineering/engine.py` | **OPERATIONAL** (mainline lab); the heavy native-RE work itself lives in ecosystem C (`src/`, `bridge/`) via the REA MCP plugin |
| WKR-01 | Background worker loop (retry-bounded) | `workers/worker.py` | **OPERATIONAL** |
| WKR-LEG-01 | Legacy workers (`actions/background_*.py`, `core/background_*`) | ecosystem B | **ORPHANED** |

## 6. API, dashboard, database

- **API gateway:** `api/app.py` — **67 `/api/v1` routes** (verified by introspection): auth,
  overview/analytics, tools (CRUD/execute/verify/lifecycle/promote/rollback/import/factory),
  agents, multi-agent, models (list/route), orchestrate, decisions, simulations, memory,
  knowledge, research, federation, workflows, reverse-engineering, security, approvals, audit,
  evaluations, improvements, admin. All routes registered under FastAPI with JWT + RBAC deps.
- **Dashboard:** `dashboard/` (React+TS, Vite) — 3 section files (~35 distinct API paths) call
  `/api/v1/*` with Bearer token; **every dashboard path has a matching server route** (checked
  one-by-one). Served from `dashboard/dist` by FastAPI static mount when built.
- **Database:** SQLAlchemy 2.0 models (`storage/models.py`, ~40 KB, tenant-scoped FKs),
  Alembic migration `0001_initial_schema.py`, SQLite default, PostgreSQL-capable.
  Init + seed verified in tests. **PostgreSQL runtime not exercised** (no PG in env) → BLOCKED-for-verification.
- **Cache:** in-memory/Redis-optional (`redis_url` empty → in-memory fallback).

## 7. Tests

| Suite | Result (verified 2026-12-26) |
|---|---|
| `tests/test_api_and_security.py` (210 lines) | PASS |
| `tests/test_engines_unit.py` (134) | PASS |
| `tests/test_mcp_and_sandbox.py` (78) | PASS |
| `tests/test_scale_and_recovery.py` (43) | PASS |
| **NEXUS mainline total** | **17/17 passed, 0 failed** |
| `tests/fixtures/cutter_bridge_protocol_test.py` (REA) | 8 FAILED (foreign suite; needs REA runtime) |
| `tests/support/analysis-efficiency/*` (REA) | 27 FAILED (foreign suite) |
| `tests/{acceptance,boundary,conformance,composition,evaluation}/**.test.ts` (REA, TS) | not collected by pytest (Node suite; separate runner — not run here) |

The 35 Python failures are all inside REA's vendored suites (ecosystem C) — **not** NEXUS mainline
code. They are classified BLOCKED (foreign runtime/dependencies), not as defects of this mission.

## 8. CLI

`main.py` subcommands (single entry point, no duplicates): `api` `mcp` `worker` `init-db`
`benchmark`. **Missing per mission §19:** `integration-audit` / `integration-health` /
`integration-test` → top-priority repair #1 (adds to this existing CLI, no new entry point).

## 9. Configuration

- Mainline: `core/config.py` (pydantic-settings, `.env`, production-safety validator).
  `.env.example` present with placeholders only. ✓
- Legacy B: `config/api_keys.json` (user-data-dir), `memory/config_manager.py` — orphaned.
- Conflict watch: env var names `OPENAI/ANTHROPIC/GEMINI/OLLAMA_BASE_URL` are shared names but
  consumed only by mainline adapters; legacy B reads its own JSON file → no live conflict, but
  documented.

## 10. Integrity & security notes

- No `.env` committed; `.gitignore` excludes `data/`, `.venv`. ✓
- Credentials: Fernet-encrypted at rest (`execution/permissions/credentials.py`); never logged
  (spot-checked audit/record paths). ✓
- Emergency stop: `runtime_monitor` + `/api/v1/security/emergency-stop`. ✓
- Sandbox honesty: subprocess-based sandbox with CPU/mem/FS/network policy is a **boundary
  control**, explicitly not a kernel isolation (matches mission §10 requirement to say so).
