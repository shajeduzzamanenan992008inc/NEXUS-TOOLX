# NEXUS MCP Usage for Reverse Engineering

The existing NEXUS Python MCP gateway (`integrations/mcp_server.py`) is the
only user-facing MCP interface. Do not configure an external REA MCP server or
`npx rea-agents` in MCP client settings.

## MCP tools added by Mission 28

| MCP tool | Purpose | Required scope |
| --- | --- | --- |
| `nexus_reverse_engineering_providers` | Provider availability, versions, reasons, host compatibility and install guidance | `tools:read` |
| `nexus_reverse_engineering_catalog` | Search catalog by query, family, provider, artifact format; paginated/bounded | `tools:read` |
| `nexus_re_inspect_binary_layout` | Verified native PE/ELF/Mach-O layout inspection | `tools:execute`, `reverse_engineering:execute` |
| `nexus_re_inspect_binary_hardening` | Verified native hardening flag inspection | `tools:execute`, `tools:read` |
| `nexus_re_inspect_byte_entropy` | Verified native Shannon entropy windows | `tools:execute`, `tools:read` |
| `nexus_re_list_strings` | Bounded string listing with secret redaction | `tools:execute`, `tools:read` |
| `nexus_re_search_strings` | Literal/regex search over redacted strings | `tools:execute`, `tools:read` |
| `nexus_re_inspect_api_contract` | Inline/local OpenAPI JSON/YAML inspection without network | `tools:execute`, `tools:read` |

`nexus_discover_tools` now also accepts `provider`, `family` and
`artifact_format` filters.

## Discovery examples

Search NEXUS registry (Global only for normal execution):

```json
{
  "tool": "nexus_discover_tools",
  "arguments": {"provider": "nexus-native", "family": "native", "page_size": 20}
}
```

Search the full REA-derived catalog:

```json
{
  "tool": "nexus_reverse_engineering_catalog",
  "arguments": {"query": "strings", "provider": "nexus-native", "page_size": 25}
}
```

List provider health:

```json
{"tool": "nexus_reverse_engineering_providers", "arguments": {}}
```

Catalog items include `provider_availability`, `side_effect_warnings`,
`artifact_formats`, `required_permissions`, `risk_level`, version/license
metadata and integration provenance. A catalog entry that is not in the Global
Registry is not executable.

## Execution examples

Read-only native tool (Developer role with `tools:execute`):

```json
{"tool": "nexus_re_inspect_byte_entropy", "arguments": {"path": "C:/samples/app.bin", "window_bytes": 4096}}
```

Elevated native tool (requires `reverse_engineering:execute`):

```json
{"tool": "nexus_re_inspect_binary_layout", "arguments": {"path": "C:/samples/app.exe"}}
```

Inline API contract inspection (no URL accepted):

```json
{
  "tool": "nexus_re_inspect_api_contract",
  "arguments": {"spec_json": "{\"openapi\":\"3.0.0\",\"info\":{\"title\":\"Demo\",\"version\":\"1\"},\"paths\":{}}"}
}
```

Executions return a JSON envelope with `execution_id`, `canonical_id`,
`status` (`success`/`failed`), `output`, `error`, `sandbox_mode` and
`duration_ms`. Errors are structured; validation/security/RBAC failures fail
closed. Audit records are written to the NEXUS database.

## HTTP equivalents

- `GET /api/v1/reverse-engineering/providers`
- `GET /api/v1/reverse-engineering/catalog`
- `POST /api/v1/tools/{tool_id}/execute` with `{"params": {...}}`

All require a NEXUS bearer token and scoped principal.

## Global Registry policy

Only the six independently verified native tools are Global (`APPROVED` +
verified + active + execution enabled). All other cataloged REA tools stay in
Temporary with `execution_status=disabled` and are not executable through MCP,
HTTP, or direct registry lookup. Admin approval and verification gates are
required before any promotion; no bulk promotion is performed.

## Deprecated REA MCP client

`actions/rea_mcp_client.py` remains only as a fail-closed compatibility stub.
Its `start()` returns `False`, `is_alive()` returns `False`, and `call_tool()`
returns a deprecation error. It never spawns `npx`, never performs an MCP
handshake and never connects to an external REA server. Use the NEXUS tools
above instead.
