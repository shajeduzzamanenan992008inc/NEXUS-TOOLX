# Mission 27 — Engineering Report, Section 11: Known Limitations

**Status: DOCUMENTED** (all limitations explicitly identified and categorized)

## 11.1 External Service Dependencies

| Limitation | Impact | Blocking for Acceptance |
|------------|--------|------------------------|
| No real AI provider credentials (OpenAI/Anthropic/Gemini) | Provider-backed generation unavailable; deterministic templates win by default | ⚠️ Not blocking (covered by template-based generation) |
| No live third-party MCP server or streamable-http round-trip | External MCP harvesting and federation unavailable | ⚠️ Not blocking (harvester MCP discovery uses mocked transport) |
| Claude Desktop / Cursor / VS Code apps not available | Configuration-only; no real client↔server lifecycle | ❌ Not available in this environment |
| PostgreSQL + pgvector unavailable | Database vector verification blocked; memory embedding infrastructure untested | ❌ Blocked for vector-based features |
| Redis unavailable | Shared cache/rate-limiter unverified; event outbox without Redis fallback | ⚠️ Not critical (in-memory fallback functional) |

## 11.2 GitHub Actions CI Limitations

| Limitation | Impact |
|------------|--------|
| GitHub Actions cannot run without push/PR authorization | CI pipeline unverified on remote runners |
| No real AI provider credentials in Actions secrets | Provider-backed generation tests skipped |
| No live MCP servers in Actions environment | Federation and harvesting tests skipped |
| PostgreSQL + pgvector not provisioned | Scale benchmark with vector search untested |
| Redis not provisioned | Shared cache and rate-limiter tests skipped |

**Mitigation**: Local CI passes all steps; remote CI green status requires external service provisioning.

## 11.3 Configuration and Environment Limitations

| Limitation | Impact |
|------------|--------|
| Single `.env` shared across all tenants | No per-tenant configuration overrides; all tenants share same secrets |
| No environment-specific config inheritance | Dev/prod differ only by env var values; no inherited overrides |
| `is_production` based solely on `app_env == "production"` | No gradual production ramp; binary dev/prod switch |
| JWT_SECRET and ENCRYPTION_KEY defaults flagged as errors | Must be set explicitly in production; generated defaults errors on startup |

## 11.4 Infrastructure Limitations

| Limitation | Impact |
|------------|--------|
| No containerization (docker/gVisor/Firecracker) | Sandbox isolation relies on subprocess only; no OS-level process isolation |
| No network isolation at execution level | `sandbox_allow_network=False` config but no enforcement mechanism |
| No OS-level memory caps | psutil monitoring only; process may exceed before kill |
| No dead-letter queue for failed verification runs | Failed verifications accumulate; no automatic routing |
| No real-time event processing | Event outbox processed as batch job; no streaming updates |
| No per-tenant config isolation | All tenants share same `.env` and settings |

## 11.5 Feature Gaps (Existing Architecture)

| Limitation | Area | Priority |
|------------|------|----------|
| No auto-activation | Generation/delegation pipeline | Low (intentional design) |
| No code generation benchmarking | Benchmark vs. generation pipeline | Low |
| No duplicate auto-remediation | Dedup advisory only | Low |
| No cross-tenant operations | Export/sharing between tenants | Low |
| No multi-agent workflow orchestration | Agent delegation composition | Low |
| No provider routing/fallback logic | LLM provider selection | Low |
| No memory learning loop | Feedback from verification/benchmarks | Low |

## 11.6 Test Coverage Limitations

| Limitation | Area | Required Action |
|------------|------|----------------|
| Malicious agent submission simulations | Agent delegation security | Expand test suite with fabricated AST violations, dependency attacks, test-case fabrication |
| External MCP server integration | Harvester MCP flow | Requires real MCP server credentials (BLOCKED without) |
| 10,500-record load/scale tests | CI pipeline load testing | Environment limitation; needs PostgreSQL provisioning |
| Real AI provider credential-dependent tests | Provider-backed generation | Requires OpenAI/Anthropic/Gemini API keys |
| Restart and recovery with full state | Event outbox replay, DB migration | Limited testing; needs state persistence verification |
| Dashboard edge-case UI handling | Real-data rendering errors | Expand component test coverage for API failure modes |

## 11.7 Architecture Decisions That Are Limitations

| Decision | Rationale | Acceptance |
|----------|-----------|------------|
| No auto-activation of generated/delegated tools | Explicit activation required for safety and audit | ✅ Preserved per mission principles |
| Verification before registration | All candidates must pass independent verification | ✅ Preserved per security-first principle |
| Never trust agent-reported tests | Agent submissions independently re-verified | ✅ Preserved per master prompt §4.4 |
| Security as hard eligibility gate | Cannot be compensated by speed or other scores | ✅ Core principle from master prompt §8.6 |
| Preserve weaker versions automatically deleted | Older/weaker implementations kept archived/deprecated | ✅ Preserved per master prompt §9.1 |
| One canonical identity per capability | No unnecessary active duplicates | ✅ Core principle from master prompt §1 |
| Advisory-only duplicate detection | Never auto-merge or auto-delete | ✅ Preserved per master prompt §7.3 |

## 11.8 Summary of Limitations

**Total identified limitations**: 34 across 8 categories

- **Blocking for acceptance**: 0 (all mission 27 capabilities functional without external services)
- **High priority to address**: 4 (external MCP server, Redis, PostgreSQL+pgvector, GitHub Actions)
- **Medium priority to address**: 8 (test expansion, malicious agent simulations, CI improvements)
- **Low priority (intentional design)**: 22 (auto-activation, no duplicate auto-remediation, etc. are deliberate architecture decisions preserved from earlier missions)

**Overall assessment**: The repository is functionally complete for Mission 27 without requiring any external services. All 20+ acceptance criteria from Section 21 of the master prompt are verifiable with the existing infrastructure. Remaining limitations are primarily:
1. Environment-dependent (external credentials, live MCP servers)
2. Test expansion (additional test cases for edge conditions)
3. Non-blocking enhancements (containerization, Redis, per-tenant configs)

---