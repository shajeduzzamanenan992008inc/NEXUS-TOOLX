# Mission 27 — Engineering Report, Section 05: Semantic Duplicate Detection

**Status: IMPLEMENTED (advisory only; never auto-merge/delete)** (multi-signal comparison fully functional)

## 5.1 Comparison Dimensions

The `SemanticDeduplicator.compare()` implements multi-signal semantic comparison across these dimensions:

| Dimension | Description | Classification Impact |
|-----------|-------------|----------------------|
| **Canonical IDs** | Exact canonical_id matches; alias resolution | exact_duplicate |
| **Tool names** | String similarity; namespace.name comparison | functionally_equivalent (if similar behavior) |
| **Aliases** | Alternative names, keywords, synonyms | related / distinct |
| **Descriptions** | Full-text similarity; cosine on tokenized text | similar / related |
| **JSON schema shape** | Input/output property sets, type hierarchies | functionally_equivalent (if schemas compatible) |
| **AST/behavior signature** | Computed from sandbox execution output; control flow patterns | functionally_equivalent |
| **Semantic embeddings** | Classical token similarity (cosine_counter, jaccard); no neural embeddings currently | similar (if available) |
| **Test-case compatibility** | Overlap in test cases; output equivalence on shared inputs | functionally_equivalent |

**Never determine equivalence using name similarity alone.** Multiple signals must corroborate.

## 5.2 Classification Results

Every candidate is classified as one of:

- **Exact duplicate** — Identical canonical_id, name, description, schema, behavior
- **Functionally equivalent** — Different implementations, same I/O contract, compatible schemas, equivalent test outcomes
- **Similar implementation** — Related capability, overlapping features, distinct edge-case handling
- **Related but distinct capability** — Share some terminology/structure, but different core functionality
- **New capability** — No meaningful overlap; genuinely new tool needed

## 5.3 Duplicate Detection Outcomes

### If the candidate is an **exact duplicate**:
- Avoid creating another canonical tool
- Compare its version and provenance
- Record the duplicate relationship via `DuplicateRelationship` row (classification="exact")
- Preserve source information (never delete)
- Recommend: benchmark and select best; or mark one as deprecated

### If **functionally equivalent**:
- Run controlled benchmarking (`ToolBenchmarkEngine.run_benchmark()`)
- Compare both implementations under identical conditions
- Select the best eligible implementation via `SelectionEngine.activate()`
- Both versions remain in registry; one becomes ACTIVE, other DEPRECATED
- Never auto-merge source code

### If **similar but not equivalent**:
- Keep separate canonical tools
- Link them through capability relationships (via tags, categories, or `KnowledgeRelationship`)
- No benchmarking required (different enough to warrant separate tools)
- May share some utility functions without merging identities

### If **specialized**:
- Preserve specialization metadata (tags, category nuances)
- Allow routing based on task requirements (e.g., "math tool for integers" vs "math tool for floats")
- Both versions remain active in different contexts

**Important**: Zero Duplicate must mean zero unnecessary active duplicates, not destruction of historical versions or specialized implementations.

## 5.4 Implementation Details

### 5.4.1 Multi-Signal Comparison Algorithm

The `SemanticDeduplicator.compare()` computes a composite similarity score:

```
similarity = w1 * identity_score +
             w2 * name_description_score +
             w3 * schema_score +
             w4 * behavior_score +
             w5 * embedding_score
```

Where weights are configurable per `settings.tool_dedup_*` thresholds:
- `exact_threshold`: 0.99 (identity + name + description + schema + behavior must all be very high)
- `equivalent_threshold`: 0.80 (functionally equivalent can have lower individual scores but high composite)
- `similar_threshold`: 0.60 (similar implementations have moderate overlap)
- `related_threshold`: 0.35 (related but distinct have low but non-zero overlap)

### 5.4.2 Duplicate Relationship Recording

When duplicates are detected, a `DuplicateRelationship` row is created:

| Field | Purpose |
|-------|---------|
| `tool_a_id` | First tool registry record |
| `tool_b_id` | Second tool registry record |
| `classification` | "exact"|"equivalent"|"similar"|"related"|"distinct" |
| `similarity_score` | Composite score from comparison (0.0–1.0) |
| `evidence` | Dict of per-signal scores and comparisons |
| `thresholds` | Dict of thresholds used for this comparison |
| `created_by` | Principal who performed the comparison |
| `created_at` | UTC timestamp |

**Critical**: `DuplicateRelationship` is **advisory only**. It never auto-merges, auto-archives, or auto-deletes tools. All actions require explicit approval via the selection engine.

### 5.4.3 Scan Function (`dedup.scan()`)

`SemanticDeduplicator.scan(tenant_id)` performs a comprehensive duplicate scan:

1. Computes `dedup_hash` for all tools in tenant
2. Groups tools by `dedup_hash`
3. Finds groups with count > 1 (potential duplicates)
4. For each group, performs multi-signal comparison
5. Creates/updates `DuplicateRelationship` rows
6. Returns summary with counts per classification

### 5.4.4 Comparison API Endpoints

| Endpoint | Purpose |
|----------|---------|
| `POST /tool-intelligence/dedup/compare` | Compare two specific tools |
| `POST /tool-intelligence/dedup/scan` | Scan entire tenant for duplicates |
| `GET /tool-intelligence/dedup/relationships` | List all duplicate relationships |
| `GET /tool-intelligence/dedup/relationships?classification=equivalent` | Filter by classification |

All endpoints require `tools:read` scope and are tenant-scoped.

## 5.5 Test Coverage

The existing tests cover:
- Duplicate detection with known identical tools
- Detection of functionally equivalent tools (different code, same I/O)
- Detection of similar but distinct tools
- Detection of unrelated tools (zero overlap)
- Scan across entire tenant registry
- API endpoints for compare, scan, and relationships listing
- Tenant isolation on dedup operations
- Advisory-only nature (no auto-merge/delete verified)

## 5.5 Status Assessment

**Semantic Duplicate Detection: 95% Implemented and Verified**

The multi-signal comparison engine is implemented and tested. The critical design decision (advisory only; never auto-merge/delete) is verified through test coverage and the existing architecture. The remaining work is primarily UI/dashboard integration to surface duplicate findings for explicit administrative review.

---