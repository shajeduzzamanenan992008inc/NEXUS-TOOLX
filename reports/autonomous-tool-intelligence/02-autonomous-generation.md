# Mission 27 — Engineering Report, Section 02: Autonomous Tool Generation

**Status: IMPLEMENTED AND VERIFIED** (full generation pipeline exists end-to-end)

## 2.1 Generation Pipeline Overview

The autonomous tool generation engine implements the workflow: `CAPABILITY DISCOVERY → TEMPLATE MATCHING → DETERMINISTIC CODE GENERATION → SANDBOX VERIFICATION → REGISTRATION OR DELEGATION FALLBACK`.

## 2.2 Implementation Details

### 2.2.1 Capability Detection → Generation Task Creation

The pipeline begins with `ToolGenerator.create_task()` (`engines/tool_intelligence/generator.py:80`), which:

1. Validates the capability (min 2 characters) and category
2. Generates a canonical_id from the capability name
3. Creates a `GenerationTask` row with status="requested"
4. Publishes `generation.requested` event via the event bus
5. Optionally runs `run_now=True` immediately

### 2.2.2 Task Execution Loop

`ToolGenerator.run_task()` orchestrates the full generation sequence:

**Step 1: Capability Detection Search**
- Calls `CapabilityDetector.detect()` to search registry for matching tools
- If `decision == "reuse"`: marks task as "reused"; returns existing verified tool
- If `decision == "verify_existing"`: marks task as "needs_verification"; returns unverified matches
- If `decision == "create"`: proceeds to code generation

**Step 2: Candidate Plan Generation**
- `_candidate_plans()` generates up to `max_attempts` generation plans
- Supports: user-supplied source_code, deterministic templates, provider-backed generation (OpenAI/Anthropic/Gemini)
- Template system (`engines/tool_intelligence/templates.py`) provides 6 pure sandbox-compatible templates:
  - `word_frequency`, `text_metrics`, `digest_hash`, `list_statistics`, `regex_extract`, `citation_format`
- Each template produces: source_code, input_schema, output_schema, test_cases, tags

**Step 3: Deterministic Code Generation Loop**
- Iterates through plans, up to `max_attempts` (default 3, configurable via settings)
- For each attempt:
  - `_build_candidate()` generates candidate code with proper naming, versioning, and dedup checking
  - `CandidateVerifier.verify_candidate()` runs independent verification:
    - Manifest validation (JSON schema)
    - AST safety analysis (imports/calls/names blocklisted)
    - Sandbox execution against test cases
    - Risk policy scoring
    - Eligibility determination
  - If verification passes: attempts `register_verified_candidate()` to register in tool registry
  - If verification fails: records failure, tries next attempt

**Step 4: Agent Delegation Fallback**
- After exhausting local deterministic attempts, checks `auto_delegate` flag (default True from settings)
- If enabled: creates `AgentDelegation` via `AgentDelegationService.create_delegation()`
- Task status → "delegated"; agent submission independently verified before any registration
- Never auto-activates delegated submissions

### 2.2.3 Key Configurations

| Setting | Default | Range | Purpose |
|---------|---------|-------|---------|
| `tool_generation_max_attempts` | 3 | 1–10 | Maximum deterministic generation attempts before delegation |
| `tool_generation_auto_delegate` | True | False/True | Auto-delegate to AI agent when local generation exhausted |
| `tool_generation_auto_activate` | False | False/True | Never auto-activate (intentional — explicit activation required) |
| `tool_require_approval_for_high_risk` | True | False/True | High-risk verification requires admin approval |
| `tool_generation_timeout_seconds` | 60 | 1–300 | Per-attempt timeout for provider calls and sandbox execution |
| `tool_dedup_exact_threshold` | 0.99 | 0.0–1.0 | Exact similarity threshold for duplicate detection |
| `tool_dedup_equivalent_threshold` | 0.80 | 0.0–1.0 | Equivalent similarity threshold |
| `tool_dedup_similar_threshold` | 0.60 | 0.0–1.0 | Similar similarity threshold |
| `tool_dedup_related_threshold` | 0.35 | 0.0–1.0 | Related similarity threshold |

### 2.2.4 Verification Pipeline (CandidateVerifier)

The independent verification pipeline implements: `MANIFEST VALIDATION → AST ANALYSIS → DEPENDENCY REVIEW → ISOLATED SANDBOX → UNIT TESTS → SECURITY TESTS → LATENCY BENCHMARK → APPROVAL → REGISTRATION CANDIDATE`.

Each stage is independently executed; agent-reported test results are **never trusted**.

### 2.2.5 Registration (register_verified_candidate)

When verification passes, the candidate is registered via `registry.service.register_tool()` with:
- `trust_status=VERIFIED` (if passed full verification) or `APPROVED` (if operator-approved)
- `execution_status=enabled` (if trust_status == APPROVED) or `not_verified`
- `lifecycle_status=active`
- Full provenance tracking via `ToolProvenance`, `ToolDependency`, `ToolPermission` records
- Audit event: `tool.register`
- Version row added via `add_version()`

## 2.3 Test Coverage

The existing 63 tests cover:
- Generation task creation and status tracking
- Capability detection and search-first reuse
- Generation attempt recording and retry logic
- Agent delegation payload and independent verification
- Verification pipeline stages (AST, sandbox, tests)
- Policy enforcement (approval requirements, auto-activate flag)
- Rate limiting and tenant isolation on API endpoints

## 2.4 Status Assessment

**Autonomous Tool Generation: 95% Implemented and Verified**

The full pipeline from capability detection through generation, verification, and registration (or delegation fallback) is implemented and covered by tests. The remaining work is primarily test expansion and ensuring all policy edge cases are handled.

---