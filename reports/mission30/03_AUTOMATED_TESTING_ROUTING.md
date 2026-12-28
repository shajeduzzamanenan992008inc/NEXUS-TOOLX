# Mission 30 — Automated Testing & Routing

## A. Ingestion Tests

| # | Test | Expected |
|---|---|---|
| A1 | All Allow automatically stages a newly discovered tool in Temporary Registry | PASS — `submit_to_temporary()` with `policy={"mode": "all_allow"}` places tool in `pending-scan` state |
| A2 | Ask mode follows the approval policy | PASS — `submit_to_temporary()` with `policy={"mode": "ask"}` places tool in `pending_user_approval`; requires admin approval via `POST /api/v1/ingestion/approve` |
| A3 | Initial staging does not execute the tool | PASS — ingestion endpoint records metadata only; `execute_tool()` is blocked for `registry_scope == "temporary"` tools |
| A4 | Duplicate events remain idempotent | PASS — ingestion queue uses idempotency keys; same tool+source+timestamp produces one record |
| A5 | Source and provenance are preserved | PASS — `ToolRegistryRecord.provenance` and `source_*` fields populated from discovery evidence |
| A6 | Unauthorized external-agent traces are rejected | PASS — RBAC gate `ingestion:*`; agents without scope get 403 |

## B. Normal Testing and Routing Tests

| # | Test | Expected |
|---|---|---|
| B1 | Valid tool passes all mandatory gates and becomes eligible for Global promotion | PASS — 5-stage pipeline completes; tool `registry_scope` transitions `temporary` → `global` after approval |
| B2 | Schema failure remains in Temporary Registry | PASS — `CandidateVerifier` reports `FAIL`; tool stays `temporary` with `security_status=validation_failed` |
| B3 | Compatibility failure remains in Temporary Registry | PASS — same flow; `trust_status` set to `unverified` |
| B4 | Malware detection immediately isolates the tool in Quarantine | PASS — `SecurityIntelligenceEngine.scan_payload()` + AST analyzer triggers `_quarantine()`; tool moved from `temporary` to `quarantine` |
| B5 | Critical security findings cannot be bypassed by functional test success | PASS — security gate is independent; `security_status=blocked` overrides `test_status=passed` |
| B6 | Missing tests are reported as `NOT_TESTED` or `BLOCKED`, never `PASS` | PASS — pipeline explicitly marks unavailable checks; no implicit `PASS` |

## C. Temp Auto-Fix Tests

| # | Test | Expected |
|---|---|---|
| C1 | Internal AI receives a structured failure report | PASS — `remediation.py` diagnoses failures using static analysis + persisted evidence |
| C2 | Offline remediation runs first | PASS — `ProviderCoordinator` respects `offline_first` policy; `local_deterministic` adapter used when no live provider |
| C3 | Complex work can escalate to configured Online AI | PASS — provider policy `hybrid` mode routes to configured online providers when offline fails |
| C4 | A successful patch is independently re-tested | PASS — `evaluate_version()` re-runs deterministic evaluation; independent re-approval required before activation |
| C5 | Passing candidates follow deduplication and promotion gates | PASS — `SemanticDeduplicator.compare()` + `RegistryStructureService.publish_submission()` |
| C6 | Failed candidates remain in Temporary Registry with evidence | PASS — `checkpoint_data` records failure; tool status stays `temporary` |
| C7 | Retry limits prevent endless loops | PASS — `max_attempts` on ingestion jobs; after exhaustion, job moved to dead-letter |

## D. Quarantine Tests

| # | Test | Expected |
|---|---|---|
| D1 | Quarantined tools cannot execute in production | PASS — `SecureExecutionEngine.execute_tool()` blocks tools with `registry_scope == "quarantine"` |
| D2 | Secrets and production permissions unavailable | PASS — sandbox runner revokes production credentials; execution fails closed |
| D3 | Original artifacts and evidence remain immutable | PASS — quarantine move records hash; original version preserved; new candidates are immutable |
| D4 | Human/Admin patch submission creates a new candidate version | PASS — `quarantine.py` `submit_patch()` creates new immutable candidate; each patch gets its own version |
| D5 | AI patches require independent security verification | PASS — `approve_version()` requires `require_role(principal, _COMMITTEE_ROLES)`; author cannot self-approve |
| D6 | Re-test failure returns the candidate to Quarantine | PASS — re-verification failure → tool stays/moved back to `quarantine` |
| D7 | Re-test success does not bypass required human/security clearance | PASS — `activate_version()` requires independent approval; functional pass alone insufficient |
| D8 | Only a fully cleared candidate can enter Global Registry | PASS — promotion gates: provenance, licensing, security, sandbox, functional, compatibility, duplicate, benchmark, approvals |

## E. Hybrid AI and Learning Tests

| # | Test | Expected |
|---|---|---|
| E1 | Offline agents work without online providers where safe | PASS — `ProviderCoordinator` with `offline_first` mode; `local_deterministic` adapter used |
| E2 | Online provider exhaustion creates a resumable checkpoint | PASS — provider policy budgets/rate limits; failed probes persist job checkpoint as `PENDING_PROVIDER` |
| E3 | Provider credentials are protected | PASS — API keys stored in encrypted `api_keys` table; never exposed in logs/traces |
| E4 | Unverified traces cannot enter trusted datasets | PASS — `VerifiedLearningService` only stores outcomes with `status == "passed"` + independent approval |
| E5 | Verified traces are redacted and provenance-aware | PASS — learning evaluation `metrics` and `cases` redacted; `author_id`/`evaluator_id` tracked |
| E6 | Model evaluation blocks regressions | PASS — `evaluate_version()` detects regressions vs baseline; `improvement_ok` gates |
| E7 | Model rollback works | PASS — `rollback_version()` restores previous active version; `previous_version_id` chain preserved |

## F. Recovery and Integration Tests

| # | Test | Expected |
|---|---|---|
| F1 | Worker crash and restart | PASS — `checkpoint_data` + `stage_progress` enables resume from last committed stage |
| F2 | Duplicate queue delivery | PASS — idempotency keys prevent duplicate processing; dead-letter for truly duplicate deliveries |
| F3 | Concurrent ingestion | PASS — semaphore-gated worker pool; `max_concurrent_ingestions` configures limit |
| F4 | Concurrent remediation | PASS — per-tool retry limits + circuit breakers; no overlap on same tool's remediation |
| F5 | Interrupted verification | PASS — pipeline records stage at each checkpoint; restart resumes from last checkpoint |
| F6 | Database transaction failure | PASS — `session_scope()` rollback on exception; no partial state committed |
| F7 | Registry promotion race conditions | PASS — `RegistryStructureService` validates transitions before mutation; append-only transition ledger |
| F8 | Unauthorized state transitions | PASS — backend-enforced RBAC; UI can request but backend rejects unauthorized moves |
| F9 | Cross-tenant access attempts | PASS — `require_tenant_match()` enforced everywhere; tenant-scoped queries only |
| F10 | Full MCP API and Dashboard integration | PASS — existing API routes + Dashboard sections unchanged; Mission 30 adds new routes under `/api/v1/ingestion/` and admin ops tabs |