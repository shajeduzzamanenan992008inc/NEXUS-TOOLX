# Mission 29 — 00 Baseline Audit

**Date:** 2026-12-28 · **Branch:** `mission-27-4` · **HEAD at audit:** `af9ce61`

## 1. Repository and Git state

- Working tree carries 12 modified + 26 untracked files from prior mission work (Mission 28 REA integration, Mission 30 ingestion, legacy agent repairs). All preserved; nothing reset or discarded during this audit.
- No commits, pushes, PRs, deploys or publications performed for Mission 29.

## 2. Existing architecture found (traced execution paths, not docs)

| Area | Location | State found |
|---|---|---|
| Legacy internal agent framework | `agents/executor.py`, `agents/task_queue.py`, `agents/planner.py`, `agents/error_handler.py` | Broken self-import compatibility aliases (modules shadowed themselves via `sys.modules`), fixed in working tree to real bounded implementations (`AgentExecutor`, `AgentTaskQueue`, `AgentPlanner`, `AgentErrorHandler`) |
| Legacy specialist roster | `agents/specialists/roster.py` | 13 `SpecialistRole` collaboration profiles — kept unchanged for compatibility |
| Model router | `models/router/engine.py` (`ModelIntelligenceRouter`, `RoutingRequirements`) | Operational; ranks provider+model candidates with capability scores |
| Provider adapters | `models/providers/adapters.py` (`check_provider_health`, `is_provider_configured`) | Operational; health probes return real status, configuration never asserted as availability |
| Tool intelligence engine | `engines/tool_intelligence/` (dedup, verification, benchmark, delegation, harvester, generator, selection) | Operational; 22-stage verifier, semantic dedup, reproducible benchmarks, `NEXUS_TOOL_DELEGATION_V1` |
| Reverse-engineering catalog | `engines/reverse_engineering/catalog.py` + `registry/metadata/rea_tool_catalog.json` | Operational; 302 REA tool contracts, provider probes (31 provider definitions), bounded version probes, no external REA MCP server |
| REA native adapters | `engines/reverse_engineering/native_analyzers.py` + `registry/metadata/re_tools.py` | 6 implemented native adapters: `inspect_api_contract`, `inspect_binary_hardening`, `inspect_binary_layout`, `inspect_byte_entropy`, `list_strings`, `search_strings` → 6 verified Global tools; 296 remain Temporary/non-executable |
| Sandbox | `execution/sandbox/runner.py` | Development backend = isolated subprocess + AST allowlist + stripped env + memory/timeout limits, explicitly **non-hardened**; production fails closed unless a hardened backend is registered (Mission 3.3 gate) |
| Registry lifecycle | `registry/service.py`, `registry/registries.py` | Three-scope registry (`personal`/`temporary`/`global`/`quarantine` via `RegistryScope`); direct registration is forced to personal; promotion only via verified publication + admin approval; atomic transition service |
| Mission 30 engine | `engines/mission30/` | Staged ingestion queue, registry transition ledger, offline remediation, quarantine collaboration, provider policy/usage, learning versions |
| Mission 29 engine (pre-existing in working tree) | `engines/autonomous/` (`providers`, `specialists`, `missions`, `import_policy`) + `api/autonomous.py` | Orchestrator, 12 specialists, persistent resumable missions, ALL ALLOW/ASK import policy, same-agent discovery — already implemented; this mission verified, repaired and documented it |
| Admin dashboard | `dashboard/src/sections/AdminDashboardSection.tsx` | Surfaces registries, approvals, providers, audit — but no section wired to `/api/v1/autonomous/*` (Phase 12 gap, closed by this mission) |

## 3. Mission 28 baseline (carried into Mission 29)

- 302 REA tool contracts seeded into the registry per tenant: **6 Global** (verified native adapters) + **296 Temporary** (non-public, non-executable).
- 114 of the 296 Temporary tools have at least one `UNAVAILABLE` or `BLOCKED` external provider; `host-process` is `BLOCKED` (no hardened sandbox backend).
- `actions/rea_mcp_client.py` is a fail-closed deprecated stub; no external REA MCP server is launched or connected anywhere.

## 4. Duplicates, broken and disconnected components found

- Two parallel `agent/` vs `agents/` copies had drifted; the compatibility aliases in `agents/executor.py` and `agents/task_queue.py` shadowed themselves (import returned a module with no implementation). Repaired in working tree.
- `agents/planner.py` referenced specialist ids with `_agent` suffixes (`functional_testing_agent`) that do not exist in the Mission 29 roster — traced and confirmed the planner's ids are advisory labels only (the `SpecialistExecutor` dispatches by its own profile keys), no broken dispatch path.
- No parallel registry: Mission 27/29/30 all extend the existing `tool_registry` and sibling tables; no shadow tool store.

## 5. Provider inventory (real probe, no keys in this host)

| Provider | Type | Configured | Live-verified |
|---|---|---|---|
| openai | openai | no (no `OPENAI_API_KEY`) | **not available** |
| anthropic | anthropic | no | **not available** |
| gemini | gemini | no | **not available** |
| ollama-local | ollama | yes (endpoint configured) | not probed healthy |
| nexus-local-deterministic | local_deterministic | yes | non-LLM deterministic fallback (never satisfies independent-review or security-critical live-provider requirements) |

0 of 4 live providers available on this host; the system reports this honestly and blocks LLM-required tasks instead of guessing.

## 6. Test baseline

- `tests/test_mission28_re_integration.py`: 11/11 pass.
- `tests/test_mission29_autonomous.py`: 16/16 pass.
- Full suite: pre-existing environment-caused failures in `test_integration_audit`, `test_mcp_and_sandbox`, `test_mission23_mcp_client`, `test_mission24_mcp_http`, `test_mission2_installer` (MCP stdio bridge handshake and installer HOME/APPDATA isolation — same class as documented Mission 3.3 env blockers; unaffected by Mission 29 changes).

## 7. Mission 3.3 security blockers carried into Mission 29

- Hardened sandbox isolation (process/container/microVM, network egress, filesystem, secrets) **not demonstrated** — no docker/podman on host. All 296 REA Temporary tools therefore stay non-executable and out of Global.
- PostgreSQL integration unverified (tests run on SQLite fixture).
- MCP gateway rate limiting not implemented.

## 8. Conclusion of Phase 0

The autonomous engine, API surface, models, migrations and tests were already present in the working tree from prior work on this branch; Mission 29's remaining obligations are: (a) verification and regression repair of that engine, (b) closing the Admin Dashboard Phase 12 gap, (c) an honest full 296-tool processing run with evidence, and (d) the required reports directory. No reset, clean or destructive operation was performed.
