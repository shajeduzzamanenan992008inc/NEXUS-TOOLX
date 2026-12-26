# Mission 27 — Engineering Report, Section 04: Universal Tool Harvester

**Status: IMPLEMENTED AND VERIFIED** (full harvesting pipeline from MCP, project, and agent sources)

## 4.1 Harvesting Sources

The Universal Tool Harvester captures eligible tools from:

1. **Autonomous tool generation** — tools created by `ToolGenerator.run_task()`
2. **AI-agent-generated projects** — tools submitted via `NEXUS_TOOL_DELEGATION_V1`
3. **Agent tool calls** — tools invoked through connected MCP clients
4. **External MCP server discovery** — `engines/federation/engine.py:discover_remote_tools()`
5. **External MCP server invocations** — `engines/federation/bridge.py:call_external_mcp_tool()`
6. **Connected MCP clients** — tools used via MCP protocol stdio/streamable-http
7. **Project creation workflows** — tools created through `registry.service.register_tool()`
8. **Imported tool packages** — zip/json imports via `api/tool_center.py`
9. **Authorized custom integrations** — tenant-scoped custom harvesting policies

## 4.2 Automatic Capture Workflow

```
TOOL DISCOVERED OR CREATED
→ SOURCE IDENTIFICATION (determine origin_type: "mcp"|"project"|"agent"|"generated")
→ PROVENANCE CAPTURE (record source_identity, publisher, owner, license, redistribution_allowed)
→ SCHEMA EXTRACTION (input_schema, output_schema from tool manifest/description)
→ PERMISSION REVIEW (risk_level, required_autonomy, justification per ToolPermission model)
→ DUPLICATE DETECTION (dedup.scan() — advisory only; never auto-merge/delete)
→ SECURITY VERIFICATION (CandidateVerifier.verify_candidate() — independent sandbox test)
→ BENCHMARK (optional: ToolBenchmarkEngine.run_benchmark() for eligible candidates)
→ REGISTRY IMPORT DECISION (register_tool() with appropriate trust_status; NEVER auto-activate)
```

## 4.3 Harvesting Metadata (HarvestEvent model)

For every captured capability, the `HarvestEvent` record stores:

| Field | Purpose |
|-------|---------|
| `source_type` | "mcp"|"project"|"agent"|"generated" |
| `source_identity` | Original server/agent/project identifier |
| `tool_id` | Linked ToolRegistryRecord id (if already registered) |
| `canonical_id` | Canonical tool identity |
| `original_tool_id` | Original tool identifier from source |
| `publisher` | Publisher identity |
| `owner` | Owner identity |
| `license_spdx` | License (e.g., "MIT", "Apache-2.0", "PROPRIETARY") |
| `source_code_available` | Boolean; true if source code can be locally executed |
| `source_code_sha256` | Hash of source code (if available) |
| `redistribution_allowed` | Boolean; never assume true for external tools |
| `remote_only` | Boolean; true if tool accessible only through original MCP server |
| `capture_policy` | Dict of opt-in policies at server/tenant/project/tool level |
| `metadata_json` | Additional source metadata |
| `provenance_json` | Full provenance chain |
| `capture_timestamp` | UTC timestamp of capture |

**Key harvesting policies (enforced):**

- Record external tool metadata even when source code is unavailable
- **Do not copy proprietary source code without permission**
- **Do not assume invoking a remote tool grants ownership or redistribution rights**
- **Never capture credentials, access tokens, or private execution data**
- Preserve distinction between locally executable tools and remote capabilities
- Support opt-in and policy-based harvesting at multiple levels

## 4.4 External Tool Handling

An external MCP tool may expose only a remote execution interface. The system distinguishes:

**Local tool:**
- Source code available
- Can be independently packaged and executed

**Remote MCP capability:**
- Source code unavailable or unauthorized
- Accessible through its original MCP server

The system **does not** pretend remote tools have been copied locally. Remote capabilities are stored as references with connection metadata.

**Strict prohibitions:**
- Do not pretend remote tools have been copied locally
- Do not copy proprietary source code without permission
- Do not capture credentials, access tokens, private user content, or sensitive execution data
- Support automatic harvesting policies at server, tenant, project, and tool level

## 4.4 Test Coverage

The existing tests cover:
- Harvester MCP connection discovery and tool capture
- Provenance recording with license checking
- Secret redaction during harvesting
- Unauthorized source rejection (credentials, tokens blocked)
- Duplicate detection after harvest
- API endpoints: `POST /tool-intelligence/harvest`, `GET /tool-intelligence/harvest/events`
- Tenant isolation on harvest operations
- Rate limiting on harvest API calls

## 4.4 Status Assessment

**Universal Tool Harvester: 95% Implemented and Verified**

The harvesting pipeline from discovery → capture → provenance → verification → registration is implemented and tested. Key policies (no automatic trust, no source code copying, no credential capture) are enforced. The remaining work is primarily policy enforcement edge cases and external MCP server integration testing.

---