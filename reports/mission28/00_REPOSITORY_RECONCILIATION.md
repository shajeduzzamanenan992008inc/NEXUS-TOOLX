# Mission 28 — Phase 0 Repository Reconciliation

## Commit identities

| Repository | Identity | Source |
| --- | --- | --- |
| NEXUS TOOLX | `af9ce611ee679b22435220c77b59468cbe213debd290ef5ea82776039e2c9edc` | Local `git rev-parse HEAD` on branch `mission-27-4` at reconciliation start |
| REA (upstream reference) | Reconciliation reference HEAD: `a155cecd96e1b93a838cc278d74d9c9b45b06276` | `git ls-remote https://github.com/morluto/rea.git HEAD` observed at start and recorded in generated catalog |
| REA (final remote check) | `fca8fa417764e0a28af089f5b4195d593ff238f6` | `git ls-remote` during final provenance check; upstream advanced during the mission |
| REA local metadata | Package `rea-agents` version `7.1.0` | `src/generatedPackageMetadata.ts`; observed upstream manifest version also `7.1.0` |

The local vendored REA source tree has no `.git` link to upstream. The exact
upstream commit of the local bytes cannot be independently attested without an
upstream checkout; per-tool and per-file SHA-256 hashes bind the local source
actually used. Upstream was not modified, cloned, built or executed.

## Existing working tree preservation

NEXUS working tree started clean at `af9ce611...` with no uncommitted user
changes. Mission 28 changes remain uncommitted and no commit, push, PR, deploy,
publish or visibility change was performed.

## Inventory of local REA-derived source

| Component | Count / state |
| --- | ---: |
| Files under `src/` | 6,069 |
| Files under `src/contracts/` | 188 |
| Contract files that contribute executable/registered tool contracts | 81 |
| Files under `src/providers/` | 39 |
| Root `package.json`, `package-lock.json`, `tsconfig.json`, `node_modules` | Missing for the REA tree |
| `licenses/REA-LICENSE` | Missing before Mission 28; now preserved (`MIT`, Copyright (c) 2026 morluto) |
| `THIRD_PARTY_NOTICES.md` | Missing before Mission 28; now created |
| `bridge/`, `native/`, `scripts/`, `tests/`, `docs/` | Vendored from REA; mostly reference/unused by NEXUS runtime |
| `third_party/*` notices/licenses | Present under `third_party/` (jadx-headless-mcp, pwntools, wabndbg, wabt, evmole, web-network-captures) |

Classification:

- **Already vendored**: complete REA TypeScript source tree under `src/`, plus `bridge/`, `native/`, `scripts/`, `tests/`, `docs/`, `third_party/`, and 298 historical advertised tool schema snapshots under `scripts/verify/advertised-schemas/tools/`.
- **Modified from upstream**: no pre-existing REA files were overwritten. New NEXUS Python files were added under `engines/reverse_engineering/`, `registry/metadata/re_tools.py`, scripts, tests and docs.
- **Missing**: root REA build manifest/lockfile/tsconfig, pinned Node/npm runtime for a reproducible TS build, license/notice files (address now for reference source), and real external provider installations.
- **Partially integrated before Mission 28**: `actions/reverse_engineer.py` had a binary path that called `actions/rea_mcp_client.py`; the MCP client launched external `npx rea-agents`. Existing `actions/playwright_mcp_client.py` is unrelated browser integration and was preserved.
- **Connected to an executable runtime before**: only the external REA MCP bridge path in `actions/rea_mcp_client.py` (deprecated now); most vendored TS source was reference code not wired into NEXUS execution.
- **Documentation / unused code**: REA docs, test fixtures, helper functions and provider bridge scripts are not independently registered NEXUS tools and were not counted in the 302-tool inventory.

## Existing MCP entry points and external REA bridge

| Path | Type | Finding |
| --- | --- | --- |
| `integrations/mcp_server.py` | Python FastMCP stdio gateway | Primary NEXUS MCP entry point; extended with RE tools and seeding |
| `api/app.py` | FastAPI HTTP API | Primary HTTP gateway; extended with RE provider/catalog endpoints |
| `main.py` | CLI entry point | DB initialization; extended to seed RE catalog |
| `actions/rea_mcp_client.py` | External REA MCP client | Legacy bridge to external REA MCP; replaced with fail-closed deprecated stub |
| `actions/reverse_engineer.py` | Agent action wrapper | Migrated binary layout path to NEXUS-native adapter; no external REA client import |
| `actions/playwright_mcp_client.py` | Browser integration | Unrelated; preserved |
| `src/server/createServer.ts`, `src/server/serviceToolBindings.ts`, `src/server/providerOperationToolHandler.ts` | REA TypeScript MCP server | Reference source only; not started or connected by NEXUS |
| `bridge/*`, `scripts/*.mjs`, `native/*` | REA provider/build helpers | Reference only; not executable through NEXUS |

