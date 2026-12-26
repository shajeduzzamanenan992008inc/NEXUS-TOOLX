# Mission 23 — Security Findings & Remediation Report

## Findings remediated

| # | Original problem | Root cause | Files | Correction | Test / result |
|---|---|---|---|---|---|
| 1 | `stdio_env` secret values stored plaintext in DB | `metadata["env"] = {k: str(v)}` | `engines/federation/engine.py`, `engines/federation/session_pool.py` | Encrypt each value with Fernet at rest (`env_encrypted: true`); decrypt only when spawning child | Federation real stdio test PASS with env overrides |
| 2 | Federated MCP tools could not be executed / no origin tracking | No executor branch; `origin_ref` only in provenance, not tool | `registry/service.py`, `execution/runtime/executor.py`, `engines/federation/bridge.py` | Persist origin_ref in tool compatibility (provenance fallback); governed external MCP execution bridge with timeout + tenant connection check | Real remote execution test PASS (`42.0`); UNTRUSTED still blocked |
| 3 | External MCP health not exposed | Engine method existed, no route | `api/app.py`, dashboard | Added route + button; health requires scope/tenant check | Platform security test: cross-tenant health 403 |
| 4 | Memory search returned unrelated tenant records | No relevance filter on non-empty query | `memory/engine.py` | Require positive lexical/embedding match for non-empty query | Platform memory isolation/deletion tests PASS |
| 5 | Fake operational status in dashboard | Hard-coded "All Active" / static catalog statuses | `dashboard/src/sections/CoreSections.tsx`, `EcosystemSections.tsx`, `integrations/diagnostics.py`, `api/app.py` | Diagnostics endpoint with verifiable states; runtime module import check; real health discovery | Diagnostics/dashboard API test PASS; build+lint PASS |
| 6 | New tenants had no provider profiles | Seed only ran for default tenant | `api/app.py` | Seed provider profiles on tenant registration | Provider lifecycle tests PASS |
| 7 | MCP session pool broken lifecycle | `anext` on asynccontextmanager; `ClientSession` not entered; cross-task `__aexit__` | `engines/federation/session_pool.py` | Correct context entry/exit in same task; removed wait_for wrappers | Real stdio tests PASS |
| 8 | CI lint/test included foreign ecosystems | `ruff check .` / `pytest` on whole tree | `.github/workflows/ci.yml`, `pyproject.toml` | Scope lint + pytest to NEXUS mainline; exclude foreign test dirs from collection | Local lint PASS, 32 tests PASS |
| 9 | Agent could attempt tool execution without scope | No unified agent tool pipeline | `agents/pipeline.py` | Explicit permission check + security event + executor enforcement | Restricted principal denied test PASS |
| 10 | Workflow could not require human approval / cancellation | Missing gates | `engines/composition/engine.py`, `api/app.py` | `requires_approval` gate with ApprovalRequest workflow; emergency stop/cancel/timeouts | Workflow test PASS (409 → approve → success; cancelled on stop) |

## Verified existing controls (not weakened)
- JWT auth + Argon2 hashing, API key HMAC scoping, tenant isolation, RBAC scopes.
- UNTRUSTED/revoked/quarantined tool execution blocked; benchmark non-executable.
- Input/output JSON-Schema validation.
- SSRF/metadata/link-local endpoint blocking and stdio shell metacharacter rejection.
- Secret pattern blocking in memory with `memory_secret_blocked` events.
- Audit + security events persisted; structured JSON logs redact sensitive keys.
- Emergency stop blocks tool and workflow execution.
- Federation credentials wiped on revoke; serialization never returns secrets;
  diagnostics verified not to contain `credential_ref`.

## Residual risks (not remediated in this mission)
1. Sandbox is an AST + subprocess boundary, not kernel/container isolation.
2. Rate limiter and cache are process-local unless Redis is configured; rate
   limiter itself remains in-memory per process (multi-worker needs shared limiter).
3. Legacy ecosystems B/C remain in the tree (orphaned, untouched); decision required.
4. `stdio` federation allows arbitrary configured commands by design (operator-trusted
   configuration); only shell metacharacters are rejected.
5. SQLite write contention under parallel workflow steps mitigated with WAL +
   5s busy timeout; production should use PostgreSQL.
6. OTel exporter endpoint unconfigured (no trace export verified).

**No unresolved critical security finding was found in NEXUS mainline changes.**
