# Mission 29 — 08 Registry Promotion Report

## Three-registry lifecycle (as enforced by backend code)

- **Global** (`registry_scope="global"`): only verified + approved canonical implementations. Direct `register_tool` calls are forced to `personal`; Temporary/Global/Quarantine scopes are never reachable from direct registration.
- **Temporary** (`registry_scope="temporary"`): unverified, incomplete, provider-blocked, credit-blocked, awaiting approval. Imported tools land here by default (`import_policy` forces `registry_scope="temporary"`).
- **Quarantine** (`registry_scope="quarantine"`): security-failed, suspicious, revoked. Admin-only `quarantine_tool`; release returns to Temporary for re-verification.
- **Atomic transitions**: `RegistryStructureService` (Mission 3.3/30 state machine) enforces every scope change; new Global versions must re-verify in Temporary first; rollbacks restore the previous active `ToolVersion` with a `RollbackHistory` row and preserved provenance.

## Promotion decision record

| Item | Value |
|---|---|
| Tools promoted to Global by Mission 29 | **0** |
| Reason | No tool satisfies all 6 mandatory gates (license_ok, provenance_ok, security_passed, functional_passed, **hardened_sandbox_verified**, independent_verified) on this host. The security and sandbox gates are backend-enforced and fail closed. |
| Tools moved to Quarantine by Mission 29 | **0** |
| Tools remaining in Temporary | **296** (REA) + any unverified external imports |
| Tools newly created | **0** |
| Delegation records created (structured fallback) | **182** |
| Canonical replacement decisions | **0** (1 duplicate pair compared → `INCONCLUSIVE`, rollback preserved) |

The autonomous mission layer is **evidence-only**: it records classifications, checkpoints and
delegation records; it never mutates `registry_scope` or performs promotion. Verified: the
296-task run left the registry counts unchanged (Global 6 / Temporary 296 before and after;
`registry_scope_mutated_by_mission: false`).

## Admin Dashboard Phase 12 (closed)

`dashboard/src/sections/AdminDashboardSection.tsx` — new **Autonomous Agents** tab (Admin/Operator only, wired to `/api/v1/autonomous/*`):

- Orchestrator + 12 specialist roster + import policy mode
- Provider inventory with live-available vs configured-not-probed counts
- Running/paused/cancelled missions with per-task completion, failed and blocked counts
- Pending import approvals with one-click approve/reject
- Registry counts (Global/Temporary/Quarantine)

The User Dashboard keeps its explicit prohibition list (no autonomous workflow access, no
Admin AI credit consumption, no tool-building/testing/benchmarking privileges).
`npx tsc --noEmit` and `npm run build` both pass after the change.
