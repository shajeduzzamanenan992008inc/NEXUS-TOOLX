# Mission 29 — 02 Blocker Register

Honest, reproducible blockers at 2026-12-28. Each is evidence-bound; none are worked around.

## B-1 Hardened sandbox backend unavailable (MISSION CRITICAL)

- `execution/sandbox/runner.py` ships only `isolated_subprocess_ast_sandbox` (development, non-hardened). Production execution and Global publication fail closed when `APP_ENV=production` and no hardened backend is registered.
- No docker/podman/container/microVM isolation, network-egress restriction, filesystem jail or secret isolation demonstrated on this host (Mission 3.3 gate 3.3.3 still PARTIAL).
- **Consequence:** every tool whose security evidence depends on a hardened sandbox is classified `SANDBOX_BLOCKED` (30 of 296 REA tools), and **no tool can be promoted to Global on the strength of the development sandbox**. The `independent_security` specialist vetoes any result lacking `hardened_sandbox_verified`.

## B-2 No live LLM providers configured on this host

- openai/anthropic/gemini: no API keys in the environment → `configured=False`, never `available`.
- ollama-local: endpoint configured but not probed healthy (no server running) → not `live_verified`.
- **Consequence:** LLM-required specialist roles (`chief_intelligence`, `registry_intelligence`, `repository_engineering`, `mcp_architecture`, `independent_security` live review, `code_repair`) cannot obtain a live provider; the orchestrator records the block instead of inventing capability. Deterministic specialists still complete their contracts.

## B-3 296 REA Temporary tools have no verified NEXUS-native adapter

- Only 6 of 302 REA tools have implemented native adapters (`inspect_api_contract`, `inspect_binary_hardening`, `inspect_binary_layout`, `inspect_byte_entropy`, `list_strings`, `search_strings`), all in Global with verified evidence.
- Evidence run (`scripts/mission29_run_evidence.py` → `scratchpad/mission29_evidence.json`): 149 `INCOMPLETE`, 84 `PROVIDER_UNAVAILABLE`, 33 `NEEDS_REPAIR`, 30 `SANDBOX_BLOCKED`. 182 structured `DELEGATE_TO_AGENT` records created. **0 promoted** — promotion correctly stays gated.
- **Consequence:** bulk promotion of the 296 is impossible and is explicitly out of scope per mission rules.

## B-4 External provider binaries not installed

- 22 of 31 provider definitions report `UNAVAILABLE` (executable not found: ghidra, ida, hopper, jeb, cutter, rizin, gdb, frida, jadx, apktool, adb, apksigner, objdump*, binwalk, playwright, electron*, dotnet, jvm, evm, gpu, rust, go, wasm, yara, uefi — *a few report `AVAILABLE_UNVERIFIED` when a host runtime like `node`/`python`/`gdb` is on PATH).
- `host-process` is `BLOCKED` by design (needs B-1).
- Proprietary tools (IDA, Hopper, JEB) additionally require licensed installations; NEXUS does not install or activate them.

## B-5 PostgreSQL not exercised

- All repository tests and this evidence run use the SQLite fixture. PostgreSQL behaviour (JSONB, advisory locks, migration 0004/0005 under PG) is **unverified**.

## B-6 Pre-existing environment test failures (not caused by Mission 29)

- `test_integration_audit`, `test_mcp_and_sandbox`, `test_mission23_mcp_client`, `test_mission24_mcp_http`: MCP stdio bridge handshake `ExceptionGroup` in this host environment.
- `test_mission2_installer`: HOME/APPDATA isolation hides user-site `pydantic_settings` (documented since Mission 3.3).
- Same failure set observed before and after Mission 29 changes; Mission 28/29 suites fully pass.

## B-7 MCP gateway rate limiting

- Streamable HTTP auth is mandatory and verified (Mission 3.3.2), but per-connection gateway rate limiting remains unimplemented.

## B-8 Admin Dashboard autonomous section

- **Closed by this mission**: `AdminDashboardSection.tsx` now has a Supreme Autonomous Agents section wired to `/api/v1/autonomous/summary`, missions, providers and import-policy endpoints (see `08_REGISTRY_PROMOTION_REPORT.md`).
