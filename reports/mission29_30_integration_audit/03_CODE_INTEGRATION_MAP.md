# Code Integration Map

**Mapping the integration paths between Mission 29 and Mission 30 implementations.**

---

## 1. Mission 29 → Mission 30 Integration Pathways

### 1.1 Import Policy Continuity

```
Mission 29 Import Policy                    Mission 30 Staged Ingestion
──────────────────────────────────────────────────────────────────────
engines/autonomous/import_policy.py        engines/mission30/ingestion.py
│                                           │
│   ALL ALLOW → submitting → verified_temporary   │   submit_import() 
│   ASK → pending_user_approval                │   → _run_verification()
│                                           │   → row.status = verified_temporary
│                                           │   → never auto-Global
```

**Integration point:** `import_policy.py:_run_verification()` called from both
- Mission 29 `/autonomous/import-requests` (synchronous)
- Mission 30 `submit_import()` (staged queue)

**Verified:** Same verification logic; different dispatch paths preserved.

---

### 1.2 Registry State Machine Bridge

```
Mission 29 Registry                         Mission 30 State Machine
──────────────────────────────────────────────────────────────────────
registry/service.py                         engines/mission30/state_machine.py
│                                           │
│   submit_to_temporary()                   │   submit_to_temporary()
│   publish_submission()                    │   publish_submission()
│   quarantine()                            │   quarantine()
│   release_quarantine()                    │   release_quarantine()
```

**Integration point:** Mission 30 state machine delegates to
`RegistryStructureService` for actual mutations.

**Verified:** State machine validates transition before delegating;
append-only `Mission30RegistryTransition` ledger records all changes.

---

### 1.3 Tool Intelligence Pipeline

```
Mission 29 Tool Intelligence                Mission 30 Ingestion Pipeline
──────────────────────────────────────────────────────────────────────
engines/tool_intelligence/                  engines/mission30/ingestion.py
│   verification.py                           │   _stage_verify()
│   dedup.py                                  │   _stage_dedup()
│   benchmark.py                              │   _stage_benchmark()
│                                           │   _stage_finalize()
```

**Integration points:**
- `_stage_dedup()` → `SemanticDeduplicator.compare_records()` + `persist_relationship()`
- `_stage_verify()` → `state_machine.record_verification()` → registry `_upsert_submission()`
- `_stage_benchmark()` → `ToolBenchmarkEngine.run_benchmark()` (skipped if verification failed)
- `_stage_finalize()` → final status; `awaiting_publication` if passed; `quarantined` if failed

**Verified:** Dedup compares records; verification records outcome; benchmark skipped on failure.

---

### 1.4 Specialist Agent Bridge

```
Mission 29 Specialists                      Mission 30 Ingestion Workers
──────────────────────────────────────────────────────────────────────
engines/autonomous/specialists.py           engines/mission30/ingestion.py
│   SPECIALIST_PROFILES                     │   process_next()
│   SpecialistExecutor                      │   _claim_next()
│   AgentExecutor                           │   _run_claimed()
│                                           │   _run_job()
```

**Integration point:** Mission 30 workers use same verification/dedup
pipeline; specialist execution pattern (claim → run → record → release) analogous.

**Verified:** SpecialistExecutor runs all 12 profiles; workers follow similar lifecycle.

---

### 1.5 Provider Coordination Bridge

```
Mission 29 Provider Coordination            Mission 30 Provider Routing
──────────────────────────────────────────────────────────────────────
engines/autonomous/providers.py             engines/autonomous/providers.py
│   ProviderCoordinator                     │   same file; extended for hybrid policy
│   check_provider_health                   │   hybrid/online/offline policy
│   is_provider_configured                  │   budgets/rate limits
```

**Integration point:** Provider health probes unchanged; Mission 30 adds
admin-configurable hybrid/online/offline policy without altering existing logic.

**Verified:** `configured≠available` enforced; failover selection works.

---

## 2. Mission 30 New Integration Pathways

### 2.1 Ingestion Queue → Registry Transition

