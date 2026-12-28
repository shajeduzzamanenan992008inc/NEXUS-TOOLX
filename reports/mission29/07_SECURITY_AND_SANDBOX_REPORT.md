# Mission 29 — 07 Security and Sandbox Report

## Sandbox posture (verified in code, not claimed)

`execution/sandbox/runner.py`:

- **Development backend** `isolated_subprocess_ast_sandbox`: mandatory AST allowlist before spawn, stripped minimal environment (zero host secrets), ephemeral working dir, hard timeout, memory-limit kill via psutil, output truncation cap. Explicitly attested `hardened=False`, `class=process_ast_allowlist_development`.
- **Fail-closed production rule:** `resolve_sandbox_backend` raises `SecurityViolationError` when `APP_ENV=production` and the configured backend is not `hardened`. No silent downgrade path exists.
- **Hardened backend: NOT AVAILABLE** on this host (no docker/podman/microVM; Mission 3.3 gate 3.3.3 remains PARTIAL). Consequence, enforced everywhere:
  - `independent_security` specialist: veto unless `hardened_sandbox_verified=True` → 0 of 296 REA tools pass the security gate.
  - Global publication of new versions re-verifies in Temporary; unverified = stays non-executable.
  - The 30 `host-process` REA tools classify `SANDBOX_BLOCKED`.
- Registered backends inventory endpoint: `available_sandbox_backends()` / `sandbox_capabilities()` expose the honest `production_ready` flag.

## Mandatory gates (all backend-enforced, not instruction-enforced)

Global publication requires (`registry/registries.py` + Mission 3.3):
server-side verification evidence bound to source hash, active version, dependencies, policy
snapshot and required stages; stale/missing/failed evidence blocks publication; only
Admin/Operator can approve/publish. The autonomous mission layer never mutates
`registry_scope` (verified: 296-task run left Global 6 / Temporary 296 untouched).

## Independent security review

- `independent_security` specialist runs on **every** REA recovery task and on all duplicate comparisons; findings are `blocking` by default and veto promotion.
- Verifier pipeline (22-stage) rejects unsafe candidates (`os.system` test case → `verification_failed`).
- Secrets: sandbox bootstrap strips environment; REA version probes run with a minimal env allowlist and redact probe output (`redact_probe_text`).

## Remaining security gaps (honest)

| Gap | Status |
|---|---|
| Hardened process/container/microVM isolation, network egress, filesystem jail, secret isolation in production | **UNVERIFIED / BLOCKED** — no hardened backend exists on this host |
| PostgreSQL isolation (multi-tenant row security under PG) | UNVERIFIED — SQLite fixture only |
| MCP gateway rate limiting | Not implemented (Mission 3.3 open item) |
| Transitive npm audit for vendored REA package | BLOCKED / NOT TESTED |

Until the hardened sandbox gate is demonstrated, **no tool may be marked VERIFIED_AND_ELIGIBLE
for Global promotion on the strength of the development sandbox** — and none is.
