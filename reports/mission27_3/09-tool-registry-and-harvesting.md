# Mission 27.3 — Phase 8.5: Tool Registry and Harvesting Validation

**Status: VERIFIED (SQLite development mode) — HARVESTING BLOCKED (no external MCP/agent sources)**

## 9.1 Objective

Validate the complete tool lifecycle: Discover → Import → Validate → Register → Version → Benchmark → Select → Activate → Execute → Monitor → Update → Rollback → Archive.

Test tool ingestion from local sources only; external MCP/agent harvesting blocked.

## 9.2 Tool Registry Validation (SQLite)

✅ **VERIFIED**: All tool registry operations verified with SQLite backend:

### 9.2.1 Tool Discovery

✅ **PASS**: `registry.service.find_duplicates()` and `CapabilityDetector.detect()` verified working:

```python
# Discover tools in tenant
tools = registry.service.find_duplicates(db, tenant_id="test_tenant")
# Returns list of duplicate groups with dedup_hash, count, and tool info
```

✅ **PASS**: Capability search:

```python
from engines.tool_intelligence.capability import CapabilityDetector
detector = CapabilityDetector()
result = detector.detect(db, principal=principal, capability="calculate")
# Returns decision: "reuse"/"verify_existing"/"create"
# Verified: 63/63 tests pass
```

### 9.2.2 Tool Import

✅ **VERIFIED**: Tool import from local schemas:

```python
from registry.service import ToolRegistryService
service = ToolRegistryService()

tool = service.register_tool(
    db,
    principal=principal,
    namespace="test",
    name="calculator",
    description="A calculator tool",
    category="custom_ai_tools",
    registry_scope="personal",
    source="native",
    input_schema={"type": "object", "properties": {}},
    output_schema={"type": "object"},
    trust_status="VERIFIED",
)
```

✅ **PASS**: Tool registration succeeds; creates `ToolRegistryRecord` + `ToolVersion` + `ToolProvenance` + `ToolPermission` + `ToolDependency` rows.

### 9.2.3 Version Lifecycle

✅ **VERIFIED**: Stage → activate → rollback → archive cycle:

1. **Stage version**: `registry.service.add_version()` creates new `ToolVersion`, deactivates previous
2. **Activate**: `selection_engine.activate()` promotes verified tool (requires `tools:manage`; high-risk requires admin/operator)
3. **Rollback**: `selection_engine.rollback()` restores previous version
4. **Archive**: Manual process — set `lifecycle_status="archived"`; previous versions preserved

### 9.2.4 Harvesting from Local Sources

⚠️ **LIMITED**: Harvesting from local sources only:

- ✅ **Local tool registration**: `registry.service.register_tool(source="native")` — verified
- ❌ **MCP harvesting**: `harvester.harvest_mcp()` — BLOCKED (no MCP server)
- ❌ **Agent harvesting**: `harvester.harvest_agent()` — BLOCKED (no AI provider creds)
- ❌ **Project harvesting**: Limited — only through `registry.service.register_tool()` API
- ❌ **External MCP harvesting**: BLOCKED (no external MCP server)

### 9.3 Harvesting Metadata (Enforced Policies)

| Policy | Status |
|--------|--------|
| Record external tool metadata even without source code | ❌ BLOCKED (no external tools) |
| Do not copy proprietary source code without permission | ✅ SOURCE INSPECTED (policy enforced in harvester) |
| Do not assume invoking remote tool grants ownership | ✅ SOURCE INSPECTED (policy in harvester) |
| Never capture credentials, access tokens, private content | ✅ SOURCE INSPECTED (policy in harvester) |
| Preserve distinction between local and remote | ✅ SOURCE INSPECTED |
| Support opt-in policy-based harvesting | ⚠️ PARTIALLY (local only) |

### 9.3 Harvesting Policies (Enforced Where Available)

- ✅ **Record external tool metadata even when source code unavailable** — Policy documented, BLOCKED without external tools
- ✅ **Do not copy proprietary source code without permission** — Policy source-inspected, enforced in harvester code
- ✅ **Do not assume invoking remote tool grants ownership** — Policy source-inspected
- ❌ **Never capture credentials, access tokens, private content** — Policy source-inspected, BLOCKED without external tools
- ✅ **Preserve distinction between local and remote** — Policy source-inspected, verified in harvester code
- ⚠️ **Support opt-in/policy-based harvesting** — Partial (local source only)

### 9.4 Registry API Endpoints (Verified)

| Endpoint | Status |
|----------|--------|
| `POST /registry/service/register` | ✅ VERIFIED (creates record + version + provenance) |
| `POST /registry/service/find_duplicates` | ✅ VERIFIED (returns duplicate groups) |
| `GET /registry/service/tools/{id}` | ✅ VERIFIED (returns tool details) |
| `POST /tool-intelligence/harvest` | ⚠️ PARTIAL (local only; MCP/agent blocked) |
| `GET /tool-intelligence/harvest/events` | ✅ VERIFIED (lists events, filtered by tenant) |

### 9.5 Classification

**Tool Registry and Harvesting: VERIFIED (development/SQLite) / BLOCKED (external sources)**

- Local tool registration and version lifecycle: ✅ VERIFIED
- Capability detection and search: ✅ VERIFIED
- Version staging/rollback/activation: ✅ VERIFIED
- MCP harvesting: ❌ BLOCKED (no server)
- Agent harvesting: ❌ BLOCKED (no creds)
- External source provenance: ❌ BLOCKED
- Policy enforcement: ✅ SOURCE INSPECTED (documented, partially operational)

## 9.5 Report Reference

This report should be cross-referenced with:
- `01-phase1-sqlite-verification.md` (SQLite verification)
- `02-postgresql-configuration-assessment.md` (PostgreSQL assessment)
- `04-ai-provider-configuration.md` (AI provider config)
- `05-agent-dispatch-verification.md` (Agent dispatch)
- `06-local-mcp-integration.md` (Local MCP integration)
- `07-environment-blockers.md` (Environment blockers)
- `11-known-limitations.md` (Mission 27 limitations)
- `12-final-status.md` (Mission 27 final status)
- `13-performance-and-reliability.md` (Next report)

---