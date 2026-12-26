# Mission 24.7 — Workflow Execution Validation

## Verified features
`test_workflow_branching_parallel_retry_approval_and_cancellation` (PASS):
1. **Branching + parallel**: independent steps `w1` and `w2` execute; dependent step with `when: "$steps.w1.words > 0 && ..."` or supported operator; conditional step skips when false; parallel level executes correctly.
2. **Retry + continue-on-error**: failing step `1/0` retried 3 attempts total (`retries: 2`), `on_error: continue`; dependent step still runs; final workflow status `partial`.
3. **Approval gate**: `requires_approval: true` → 409 `approval_required`; request approval → admin approves → execute succeeds (`4+4=8.0`).
4. **Approval bypass rejection** (new test): forged `{"has_approval": true}` in execute body is ignored → still 409; only persisted approved `ApprovalRequest` for the same requester works.
5. **Unauthorized approval rejection**: viewer/developer cannot decide approval (403); cross-tenant admin cannot decide or request approval for another tenant's workflow (403/404).
6. **Cancellation**: emergency stop active → workflow status `cancelled`; clearing stop allows subsequent execution.
7. **History**: `WorkflowExecution` rows returned by `GET /workflows/executions` with status/step_results/duration/error.
8. **RBAC**: viewer cannot create workflows (403).

## Code audit
- Bounded concurrency: `ThreadPoolExecutor(max_workers=min(4, len(runnable)))`; each parallel step uses its own DB session via `session_scope`; parent commits pending writes before spawning threads; SQLite WAL + 5s busy timeout.
- Step approvals: per-step `has_approval` = workflow approval OR approved `tool_execute` request for that tool/requester.
- Conditions use restricted regex parser (`== != > >= < <= in "not in"`) — no `eval`, no code execution; unsupported expression rejected at validation and execution.
- Retries bounded 0–3; timeout bounded `MAX_WORKFLOW_TIMEOUT_SECONDS` (120s default); emergency stop/cancel checked between attempts and levels.
- All steps go through `SecureExecutionEngine`; workflow cannot bypass trust/RBAC/schema validation.

## Not verified / limitations
- **Scheduled/cron workflows**: not implemented (documented; future capability). No test claims scheduling.
- **Explicit workflow timeout test**: code path exists but no test uses a very short `MAX_WORKFLOW_TIMEOUT_SECONDS` to trigger timeout live → NOT TESTED (cancellation via emergency stop is tested instead).
- **Bounded concurrency stress**: tested with a 2-step parallel level; not load-tested with 4+ simultaneous heavy steps or PostgreSQL.
- **Parallel failure atomicity**: already-completed steps stay committed as history if a later level fails (intentional execution history design); no cross-step rollback transaction across threads. Documented limitation.
- **Approval UI**: dashboard Workflow Studio creates/runs workflows; human approval is available via Administration/Approvals and API; a dedicated workflow approval button in UI was not part of Mission 23/24 code and was not browser-tested for that flow.
