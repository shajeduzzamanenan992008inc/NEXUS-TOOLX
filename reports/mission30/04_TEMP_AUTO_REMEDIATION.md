# Mission 30 — Temp Registry Autonomous Auto-Fix Loop

## 3.1 Internal AI Remediation

The Central AI Orchestrator assigns specialist agents for tools that fail ordinary
testing but have not triggered quarantine-level security conditions.

### Specialist Agent Roster (12 profiles, from `engines/autonomous/specialists.py`):

| Agent | Task |
|---|---|
| Code Analysis Agent | Inspect code structure, detect patterns, identify violation roots |
| Schema Repair Agent | Fix JSON Schema contract errors; validate against tool contract |
| MCP Compatibility Agent | Verify MCP protocol compliance; correct method signatures |
| Dependency Repair Agent | Resolve missing dependencies, update version pins |
| Tool Builder Agent | Generate new NEXUS-native adapter implementations |
| Code Repair Agent | Apply targeted bug fixes to source code |
| Testing Agent | Design and run unit/functional tests for the proposed fix |
| Security Review Agent | Inspect patch for security regressions; verify no new attack surface |
| Benchmark Agent | Run performance/latency benchmarks; compare before/after |
| Registry Intelligence Agent | Compare against existing Global implementations; check dedup |
| Documentation Agent | Update tool documentation to reflect changes |
| Learning & Evaluation Agent | Collect remediation trace for verified self-learning |

Each agent receives a structured task containing:
- Tool ID and immutable source version.
- Full failure report (all 16 check categories that failed).
- Relevant code and contracts (input/output schemas, AST analysis).
- Reproduction steps (minimal reproducer, test case).
- Expected behavior (per tool contract).
- Applicable security and compatibility constraints.

**Execution flow**: Offline AI is the first line of remediation. If the defined
failure threshold is reached, a `DELEGATE_TO_AGENT` task is created and assigned
to a configured AI provider or authorized external agent.

## 3.2 Hybrid Offline + Online AI Collaboration

### Offline AI (first line)

- `ProviderCoordinator` with `offline_first` policy.
- `local_deterministic` adapter used when no live provider is configured or
  available.
- All remediation work proceeds safely without external dependencies.

### Online AI providers (configured through Admin Dashboard `Add Provider`)

- OpenAI, Anthropic, OpenRouter, other compatible APIs, custom OpenAI-compatible endpoints.
- Used for: complex root-cause analysis, difficult code repairs, ambiguous schema
  and compatibility problems, independent technical reviews, difficult comparisons
  and optimization, low-confidence remediation.
- **Capability-based provider routing**: do not send secrets or sensitive data to
  online providers.
- **Provider unavailability handling**: when a provider is unavailable, credits are
  exhausted or rate limits are reached:
  - Continue safe work with Offline AI.
  - Save the current checkpoint.
  - Mark unresolved work as `PENDING_PROVIDER` or `BLOCKED`.
  - Resume when capacity becomes available.
  - **Never** fabricate successful verification.

### Policy modes (from `engines/mission30/providers.py`):

| Mode | Behavior |
|---|---|
| `offline_first` | Offline AI first; online only if offline fails and provider available |
| `local_only` | Deterministic local adapter only; no online providers used |
| `hybrid` | Offline AI first; online AI assists complex cases; failover on exhaustion |
| `external_only` | Online AI required; offline fallback not used |

## 3.3 Self-Creation First and Delegation

### Preserve existing NEXUS requirement:

1. **Attempt to solve** the problem with the Internal AI Tool Builder and
   available specialist agents (offline first).
2. If the **defined failure threshold** is reached, create a structured
   `DELEGATE_TO_AGENT` task.
3. Assign it to a suitable configured AI provider or authorized external agent.
4. Collect the proposed patch and reasoning.
5. **Independently inspect and verify** the patch — do NOT trust AI-generated
   claims as verification evidence.
6. Create a versioned patch; preserve the original source.

### Retry limits & circuit breakers

- Per-tool `max_remediation_attempts` (configurable, default 5).
- After exhaustion, tool status stays `temporary` with `REMEDIATION_FAILED`;
  escalate to Human/Admin review.
- Circuit breaker per remediation agent: if an agent consistently fails
  ( > 3 attempts ), it is marked unavailable for a cooling-off period.
- Manual intervention state: `REMEDIATION_PENDING` — admin must review.

**Key modules**: `engines/mission30/remediation.py` (`AutonomousRemediationService`),
`engines/autonomous/providers.py` (`ProviderCoordinator`),
`engines/mission30/learning.py` (`VerifiedLearningService`)

## 3.4 Patch and Re-Test

Every remediation must produce:

- **Versioned patch**: git-style diff or JSON patch document; original source
  preserved unchanged.
- **Root cause and proposed fix**: documented in `remediation_cases` table.
- **Static analysis pass**: `CandidateVerifier` re-runs on patched code.
- **Security checks pass**: `SecurityIntelligenceEngine.scan_payload()` +
  AST analyzer on patched code.
- **Unit/functional tests pass**: applicable tests re-executed.
- **Compatibility tests pass**: MCP protocol compatibility re-validated.
- **Regression tests pass**: existing test suite re-run.
- **Independent security review**: separate reviewer approves the patch.

### Promotion flow (if all mandatory gates pass):

1. Duplicate detection + benchmarking (Phase 6).
2. Admin policy and approval requirements (ALL Allow → auto-promote; Ask →
   admin approval via `POST /api/v1/ingestion/approve`).
3. Promote canonical verified implementation to **Global Registry**.
4. Record verified trace in self-learning dataset (Phase 7).

### If verification fails:

- Keep the tool in **Temporary Registry**.
- Record the new failure report (updated `failure_reason`, new attempt timestamp).
- Continue remediation within configured retry and resource limits.
- Escalate to Human/Admin review when `max_remediation_attempts` exhausted.
- **Prevent endless repair loops**: circuit breakers + manual intervention states.

**Key modules**: `engines/mission30/remediation.py`, `engines/mission30/learning.py`,
`engines/mission30/ingestion.py` (5-stage pipeline), `registry/registries.py`
(`RegistryStructureService`)