# Mission 3.1 — 04 Three-Registry Security Verification

Method: code review of `registry/registries.py`, `api/registries.py`, `registry/service.py`, `engines/tool_discovery/engine.py`, `engines/lifecycle/engine.py`, `execution/runtime/executor.py`, `api/app.py` (approval bridge); execution of `tests/test_registry_structure.py` (7 tests); runtime probes against a temporary isolated database reproducing alternate execution paths (REST execute, approval-approved execute, cross-tenant execute, direct DB tampering). No untrusted tool code was executed outside the built-in AST sandbox (`isolated_subprocess_ast_sandbox`).

## 1. Backend enforcement model (as found)

- Membership is `ToolRegistryRecord.registry_scope` ∈ `global | temporary | quarantine | personal | project`, plus `TemporaryRegistry` submission rows for status/checkpoints.
- `global_eligibility_clause()` / `is_global_eligible()` require: scope `global`, trust `APPROVED`, test in `passed|approved`, security not in `failed|quarantined|suspicious|blocked|rejected`, not revoked, not benchmark, `execution_status == enabled`, `lifecycle_status == active`.
- `registry_of(tool)` classifies any record: revoked/quarantined → `quarantine`; eligible → `global`; global/temporary scoped but ineligible → `temporary`; otherwise `private`.
- Direct registration downgrades `global`/`temporary`/`quarantine` scopes to `personal`.
- Discovery visibility = own personal/project tools OR `global_eligibility_clause()`. `scope=temporary|quarantine` filter requires ADMIN/OPERATOR and is tenant-only.

## 2. Execution-gate defect found and fixed

**Before fix:** `SecureExecutionEngine.execute_tool` checked only `is_revoked` / trust `REVOKED|QUARANTINED`, benchmark source, and `UNTRUSTED` without approval. It never checked Temporary/Quarantine scope, `execution_status`, `lifecycle_status`, or Global eligibility. A non-native tool needs autonomy L3 or an approval; new tenants default to L2, but a backend-verified approval satisfied the gate.

Probe results before fix (`probe_temp_exec3.py`, isolated DB, real sandbox):
| Scenario | Before fix | After fix |
|---|---|---|
| Tool promoted to Temporary `READY_FOR_PUBLICATION` (trust VERIFIED, execution `not_verified`); dev requests approval, admin approves, dev executes | **200 success** (`{"executed": true}`) | **403 security_violation** |
| Global-scoped APPROVED tool with `execution_status=disabled`, `lifecycle_status=archived`, approved request | **200 success** | **403 security_violation** |
| Another tenant executes Global-scoped APPROVED tool with `test_status=pending` (not in Global list), approved request | **200 success** | **403 security_violation** |

**Fix:** executor now computes `registry_of(tool)` and:
- blocks `quarantine`/revoked/quarantined → 403 + high-severity security event;
- blocks `temporary` (non-eligible global-scoped, temporary scope, or disabled/archived global tool) → 403 + security event, even with approval or L3+;
- allows `global` only when `is_global_eligible(tool)` is true (cross-tenant allowed as before);
- requires tenant match for `private`.

Regression coverage: `test_temporary_and_ineligible_global_tools_never_execute` (asserts 403 with a real approved request, across tenants, plus Global list exclusion).

## 3. GLOBAL invariants

| Invariant | Evidence | Status |
|---|---|---|
| Only authorized, verified, approved, publication-eligible tools are discoverable | `test_global_registry_contains_only_verified_approved_public_tools`: listing only returns records satisfying every gate; tampering calculator `trust_status=UNTRUSTED` removes it from both `/registries/global` and `/tools` discovery; restoring APPROVED returns it | PASS |
| Only such tools are executable | New executor gate blocks ineligible global tools even across tenants and with approval; eligible native calculator executes cross-tenant (200, `6*7=42`) | PASS |
| Direct registration cannot publish | `factory` with `registry_scope=global|temporary` creates `personal` record; verified by test | PASS |
| Private discovery isolation | Discovery OR-clause only exposes own private tools + public global; temporary/quarantine never appear | PASS |
| Tenant isolation on registry listings | Temporary/Quarantine list require ADMIN/OPERATOR and filter `tenant_id == principal.tenant_id`; other tenant admin sees total 0; other tenant member gets 403 | PASS |
| Publication is only via verification + approval | `/temporary/{id}/verify` → `READY_FOR_PUBLICATION`; `/publish` requires ADMIN/OPERATOR + gates + passed tests; approval bridge `publish_after_approval` re-checks `READY_FOR_PUBLICATION` and gates; hard-gate test forces an ApprovalRequest and gets 422 while row stays pending | PASS |
| New version requires re-verification | `add_version` sets UNTRUSTED/pending and moves Global tool to Temporary `PENDING_VERIFICATION`, `execution_status=not_verified`, reason recorded | PASS |
| **Licensing requirements enforced** | `license_spdx` is stored in `ToolProvenance` but never checked by executor/registry before global execution | **NOT IMPLEMENTED** |