No Python MCP gateway duplication was introduced and no second MCP runtime was
created. The NEXUS Python gateway remains the only public MCP interface.

## Duplicate/deprecated/external code findings

- `actions/rea_mcp_client.py` was the only runtime external REA MCP bridge; it
  imported subprocess behavior to launch `npx rea-agents`. It is now a
  deprecated compatibility stub with no process launch, no MCP handshake and no
  network/transport code.
- `actions/reverse_engineer.py` had a second path to the same client; updated
  to call `engines.reverse_engineering.native_analyzers.inspect_binary_layout`
  and to return an explicit unavailable message for unverified decompile,
  WASM or Electron/JS paths.
- Search of runtime Python paths (`actions/`, `integrations/`, `api/`,
  `engines/`, `registry/`, `main.py`) shows no remaining external REA MCP
  launch path. References in `src/`, `scripts/` and docs are upstream reference
  artifacts and are not imported as a runtime dependency.
- No duplicate implementation of NEXUS's existing native tools was introduced.
  The six REA-derived native adapters target distinct `nexus.re.*` names.

## Licensing requirements and findings

- REA-authored source is MIT licensed. `licenses/REA-LICENSE` preserves the
  original copyright and permission notice.
- Applicable upstream third-party notices are preserved under `third_party/`
  and documented in `THIRD_PARTY_NOTICES.md`.
- No proprietary provider binary (IDA, Hopper, JEB, Binary Ninja, etc.) is
  bundled or redistributed; activation/licensing restrictions are not bypassed.
- Upstream npm direct pins are recorded in `licenses/upstream/rea-package-observed.json`
  and SBOM metadata; transitive npm audit is BLOCKED/NOT TESTED because NEXUS
  has no installed lockfile/dependency tree for the REA TS source and uses
  Python-native adapters only.
- `licenses/REA-SOURCE-PROVENANCE.json` records 81 contributing contract source
  files with SHA-256 hashes, package version and source repository/commit
  reference. `licenses/SBOM.json` records the NEXUS component and REA reference
  component plus dependency-audit status.

## Security blockers identified

1. No hardened sandbox/container isolation is available for host-process or
   untrusted provider execution; `host-process` is `BLOCKED` and fails closed.
2. External providers are unavailable or only `AVAILABLE_UNVERIFIED` on this
   Windows host; real-provider compatibility tests are BLOCKED/NOT TESTED.
3. No reproducible TypeScript build or pinned Node runtime exists in NEXUS;
   vendored TS code is treated as reference only, not executed.
4. Full transparent dependency audit of the upstream TypeScript dependency tree
   is blocked by missing lockfile/node_modules in this repository.
5. Elevated/critical REA operations (debugger consoles, arbitrary Rizin/Frida
   scripts, device mutation, process launch) require provider verification,
   hardened execution and explicit approval; they remain non-executable in the
   Temporary Registry.

## Proposed and implemented architecture

```
REA source/provider adapters (reference only; TS tree not executed)
        ↓ static extraction with provenance hashes
NEXUS Tool Contract Catalog (registry/metadata/rea_tool_catalog.json)
        ↓
NEXUS Native Reverse Engineering Adapter Layer
  engines/reverse_engineering/native_analyzers.py
  engines/reverse_engineering/catalog.py
        ↓
NEXUS Tool Contract Registry + Three-Level Governance
  registry/metadata/re_tools.py → Global (6 verified) / Temporary (296) / Quarantine (0)
        ↓
NEXUS MCP Python Gateway (integrations/mcp_server.py) + FastAPI (api/app.py)
        ↓
Unified AI Orchestrator / Tool Intelligence Engine / verification lifecycle
```

Implemented scope:

- Catalog generation: `scripts/mission28_build_inventory.py` → 302 source contracts reconciled against 298 snapshots; 4 source-only names; 0 snapshot-only.
- Native analyzers: 6 bounded Python adapters; no subprocess/network/user commands.
- Registry seeding: verified adapters enter Global only after self-test; all others enter Temporary non-public and non-executable with provider checkpoint metadata.
- Provider inventory: 32 provider definitions/probes; statuses VERIFIED/AVAILABLE_UNVERIFIED/UNAVAILABLE/BLOCKED; missing providers never verified.
- Discovery: `provider`, `family`, `artifact_format` filters added to registry discovery; catalog search MCP/API endpoints added.
- External dependency removal: `actions/rea_mcp_client.py` deprecated fail-closed stub; `actions/reverse_engineer.py` uses native adapter.
- Tests: `tests/test_mission28_re_integration.py` covers inventory, external-client absence, provider policy, seeding/lifecycle, RBAC, paths/SSRF, redaction, Temporary non-executability, tenant isolation, MCP execution and capability coverage.