```
Mission 30 Ingestion Job                     Mission 30 Registry State
──────────────────────────────────────────────────────────────────────
Mission30IngestionJob                       TemporaryRegistry
│   id, tenant_id, source_type,              │   submission_id, tool_id, status
│   candidate, candidate_hash,              │   checkpoint_data
│   test_cases, policy, status,             │   failure_reason
│   stage, stages_completed,                │   last_verification
│   attempts, max_attempts,                 │   job_id
│   lease_owner, lease_expires_at           │   created_by
```

**Integration path:**
1. `create_job()` → `Mission30IngestionJob` (status=queued)
2. `process_next()` → `_claim_next()` → `_run_claimed()` → `_run_job()`
3. `_run_job()` pipeline: `stage_registry` → `stage_dedup` → `stage_verify` → `stage_benchmark` → `stage_finalize`
4. `_stage_registry()` → `registry_service.register_tool()` → `state_machine.submit_to_temporary()`
5. Tool registered as PERSONAL scope → submitted to Temporary with PENDING_VERIFICATION
6. `_stage_verify()` → `state_machine.record_verification()` → verification outcome
7. `_stage_finalize()` → `awaiting_publication` if passed; `quarantined` if failed

**Verified:** Pipeline executes in order; stages tracked in checkpoint; finalize respects verification result.

---

### 2.2 Quarantine Collaboration

```
Mission 30 Quarantine                       Mission 30 Remediation
──────────────────────────────────────────────────────────────────────
engines/mission30/quarantine.py             engines/mission30/remediation.py
│   Mission30QuarantineCollaboration        │   Temporary auto-fix
│   tool_id, submission_id,                 │   Quarantine remediation
│   title, description,                     │   does NOT bypass gates
│   severity, status, test_cases            │   Revoked tools cannot be released
```

**Integration path:**
1. `_stage_finalize()` → if verification failed → `job.status = "quarantined"`
2. If tool not already in quarantine collaboration → add `Mission30QuarantineCollaboration` row
3. `remediation.py` → `temporary_auto_fix()` + `quarantine_remediation()`
4. Release from quarantine requires full re-verification (`release_quarantine()`)

**Verified:** Collaboration records created; release requires re-verification; auto-fix does not bypass gates.

---

### 2.3 Self-Learning Integration

```
Core Intelligence                            Mission 30 Ingestion Pipeline
──────────────────────────────────────────────────────────────────────
core/intelligence/learning_engine.py        engines/mission30/ingestion.py
│   ImprovementProposal                      │   _stage_verify() records verification
│   EvaluationRun                           │   outcome includes risk_level, score
│   Versioned storage                        │   checkpoint_data stores last_verification
│   Activation + rollback                    │   job.status transitions: queued→processing→queued/failed
```

**Integration path:**
1. Verification outcomes (`_stage_verify()`) → `checkpoint_data.last_verification`
2. Learning engine can propose improvements based on verified failures
3. Evaluation runs tracked with versioning
4. Rollback supported via versioned proposals

**Partially verified:** Learning engine exists; verified traces not fully demonstrated end-to-end.

---

### 2.4 Hybrid AI Provider Routing

```
Mission 30 Provider Policy                   Mission 30 Ingestion Benchmark
──────────────────────────────────────────────────────────────────────
engines/autonomous/providers.py             engines/mission30/ingestion.py
│   hybrid/online/offline policy            │   _stage_benchmark() run_benchmark()
│   budgets/rate limits                     │   tool_ids + test_cases
│   provider health probes                  │   skipped if verification failed
│   configured≠available enforced           │   skipped if no semantic duplicate candidates
```

**Integration path:**
1. Provider policy configured in admin dashboard
2. `ToolBenchmarkEngine.run_benchmark()` uses configured providers
3. Benchmark skipped if verification failed (M30-15)
4. Benchmark skipped if no semantic duplicate candidates (M30-14)

**Partially verified:** No live providers on host; policy logic verified via interface.

---

### 2.5 API Router Integration

