# Mission 29 — 05 Duplicate Benchmark Report

## Method

- **Detection:** `engines/tool_intelligence/dedup.py::SemanticDeduplicator.compare` — schema similarity, name/canonical identity, description overlap, provenance; persists a `DuplicateRelationship` record with evidence and thresholds. `registry/service.py::find_duplicates` covers `dedup_hash` groups, same-name groups and input-schema-structure groups.
- **Comparison:** the `duplicate_comparison`/`duplicate_group` mission kinds run `independent_security` (hard gate), `performance_benchmark` (40/25/15/10/10 composite) and `registry_intelligence` (mandatory gate checklist: license_ok, provenance_ok, security_passed, functional_passed, hardened_sandbox_verified, independent_verified).
- **Outcome set (closed):** `NEW_TOOL`, `EXISTING_BETTER`, `NEW_IMPLEMENTATION_BETTER`, `EQUIVALENT`, `BOTH_FAILED`, `INCONCLUSIVE`. A winner is never selected from unverified AI opinions; incomparable measurements produce `INCONCLUSIVE`.
- **Rollback:** `SelectionDecision` + `RollbackHistory` + `ToolVersion.is_active` toggling preserve the previous version and evidence; replacing a canonical version records `previous_tool_id`/`previous_version` and a rollback-capable history row.

## Benchmark weights (enforced in `specialists.py` and `engines/tool_intelligence/benchmark.py`)

| Metric | Weight |
|---|---:|
| Reliability & accuracy | 40% |
| Performance | 25% |
| Code quality | 15% |
| Resource efficiency | 10% |
| Maintainability | 10% |
| **Security** | **mandatory pass/fail gate (not weighted)** |

## Evidence on this host

- Registry duplicate scan: **0 duplicate canonical names** among the 302 REA tools (confirmed in Mission 28 inventory and re-verified by the `registry/service.py` grouping queries during the M29 test run).
- `duplicate_comparison` mission on two Temporary REA tools → classification `INCONCLUSIVE`, `promotion_allowed=False`, reason `hardened_sandbox_not_verified_and_no_reproducible_benchmark` — correct: no tool on this host has a verified, executable, reproducible benchmark pair, and the sandbox gate is not satisfied.
- `test_duplicate_comparison_mission_records_inconclusive_without_sandbox` passes: outcome recorded from the closed set, no promotion.
- `test_benchmark_weights_and_duplicate_outcome_are_explicit` passes: full-score measurements produce composite 1.0 and an explicit `NEW_IMPLEMENTATION_BETTER` outcome.

## Counts

- Duplicate implementations compared: **1 pair** (mission-driven evidence run), 0 semantic duplicate groups among 302 REA tools.
- Selections: 0 canonical replacements (none eligible — all 6 gates require the hardened sandbox + independent live-provider review, both unavailable here).
