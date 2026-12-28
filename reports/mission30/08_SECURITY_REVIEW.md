# Mission 30 — Security Review

## Invariants Preserved from Prior Missions

1. **Untrusted candidate code is never executed outside the sandbox runner**; static/manifest gates run before sandbox execution, and failed gates skip execution.
2. **Security findings cannot be waived** by import policy, provider configuration, benchmark score, or AI output. High/critical/blocking findings fail closed.
3. **`ALL ALLOW` / `ASK` import policy controls approval flow only**; it never bypasses verification, licensing, provenance, sandbox or registry gates.
4. **Global Registry eligibility** requires: approved/verified metadata, passing tests, clean security status, active lifecycle, enabled execution, no revocation.
5. **Temporary and Quarantine registries are not public and not executable**. Quarantine contains failed, suspicious or blocked tools; revoked tools cannot be released.
6. **Registry verification evidence is bound to source hash, version, dependencies, policy snapshot, required stages and sandbox metadata**. Client-supplied verification verdicts are rejected by `RegistryVerifyRequest`.
7. **Provider configuration is not availability**. Only a real health probe returning healthy marks a live LLM provider available; `local_deterministic` is a non-LLM fallback and cannot satisfy live-review requirements.
8. **REA integration is NEXUS-native**. Mission 30 must not connect to, download from, or launch an external REA MCP server.

## Security Decision Gates

| Gate | Pass Condition | Fail Action |
|---|---|---|
| Schema validity | `CandidateVerifier` passes all JSON Schema checks | Tool stays `temporary`; `security_status=validation_failed` |
| Static code analysis | AST analyzer: no blocked imports/calls | Tool stays `temporary`; blocked imports recorded |
| Malware/suspicious behavior | `SecurityIntelligenceEngine.scan_payload()` + AST | **Immediate quarantine** if confirmed; false positive requires documented reviewer approval |
| Secret exposure | `contains_secret()` + entropy check | Quarantine or remediation; secrets rotated before re-verification |
| Permission/capability | RBAC gate: `execute` scope + tenant match | Tool blocked from production execution |
| Provenance/source integrity | Source hash matches declared origin; no unauthorized modifications | Stay in current registry; provenance gap recorded |
| Licensing compliance | License SPDX declared and on allowlist (or `NOT_APPLICABLE`) | Block execution until resolved; `LICENSE_BLOCKED` status |
| MCP protocol compatibility | Input/output schemas validate against tool contract; method signatures correct | Stay in temporary; compatibility report generated |
| Sandbox verification | Tool executes in development sandbox with hard timeout + psutil memory monitoring | Production fails closed; no execution without hardened backend |
| Functional tests | All unit/functional tests pass (reported as `PASS`/`FAIL`/`NOT_TESTED`) | Tool stays in current registry; failure report generated |
| Resource limits | Sandbox: memory ≤ 256MB, CPU ≤ 10s, output ≤ 256KB | Tool stays in current registry; resource violations recorded |
| Benchmark eligibility | Reproducible benchmark environment; scores compared against Global candidates | Duplicate detection + benchmarking before promotion |
| Admin/User approval | `ALL_ALLOW` → auto; `ASK` → recorded approval via `POST /api/v1/ingestion/approve` | Without approval, tool stays `pending_user_approval` |

## Quarantine Security Boundaries

- Tools in Quarantine have `registry_scope == "quarantine"`.
- `SecureExecutionEngine.execute_tool()` explicitly blocks: `if tool.registry_scope == "quarantine": raise PermissionError("Tool is in Quarantine Registry and cannot execute.")`
- Production secrets and credentials are revoked; sandbox runner `revoke_secrets()` called.
- Quarantine table stores immutable original: `original_hash`, `quarantine_reason`, `detected_by`, `detected_at`, `evidence_summary`.
- **No automatic retries**: ingestion worker checks `registry_scope` before any execution attempt; quarantine tools are permanently skipped.
- Human/Admin must actively request re-verification; AI cannot self-clear.

## Provider Security

- `ProviderCoordinator._is_live()` returns `False` for `local_deterministic`.
- `select_for_task()` blocks `local_deterministic` when `require_live=True`.
- Health probe results (`healthy` status) are the sole determinant of provider availability.
- API keys stored encrypted; never exposed in logs/traces.
- `probe_all()` stores last health error (redacted) in `metadata_json.last_health_error`.

## Audit Event Types (new for Mission 30)

| Event | When emitted |
|---|---|
| `mission30.ingestion_job_created` | New ingestion job queued |
| `mission30.ingestion_stage_completed` | Pipeline stage finished |
| `mission30.remediation_task_created` | Auto-fix task assigned |
| `mission30.remediation_patch_submitted` | Patch submitted for re-verification |
| `mission30.learning_version_created` | New learning version proposed |
| `mission30.learning_version_evaluated` | Deterministic evaluation completed |
| `mission30.learning_version_approved` | Independent approval recorded |
| `mission30.learning_version_activated` | Policy activated |
| `mission30.learning_version_rolled_back` | Rollback performed |
| `mission30.quarantine_tool_moved` | Tool moved into Quarantine |
| `mission30.quarantine_patch_submitted` | Patch submitted from Quarantine |
| `mission30.quarantine_re_verification_completed` | Re-verification result |
| `mission30.registry_transition` | Tool moved between registries |

All events stored in `audit_events` table with `principal_id`, `action`, `outcome`,
`details` JSONB, and `created_at`.

**Key modules**: `execution/permissions/audit.py`, `execution/permissions/rbac.py`,
`engines/security/engine.py`, `integrations/audit.py`, `storage/models.py`