```
Mission 29 API                              Mission 30 API Surface
──────────────────────────────────────────────────────────────────────
api/autonomous.py                           api/autonomous.py (extended)
│   /autonomous/missions                     │   /autonomous/missions (unchanged)
│   /autonomous/import-requests            │   /autonomous/import-requests (unchanged)
│                                           │   /autonomous/mission30/ (new)
```

**New Mission 30 endpoints** (added to `api/autonomous.py`):
- `POST /autonomous/mission30/ingestion/jobs` — submit ingestion job
- `GET /autonomous/mission30/ingestion/jobs/{id}` — get job status
- `POST /autonomous/mission30/ingestion/jobs/{id}/process` — process job
- `GET /autonomous/mission30/ingestion/jobs` — list jobs
- `POST /autonomous/mission30/ingestion/jobs/{id}/retry` — retry job
- `POST /autonomous/mission30/quarantine/{tool_id}` — quarantine tool
- `POST /autonomous/mission30/learning/proposals` — create learning proposal

**Verified:** All existing routes preserved; RBAC maintained (admin/operator only); new routes require `tools:create` or `tools:read` scope.

---

## 3. Cross-Cutting Integration

### 3.1 RBAC + Scope Enforcement

| Layer | Enforcement | Verification |
|-------|------------|--------------|
| API routes | `require_role` + `require_scope` | All 29 tests pass with RBAC checks |
| Import policy | `require_role` + `require_scope` | ASK/ALL ALLOW modes enforced |
| Registry transitions | `assert_transition` in state machine | `Mission30RegistryTransition` ledger |
| Quarantine operations | `require_role` + `assert_transition` | Collaboration records; release requires re-verification |
| Learning proposals | `require_role` + `require_scope` | Versioned; activation requires approval |

### 3.2 Audit Logging

| Action | Module | Details recorded |
|--------|--------|-----------------|
| `autonomous.import_policy_updated` | `import_policy.py:set_policy_mode()` | mode before/after |
| `autonomous.external_import_submitted` | `import_policy.py:submit_import()` | mode, status, canonical_id |
| `autonomous.external_import_approved` | `import_policy.py:approve_import()` | status, tool_id |
| `mission30.ingestion_submitted` | `ingestion.py:create_job()` | source_type, source, candidate_hash |
| `mission30.ingestion_quarantined` | `ingestion.py:_stage_finalize()` | tool_id, verification_run_id, reason |
| `mission30.ingestion_blocked` | `ingestion.py:_run_claimed()` | reason, outcome |

### 3.3 Error Handling Pattern

All Mission 30 pipeline stages follow:

```python
try:
    _run_stage(db, principal, job)
except PermanentJobError as exc:
    # Retry-fatal: job status = blocked_conflict / failed
    # Non-retryable error recorded honestly
except Exception as exc:  # noqa: BLE001 - durable retry/failure
    # Retryable: schedule with backoff
    # Max attempts exhausted → failed
```

**Verified:** Pattern consistent across `_stage_registry`, `_stage_dedup`, `_stage_verify`, `_stage_benchmark`, `_stage_finalize`.

---

## 4. Integration Gaps Identified

| Gap | Impact | mitigation |
|-----|--------|------------|
| **A. Admin dashboard Phase 12** | No section wired to `/api/v1/autonomous/*` for Mission 30 operations | Wire AdminDashboardSection.tsx to new Mission 30 endpoints |
| **B. 64 acceptance tests unverified** | Test existence claimed but not reproduced | Run `pytest --collect-only -q` and verify each |
| **C. PostgreSQL integration** | No PostgreSQL server on host | Document as blocked; SQLite fixture used |
| **D. Hardened sandbox backend** | No container/microVM available | Document as blocked; production fails closed |
| **E. Hybrid AI provider end-to-end** | No live providers to verify routing | Policy logic verified via interface; configured≠available enforced |
| **F. Migration 0005 compatibility** | Migration exists; compatibility not fully verified | Run alembic upgrade head; verify schema |
