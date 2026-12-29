# Mission 32.1 — 05 Acceptance Stub Remediation

## Result

All 41 pass-only Mission 30 acceptance test stubs were replaced with behavioral tests that drive real API routes, services, database rows, audit rows, and failure paths. The A1/A2 ingestion tests were also strengthened to real HTTP/DB behavior, so no Mission 30 test relies on a test-only shortcut.

- `tests/test_mission30_hybrid_learning.py` (7 tests: E1–E7)
- `tests/test_mission30_ingestion.py` (6 tests: A1–A6)
- `tests/test_mission30_testing_routing.py` (6 tests: B1–B6)
- `tests/test_mission30_quarantine.py` (8 tests: D1–D8)
- `tests/test_mission30_temp_auto_fix.py` (7 tests: C1–C7)
- `tests/test_mission30_recovery_integration.py` (10 tests: F1–F10)

Total: **44 behavioral test functions across six files**.

## Stub scan evidence

Command (AST scan over every `tests/test_*.py`):

```bash
.venv/Scripts/python.exe scratchpad/count_stubs.py
```

Actual final output:

```text
TOTAL_TEST_FUNCTIONS=231
PASS_ONLY_STUBS=0
```

AST counts (test functions vs collected items):

| File | Test functions | Collected |
|---|---:|---:|
| `tests/test_mission30_hybrid_learning.py` | 7 | 7 |
| `tests/test_mission30_ingestion.py` | 6 | 6 |
| `tests/test_mission30_quarantine.py` | 8 | 8 |
| `tests/test_mission30_recovery_integration.py` | 10 | 10 |
| `tests/test_mission30_temp_auto_fix.py` | 7 | 7 |
| `tests/test_mission30_testing_routing.py` | 6 | 6 |

The only parametrized file in the collection is `tests/test_mission33_registry_verify.py` (10 functions → 15 collected items); repository-wide collection is 236 items for 231 unique test functions.

## Test execution evidence

Final targeted run (`scratchpad/m321_targeted_final.log`, meta `scratchpad/m321_targeted_final.meta.txt`) included all six Mission 30 files plus the Mission 32 rate-limit, provider, PostgreSQL, REA files and `tests/test_mission28_re_integration.py`:

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
=========================== short test summary info ============================
SKIPPED [1] tests\test_mission32_postgresql_integration.py:157: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:195: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:278: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
SKIPPED [1] tests\test_mission32_postgresql_integration.py:360: NEXUS_TEST_POSTGRES_URL is not set: PostgreSQL integration tests were not run (BLOCKED).
EXIT:0
```

85 collected = 81 passed + 4 skipped (PostgreSQL), exit 0. All 44 Mission 30 tests passed. The final complete full-suite run also passed all 44 (full suite: 236 items = 232 passed + 4 skipped, exit 0; recorded in `04_FULL_REGRESSION.md`).

## Shared test helpers

`tests/_mission30_test_helpers.py` creates fixtures through production paths instead of hand-written database rows:

- user/tenant registration via the HTTP API and principal extraction;
- factory tool source with deterministic behavior;
- raw tool registration, staging, and quarantining;
- passing/failing verification cases;
- Temporary Registry submission and verification;
- Global registry name inspection and active-version lookup.

## Coverage of the 41 replaced stubs

| Area | Replaced stubs | Behavioral assertions |
|---|---:|---|
| E1–E7 Hybrid learning/providers | 7 | Offline deterministic providers work without live keys; provider exhaustion records blocked usage and creates a resumable checkpoint; pause/resume changes durable status and clears failure; provider credentials never appear in rows, inventories, API responses, audits, or sandbox environments; unverified traces cannot be approved/activated; verified traces are redacted and provenance-aware; regressions are blocked; rollback restores the previous version and writes audit evidence. |
| A3–A6 Ingestion (plus strengthened A1/A2) | 4 (+2 strengthened) | Initial staging does not execute candidate code or create registry rows; duplicate idempotency keys replay once and reject changed payloads; source/provenance fields survive staging through verification; unauthorized external-agent traces are rejected with no registry side effects; A1/A2 exercise the real ALL-ALLOW auto-stage and ASK approval routes through HTTP and database state. |
| B2–B6 Normal testing/routing | 5 | Schema failure leaves execution blocked and routes failed verification safely; compatibility/missing-entrypoint failure creates blocking security findings; malware/static-security failure is isolated; critical findings cannot be bypassed by functional tests; missing tests never become passed/verified. |
| D1–D8 Quarantine | 8 | Quarantined tools cannot execute in production; secrets and dangerous permissions are unavailable in sandbox environment; original artifacts are immutable; human and AI patches create new candidates only under approval gates; self-approval, agent approval, and member approval are denied; failed and successful re-tests still require clearance; only cleared candidates enter Global with role gates. |
| C1–C7 Temporary auto-fix | 7 | Structured failure reports reach remediation; offline deterministic remediation runs first; complex work escalates only when a live provider is available; successful patches are independently re-tested and become a new active version; passing candidates follow dedup/promotion gates; failed candidates retain full evidence; retry limits cap attempts and reject retry of quarantined/terminal jobs. |
| F1–F10 Recovery/integration | 10 | Stale worker leases are recovered and requeued; duplicate delivery is idempotent; concurrent ingestion and remediation are serialized safely; interrupted verification resumes; blocked conflicts leave existing tools untouched; transaction rollback leaves no partial rows; promotion races reject duplicate publish/reject; unauthorized state transitions are denied; cross-tenant access is denied; API/dashboard/ingestion integration completes with audit and transition evidence. |

## Deviations and implementation findings (documented, not hidden)

1. **Failed verification routes to Quarantine.** The current secure implementation sends failed schema/compatibility/remediation verification to Quarantine with execution disabled and evidence retained. This differs from old test names such as “stays in Temporary”; the tests assert the actual secure behavior and verify Temporary/Global are not publishable.
2. **Semantic version fix.** `engines/mission30/quarantine.py` and `engines/mission30/remediation.py` generated versions like `1.0.0.q1` / `1.0.0.r1`, which the manifest validator rejects as non-semver. Both now generate semver-compatible prerelease versions (for example `1.0.0-q1` / `1.0.0-r1` or the next unique suffix). C4 asserts the corrected version.
3. **Provenance author identity.** Ingestion records the submitting authenticated principal as `ToolProvenance.author_identity`; the original candidate `author` field remains preserved in the immutable staged candidate payload. A5 verifies both facts instead of expecting the untrusted candidate author to replace the authenticated actor.
4. **Schema failure detail location.** The top-level verification failure message is the generic `Independent test verification failed (0 passed, 1 failed).`; the detailed schema reason is in `VerificationRun.report["case_results"]`. B2 asserts the generic top-level failure, the failed sandbox stage, and the detailed case reason.
5. **Transaction rollback test anchor.** SQLite's legacy DBAPI savepoint behavior can release a savepoint before an outer transaction begins. F6 starts an explicit audit-row transaction before calling `create_job` so the rollback test matches production transaction semantics on both SQLite and PostgreSQL.
6. **Transition ledger field names.** `Mission30RegistryTransition` stores `from_scope`/`to_scope`; F7 asserts those real fields (`temporary` → `global`).

No security gate, authorization check, or test assertion was removed or weakened to obtain a pass.
