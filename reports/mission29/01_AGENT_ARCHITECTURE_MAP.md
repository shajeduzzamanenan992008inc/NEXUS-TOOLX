# Mission 29 — 01 Agent Architecture Map

## Central orchestrator

`engines.autonomous.missions.AutonomousMissionService` is the single central orchestrator for autonomous missions. It is wired through the Admin API (`api/autonomous.py`, router prefix `/autonomous`, all endpoints Admin/Operator-only) and used by no user-facing surface.

```
                      ┌─────────────────────────────────────────────┐
                      │  AutonomousMissionService (missions.py)     │
                      │  create → initialize tasks → atomic claim   │
                      │  → per-task retry loop → checkpoint → audit │
                      └──────┬──────────┬──────────┬────────────────┘
                             │          │          │
              ┌──────────────┴──┐  ┌────┴─────┐  ┌┴──────────────────┐
              │ProviderCoordina-│  │Specialist │  │AgentDelegation-   │
              │tor (providers) │  │Executor   │  │Service            │
              │  inventory,    │  │(specialists│  │structured DELEGATE│
              │  probe_all,    │  │)           │  │_TO_AGENT fallback │
              │  select_for_task│  │            │  │                    │
              └───────┬────────┘  └────┬─────┘  └───────────────────┘
                      │                │
        models.router.engine    12 specialist profiles
        (ModelIntelligenceRouter) each: permissions[],
        models.providers.adapters task_type, timeout, max_attempts,
        (health probes)           input/output schemas
```

## Specialist roster (12, `engines/autonomous/specialists.py`)

| # | role_id | Provider required? | Dispatch handler |
|---|---|---|---|
| 1 | `chief_intelligence` | yes (LLM planning) | `AgentPlanner` → bounded plan + assignments |
| 2 | `repository_engineering` | yes | findings/defects passthrough evidence |
| 3 | `mcp_architecture` | yes | contract validation (name/schema/protocol/transport) |
| 4 | `universal_tool_harvester` | no | authorization + secret-capture rejection |
| 5 | `autonomous_tool_builder` | yes | reuse → self-create → `DELEGATE_TO_AGENT` (protocol `NEXUS_TOOL_DELEGATION_V1`) |
| 6 | `code_repair` | yes | scoped repair + regression test evidence |
| 7 | `independent_security` | yes | veto on blocking findings **or** unverified hardened sandbox |
| 8 | `functional_testing` | no | verified only when passed>0, failed=0, blocked=0 **and not mock** |
| 9 | `compatibility_agent` | no | blocked-provider detection, runtime compatibility |
| 10 | `performance_benchmark` | no | 40/25/15/10/10 weights, security hard gate, 6 outcomes |
| 11 | `registry_intelligence` | yes | canonical selection + mandatory gate checklist |
| 12 | `documentation_agent` | no | evidence classification + blocker records |

The legacy 13-profile `agents/specialists/roster.py` collaboration engine is kept unchanged for compatibility; Mission 29 specialists are a separate roster.

## Task kinds and execution paths (`missions.py`)

| task_kind | specialist default | Path |
|---|---|---|
| `rea_tool_recovery` | `compatibility_agent` | catalog lookup → provider status map → compatibility/security/functional/builder specialists → honest classification → optional delegation record → documentation evidence |
| `provider_health` | `compatibility_agent` | `ProviderCoordinator.inventory` → `READY_FOR_APPROVAL` iff a probed-healthy live provider exists |
| `repository_repair` | `code_repair` | policy-supplied repair records → verified-or-NEEDS_REPAIR |
| `duplicate_group` / `duplicate_comparison` | `registry_intelligence` / `performance_benchmark` | `SemanticDeduplicator.compare` + security + benchmark + registry gates; outcome recorded, promotion never auto-applied |

## Recovery and classification semantics

- Classifications are **evidence-bound**, never optimistic: `VERIFIED_AND_ELIGIBLE`, `NEEDS_REPAIR`, `PROVIDER_UNAVAILABLE`, `LICENSE_BLOCKED`, `SANDBOX_BLOCKED`, `SECURITY_FAILED`, `FUNCTIONAL_TEST_FAILED`, `INCOMPLETE`, `DUPLICATE`, `READY_FOR_APPROVAL`.
- `run_mission` uses an **atomic claim** (`UPDATE ... WHERE status IN (...)`); a second concurrent worker cannot claim the same mission.
- Per-task: up to `max_attempts` retries, checkpoint with `last_error`, evidence JSON, optional provider id; failure persists state for `resume=True` reruns.
- `max_tasks` partial runs leave the mission `paused` with a `resumable` checkpoint; cancellation flag is checked between tasks.
- Mission evidence **never mutates** `registry_scope` — Global promotion remains exclusively the backend registry policy's job (`registry/service.py` + `registry/registries.py` + Mission 3.3 verification gates).

## Provider orchestration rules

- `ProviderCoordinator.inventory` reports `available == live_verified` only (enabled ∧ configured ∧ real-model ∧ probed-healthy).
- `select_for_task(require_live=True)` blocks with `no_configured_probed_healthy_provider` instead of guessing; a fallback chain of up to 5 ranked candidates is recorded.
- `local_deterministic` providers are reported `is_real_model=False` and can never satisfy an independent-review / security-critical requirement.
- Deterministic specialists (`functional_testing`, `performance_benchmark`, `compatibility_agent`, `universal_tool_harvester`, `documentation_agent`) need no live provider and say so explicitly in task evidence.

## External agent boundary (Phase 5)

- `ExternalAgentPolicyService` (`import_policy.py`) enforces same-agent consent: discovery only via `ExternalAgentAuthorization` rows (explicit Admin grant, revocable); no claim of arbitrary MCP traffic visibility.
- `ALL ALLOW` submits straight into `CandidateVerifier` independent verification; `ASK` waits for an explicit Admin/user decision. Both fail closed to `verification_failed` on any verifier error; neither bypasses license, provenance, security, sandbox or registry gates.
- No external REA MCP server is connected by any code path; `actions/rea_mcp_client.py` is a fail-closed deprecated stub.
