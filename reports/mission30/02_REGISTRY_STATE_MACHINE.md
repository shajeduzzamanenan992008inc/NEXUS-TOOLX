# Mission 30 — Automated Scanning, Testing & Registry Routing

## Overview

After a tool is staged in the Temporary Registry, it undergoes a complete
verification pipeline before routing decisions are made. Every test receives an
explicit status: `PASS`, `FAIL`, `BLOCKED`, `NOT_TESTED` or `UNVERIFIED`.

## 2.1 Verification Pipeline (16 Mandatory Checks)

Each tool must receive independent checks for all 16 categories:

| # | Check | Status Tag |
|---|---|---|
| 1 | Schema and contract validity | `PASS`/`FAIL`/`NOT_TESTED` |
| 2 | AST/static code analysis | `PASS`/`FAIL`/`NOT_TESTED` |
| 3 | Dependency and supply-chain analysis | `PASS`/`FAIL`/`NOT_TESTED` |
| 4 | Malware and suspicious behavior detection | `PASS`/`FAIL`/`NOT_TESTED` |
| 5 | Secret and credential exposure | `PASS`/`FAIL`/`NOT_TESTED` |
| 6 | Filesystem, network and process access | `PASS`/`FAIL`/`NOT_TESTED` |
| 7 | Permission and capability analysis | `PASS`/`FAIL`/`NOT_TESTED` |
| 8 | Provenance and source integrity | `PASS`/`FAIL`/`NOT_TESTED` |
| 9 | Licensing and third-party notices | `PASS`/`FAIL`/`NOT_TESTED` |
| 10 | MCP protocol compatibility | `PASS`/`FAIL`/`NOT_TESTED` |
| 11 | Input/output validation | `PASS`/`FAIL`/`NOT_TESTED` |
| 12 | Functional and unit testing | `PASS`/`FAIL`/`NOT_TESTED` |
| 13 | Sandbox execution (where safe) | `PASS`/`FAIL`/`NOT_TESTED` |
| 14 | Resource consumption and timeout limits | `PASS`/`FAIL`/`NOT_TESTED` |
| 15 | Performance and latency benchmarking | `PASS`/`FAIL`/`NOT_TESTED` |
| 16 | Regression and integration testing | `PASS`/`FAIL`/`NOT_TESTED` |

Do not report a test as `PASS` if it was skipped, unavailable or not actually
executed. Use explicit statuses and document why a test was `NOT_TESTED`.

**Key modules**: `engines/tool_intelligence/verification.py`
(`CandidateVerifier`), `engines/tool_intelligence/dedup.py`
(`SemanticDeduplicator`), `engines/mission30/ingestion.py` (5-stage pipeline)

## 2.2 Registry Routing Rules

### <escape>TEST PASS</escape>

- Run semantic duplicate detection via `SemanticDeduplicator.compare()`.
- Compare against existing Global Registry implementations.
- Check provenance, licensing, compatibility and policy.
- Run reproducible benchmarks when applicable.
- Select the best canonical implementation.
- Promote only after **every** mandatory verification and approval gate passes.

### <escape>TEST FAIL — ORDINARY FAILURE</escape>

- Examples: schema errors, ordinary bugs, compatibility failures, missing
  dependencies or functional failures.
- Keep the tool in **Temporary Registry**.
- Create a structured failure report.
- Start the remediation workflow (Phase 3).

### <escape>SECURITY / MALWARE / CRITICAL FAILURE</escape>

- **Immediately isolate and move the tool into Quarantine Registry**.
- Disable execution and production access.
- Preserve forensic evidence and the original artifact.
- Trigger security review and incident logging.
- **Never** allow an ordinary functional test pass to override a security
  failure.

## 2.3 Independent Security Decision

Security must be a **separate mandatory pass/fail gate**. The functional testing
agent cannot approve its own security findings. A tool must not enter Global
Registry merely because its ordinary tests pass.

**Key modules**: `execution/sandbox/runner.py`, `engines/security/engine.py`,
`registry/registries.py` (`RegistryStructureService._quarantine()`)

## 2.4 Status Tags

Each verification result carries one of: `PASS`, `FAIL`, `BLOCKED`,
`NOT_TESTED`, `UNVERIFIED`. The pipeline records which checks passed/failed,
which were skipped with reason, and the evidence collected.

**Key modules**: `engines/mission30/ingestion.py` (stage tracking),
`storage/models.py` (`Mission30LearningEvaluation`, `SecurityFinding`)