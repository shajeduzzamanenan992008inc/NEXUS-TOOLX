# NEXUS Reverse Engineering (REA-Derived Capabilities)

NEXUS TOOLX owns the reverse-engineering capability layer derived from the
MIT-licensed REA source tree. REA is a source and contract reference only.
NEXUS does **not** connect to an external REA MCP server, launch
`npx rea-agents`, or require a second MCP runtime.

## Ownership and architecture

```
Vendored REA TypeScript contracts (reference)
        ↓ static extraction + provenance hashes
NEXUS catalog (registry/metadata/rea_tool_catalog.json)
        ↓
NEXUS-native adapter layer (engines/reverse_engineering/)
        ↓
NEXUS Tool Registry (Global / Temporary / Quarantine)
        ↓
NEXUS MCP Python gateway (integrations/mcp_server.py)
        ↓
Tool Intelligence / verification / audit / RBAC / tenant isolation
```

- One NEXUS MCP: the existing Python gateway is the only user-facing MCP entry point.
- One unified registry: verified native adapters are seeded into Global; every
  other cataloged capability is non-public and non-executable in Temporary.
- No external REA MCP: `actions/rea_mcp_client.py` is a deprecated fail-closed stub;
  `actions/reverse_engineer.py` calls the NEXUS-native adapter directly.

## Current verified status

| Measure | Count |
| --- | ---: |
| Source tool contracts extracted | 302 |
| Contract source files contributing tools | 81 |
| Historical snapshots reconciled | 298 (0 snapshot-only) |
| Source-only tools | 4 |
| Global Registry — VERIFIED executable | 6 |
| Temporary Registry — provider unavailable | 114 |
| Temporary Registry — pending verification | 182 |
| Quarantine | 0 |
| Risk: read-only / elevated / critical | 160 / 106 / 36 |

Mission 28 completion, measured by independently verified eligible tools, is
**6 / 302 = 1.99%**. The remaining 296 tools are cataloged, provider-aware and
non-executable until their provider, functional, security and approval gates
complete. See `reports/mission28/FINAL_INTEGRATION_REPORT.md`.

## Verified Global tools (6)

All six are bounded, read-only local file/contract readers implemented in
NEXUS Python. They do not launch processes or use the network.

- `nexus.re.inspect_binary_layout`
- `nexus.re.inspect_binary_hardening`
- `nexus.re.inspect_byte_entropy`
- `nexus.re.list_strings`
- `nexus.re.search_strings`
- `nexus.re.inspect_api_contract`

## Tool families in the catalog

The 302 contracts cover 69 families across native binary analysis, debugging
and instrumentation, Android/mobile, JavaScript/Electron/web, managed/VM
formats, firmware, archives, protocols and specialized artifacts. The
authoritative list is `reports/mission28/01_COMPLETE_REA_TOOL_INVENTORY.md`
and `reports/mission28/rea_tool_inventory.json`.

## Documentation map

- [providers.md](providers.md) — provider detection, statuses, compatibility and installation.
- [security.md](security.md) — authorization, RBAC, isolation, validation and fail-closed limits.
- [tool-catalog.md](tool-catalog.md) — catalog structure, status counts and discovery.
- [installation.md](installation.md) — NEXUS startup, provider setup and reproducible-build gaps.
- [mcp-usage.md](mcp-usage.md) — NEXUS MCP tools, arguments and discovery examples.

## Licensing

REA is MIT licensed (`licenses/REA-LICENSE`, Copyright (c) 2026 morluto).
See `THIRD_PARTY_NOTICES.md`, `licenses/REA-SOURCE-PROVENANCE.json`,
`licenses/SBOM.json` and `reports/mission28/02_LICENSE_AND_PROVENANCE_AUDIT.md`.
No proprietary provider binary is bundled by NEXUS.

## Known limitations

- External providers (Ghidra, IDA, Hopper, JADX, Frida, etc.) are not installed
  or verified in this environment; real-provider compatibility tests are
  BLOCKED / NOT TESTED.
- `host-process` execution is BLOCKED until a hardened sandbox backend exists.
- The vendored TypeScript tree has no root manifest/lockfile/tsconfig in NEXUS,
  so a reproducible TypeScript build and transitive npm audit are NOT TESTED.
