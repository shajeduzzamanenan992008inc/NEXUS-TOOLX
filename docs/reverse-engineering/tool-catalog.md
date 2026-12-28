# Reverse-Engineering Tool Catalog

The NEXUS catalog is generated from the vendored REA TypeScript contract tree
by `scripts/mission28_build_inventory.py` and stored at
`registry/metadata/rea_tool_catalog.json`. The report copy is
`reports/mission28/rea_tool_inventory.json`.

## Inventory facts

| Item | Value |
| --- | ---: |
| Source tool contracts | 302 |
| Contract files contributing tools | 81 |
| Distinct families | 69 |
| Historical snapshots reconciled | 298 |
| Snapshot-only tools | 0 |
| Source-only tools | 4 (`audit_residual_unknowns`, `investigate_feature`, `prepare_bounded_process_capture`, `trace_crash`) |
| Read-only / elevated / critical risk | 160 / 106 / 36 |
| Catalog source files under `src/` (all types) | 6,069 |

Every tool record includes: original name, canonical ID (`nexus.re.<name>`),
source path, family, description, input/output schema, effects (read/write,
network, process, destructive, device), risk level, required permissions,
providers, host OS, license (`MIT`), source repository/commit/version,
source excerpt SHA-256, artifact formats and integration status.

Only independently usable tool contracts are counted. Documentation examples,
test fixtures, helper functions and internal methods are excluded.

## Registry placement

- **Global — VERIFIED (6)**: `inspect_binary_layout`, `inspect_binary_hardening`,
  `inspect_byte_entropy`, `list_strings`, `search_strings`, `inspect_api_contract`.
  All are bounded NEXUS-native parsers; self-tests passed; approved + verified +
  active + execution enabled.
- **Temporary — PROVIDER_UNAVAILABLE (114)**: at least one required provider is
  missing or blocked.
- **Temporary — PENDING_VERIFICATION (182)**: provider is built-in or currently
  available-unverified, but no verified NEXUS adapter and compatibility tests
  exist yet.
- **Quarantine (0)**.

Temporary records are `UNTRUSTED`, non-public and non-executable. Presence in
the catalog never implies availability or verification.

## Verified Global adapters

| Tool | Inputs | Output highlights | Risk | Required permissions |
| --- | --- | --- | --- | --- |
| `inspect_binary_layout` | `path` (absolute local file) | format (ELF32/64, PE32/64, Mach-O), headers, sections/segments, SHA-256, size | elevated | `tools:read`, `reverse_engineering:execute` |
| `inspect_binary_hardening` | `path` | static hardening flags (PIE, NX/DEP, RELRO, canary, ASLR flags), format | read-only | `tools:read` |
| `inspect_byte_entropy` | `path`, `window_bytes` (bounded) | overall/window Shannon entropy, high-entropy windows, SHA-256, size | read-only | `tools:read` |
| `list_strings` | `path`, `min_length`, `limit` (bounded) | bounded printable strings with secret redaction flags | read-only | `tools:read` |
| `search_strings` | `path`, `query`, `regex`, `limit` | literal/regex matches against redacted strings with bounded pattern | read-only | `tools:read` |
| `inspect_api_contract` | `spec_json` or `path` (no URL) | title, version, endpoint count, methods, operation IDs, schemas summary; `external_network_used=false` | read-only | `tools:read` |

## Search and discovery

Python:

```python
from engines.reverse_engineering.catalog import search_catalog
search_catalog(query="decompile", provider="ghidra", family="official")
search_catalog(artifact_format="apk", include_provider_status=True)
```

MCP:

```json
{"tool": "nexus_reverse_engineering_catalog", "arguments": {"query": "strings", "provider": "nexus-native", "page_size": 25}}
```

Also use `nexus_discover_tools` with `provider`, `family` or `artifact_format`
filters for registry-backed discovery.

HTTP:

```text
GET /api/v1/reverse-engineering/catalog?query=strings&provider=nexus-native&page_size=25
```

Pagination is bounded (`page_size` max 200 for catalog search; registry
discovery max 200). Exact complete records, including schemas and source
hashes, are in the JSON inventory. Full family/provider/status table for all
302 tools: `reports/mission28/01_COMPLETE_REA_TOOL_INVENTORY.md`.