## 4. TEMPORARY invariants

| Invariant | Evidence | Status |
|---|---|---|
| Pending and AI-limit-paused tools remain private and non-executable | Not in `/tools` discovery; `scope=temporary` discovery returns 403 for developers; executor now blocks all Temporary tools (403) even with approval; lifecycle/global list exclude them | PASS |
| Checkpoints preserve completed tests and outstanding verification tasks | `TemporaryRegistry.checkpoint_data` merges checkpoints; `stages_completed/stages_total`, `ai_provider_checkpoint`, `failure_reason` persisted; pause stores provider checkpoint (`openai:gpt-test` verified); resume clears `failure_reason` and returns `PENDING_VERIFICATION` | PASS (structured status/checkpoint data; no automated resume trigger) |
| Verification resumes when provider capacity returns | Resume endpoint transitions paused/unavailable/blocked → `PENDING_VERIFICATION`; verify endpoint records pass/fail, score, stages; no automatic provider-capacity watcher exists | PASS for manual/API resume; auto-resume NOT IMPLEMENTED |
| Unverified/paused cannot publish | Publish before verification returns 422; verify with `passed=true` sets `READY_FOR_PUBLICATION`; `critical_failure` forces Quarantine; `READY_FOR_PUBLICATION` requires VERIFIED/APPROVED trust + passed tests + clean security | PASS |
| Submission failure routes correctly | Security failure/suspicious/critical failure → Quarantine with categories `failed`/`suspicious`/`blocked`; non-critical failure → `VERIFICATION_FAILED`; rejection → Quarantine Blocked/`REJECTED` | PASS |

## 5. QUARANTINE invariants

| Invariant | Evidence | Status |
|---|---|---|
| Failed, suspicious, blocked, revoked tools cannot execute | Executor blocks quarantine (403); revoked trust also blocked; test asserts 403 for failed tool and manual quarantine of a published calculator | PASS |
| Release requires authorized re-verification | Release requires ADMIN/OPERATOR (`require_role`); developer gets 403; release moves to Temporary `PENDING_VERIFICATION`, trust ANALYZED, tests pending, execution `not_verified`; must verify + publish again to become Global. Release of manually-quarantined private tool restores `personal` scope. Revoked tools cannot be released (403/409) | PASS |
| Quarantined tools cannot leak into Global discovery | Global eligibility requires scope `global` + APPROVED + test passed + execution enabled + active; quarantine sets scope quarantine, QUARANTINED trust, execution disabled, security quarantined, tests failed for failed/suspicious; tests confirm absence from global list and discovery | PASS |
| Cross-tenant admin cannot act on another tenant's quarantine | `_get_tool` requires tenant match; only owning tenant's admins/operators manage its tools (returns 404/403) | PASS (tenant-scoped admin model; no platform super-admin) |

## 6. Alternate execution paths checked

- **REST `/tools/{id}/execute`** — guarded by new executor gate (tests + probe).
- **MCP `nexus_execute_tool`** — calls the same `SecureExecutionEngine.execute_tool`; gate applies. Not separately probed over protocol for this case, but the code path is identical.
- **Workflow composition** — step execution goes through the executor; same gate.
- **Approval bridge** — `approvals_decide` for `promote_tool_global` calls `publish_after_approval`/`reject_after_approval`; hard gates reject a forced pending submission and leave the request pending.
- **Lifecycle transitions** — `QUARANTINED` syncs to Quarantine; `APPROVED` from Temporary publishes only when gates pass; `REVOKED` moves to Quarantine Blocked and cannot release; `QUARANTINED → ANALYZED` releases to private/Temporary depending on prior scope.
- **Revocation** — `revoke_tool` / lifecycle REVOKED call `sync_revoked`, set `is_revoked`, trust REVOKED, execution disabled, scope quarantine, `REJECTED` (Blocked).
- **Discovery/recommend/category summary** — all use `_visibility_for` (own private + global eligible only).
- **Background tasks** — no worker job executes registry tools; the worker handles proposals/backup/healthcheck only.
- **Dashboard actions** — Publish/Pause/Resume/Reject/Release call the same REST endpoints; authorization is server-side. Not click-tested in a browser.

## 7. Remaining registry gaps

1. Licensing enforcement for Global tools: NOT IMPLEMENTED.
2. Automatic verification resume on provider capacity recovery: NOT IMPLEMENTED (manual/API resume exists).
3. Temporary/Quarantine listing and actions are tenant-scoped: a tenant admin does not see another tenant's quarantine entries; a Global tool contributed by tenant A can be quarantined by tenant A's admins only. Acceptable per tenant-isolation model, noted for Mission 3 platform-admin design.
4. Verification completion currently trusts the caller of `/temporary/{id}/verify` with `tools:test` (developers can record their own pass/fail outcome). `READY_FOR_PUBLICATION` still requires admin/operator publish, but the verify endpoint is self-attested. Risk noted; not changed because existing workflow/tests rely on contributor verification (`dev` verifies, `admin` publishes).
