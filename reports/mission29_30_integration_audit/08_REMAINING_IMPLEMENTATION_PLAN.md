# Remaining Implementation Plan

**Priority-ordered plan to address all verified blockers and complete Mission 29 + Mission 30 integration.**

---

## Overview

| Metric | Current | Target | Gap |
|---|---|---|---|
| Verified requirements | 25/31 (M29) + 20/35 (M30) = 45/66 | 66/66 | 21 requirements |
| Blockers | 11 identified | 0 | All resolved |
| Test evidence gaps | 64 acceptance tests + some integration tests | All tests verified | 64 + α tests |
| Integration gaps | 6 documented | 0 | All wired up |

---

## Priority 1: Critical Blockers (Must resolve before any Global promotion)

### B-1: Hardened Sandbox Backend

**Current status:** Production fails closed without hardened backend (verified and working).
**Goal:** Demonstrate hardened backend or document as acceptable blocker.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 1.1 | Investigate Windows container options (Windows Sandbox, Hyper-V, Docker Desktop) | Medium | None | ☐ |
| 1.2 | If container runtime available: install and configure hardened sandbox backend | High | 1.1 | ☐ |
| 1.3 | If not available: document B-1 as critical blocker; production already fails closed | Low | None | ☐ |
| 1.4 | Verify production gate: `test_mission33_sandbox_production.py` still passes | Low | 1.2 or 1.3 | ☐ |

**Success criteria:** Either hardened backend demonstrated in production, OR documented that production fails closed and no tools can be promoted without it.

---

### B-2: No Live LLM Providers

**Current status:** 0 of 4 live providers; system blocks LLM-required tasks honestly.
**Goal:** Configure at least one provider or document as acceptable blocker.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 2.1 | Configure at least one LLM API key (openai/anthropic/gemini/ollama-local) | Medium | None | ☐ |
| 2.2 | Run provider health probe; verify marked "available" | Low | 2.1 | ☐ |
| 2.3 | If no provider configurable: document B-2 as critical blocker | Low | 2.1 | ☐ |
| 2.4 | Verify specialist execution unblocks when provider available | Medium | 2.2 | ☐ |

**Success criteria:** At least one provider configured and marked healthy; OR documented that system correctly blocks without provider instead of guessing.

---

## Priority 2: High-Priority Blockers

### B-3/B-4: 25 Absent REA Provider Binaries (22 + 3)

**Current status:** 22 binaries require licensed installs; 3 proprietary tools not runnable.
**Goal:** Procure installs or mark permanently unavailable with evidence.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 4.1 | Identify which of the 296 Temporary tools have absent binaries | Medium | B-4 data | ☐ |
| 4.2 | Procure licensed installs for required binaries | High | 4.1 | ☐ |
| 4.3 | Run native adapters on previously-absent binaries | High | 4.2 + 4.1 | ☐ |
| 4.3 | For permanently unavailable: mark in `re_tools.py` with failure_reason | Medium | 4.1 | ☐ |
| 4.4 | Re-run full 296-tool processing with updated catalog | High | 4.2 or 4.3 | ☐ |

**Success criteria:** All 296 tools individually processed; absent tools marked with evidence; remaining tools still in Temporary (not promoted to Global without hardened sandbox).

---

### B-5: PostgreSQL Integration

**Current status:** All tests use SQLite fixture; no PostgreSQL server exercised.
**Goal:** Deploy PostgreSQL or document SQLite portability.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 5.1 | Deploy PostgreSQL instance (local or docker if available) | Medium | None (or docker) | ☐ |
| 5.2 | Run test suite against PostgreSQL | High | 5.1 | ☐ |
| 5.3 | Verify SQLite→PostgreSQL portability (all schemas match) | Medium | 5.2 | ☐ |
| 5.4 | If docker available: use docker-postgres; else document portability | Medium | 5.2 | ☐ |

**Success criteria:** Full test suite runs against PostgreSQL; all schemas portable from SQLite.

---

## Priority 3: Medium-Priority Blockers

### B-6: Self-Learning Verified Traces

**Current status:** Learning engine integrated; checkpoint_data stores last_verification.
**Goal:** Demonstrate end-to-end self-learning with real evaluation operations.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 6.1 | Run an evaluation proposal through full lifecycle: create → evaluate → approve → activate → rollback if needed | High | Learning engine + storage | ☐ |
| 6.2 | Verify checkpoint_data contains verified traces from ingestion pipeline | Medium | 6.1 + ingestion pipeline | ☐ |
| 6.3 | Document traces in `reports/mission30/07_VERIFIED_SELF_LEARNING.md` | Medium | 6.1 | ☐ |
| 6.4 | Test rollback: activate then rollback; verify state restored | Medium | 6.1 | ☐ |

**Success criteria:** End-to-end lifecycle traced; rollback verified; traces documented in report.

---

### B-8: Migration 0005 Compatibility

**Current status:** Migration exists in `alembic/;` compatibility not verified.
**Goal:** Verify migration is idempotent and compatible.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 8.1 | Run `alembic upgrade head` in isolated test environment | Medium | Alembic 1.20.1 | ☐ |
| 8.2 | Verify schema matches expected new tables (Mission 30 additive) | Medium | 8.1 | ☐ |
| 8.3 | Run `alembic downgrade base` then `alembic upgrade head`; verify idempotent | Medium | 8.1 | ☐ |
| 8.4 | Document migration in `reports/mission30/` | Low | 8.2 | ☐ |

**Success criteria:** `alembic upgrade head` runs without error; schema matches; downgrade+upgrade idempotent.

---

## Priority 4: Lower-Priority Blockers

### B-7: MCP Gateway Rate Limiting

**Current status:** Not implemented; gap in security posture.
**Goal:** Implement or document as accepted gap.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 7.1 | Review `integrations/mcp_server.py` for rate limiting opportunities | Medium | MCP server integration | ☐ |
| 7.2 | If implementable: add rate limiting middleware | High | 7.1 + mcp_server.py | ☐ |
| 7.3 | If not implementable on this host: document as accepted gap | Medium | 7.1 | ☐ |
| 7.4 | Verify no security bypass possible without rate limiting | Medium | 7.2 or 7.3 | ☐ |

**Success criteria:** Rate limiting implemented OR documented as accepted gap with no bypass possible.

---

### B-9: 64 Acceptance Tests Verification

**Current status:** 64 claimed new acceptance tests across Mission 30 reports; not individually verified.
**Goal:** Run each test file and document pass/fail.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 9.1 | Run `pytest --collect-only -q` on all test files referenced in Mission 30 reports | Medium | All test files | ☐ |
| 9.2 | For each collected test: run individually; document pass/fail/exit code | High | 9.1 | ☐ |
| 9.3 | Flag any tests that fail due to env issues (document like M29's 4 installer failures) | Medium | 9.2 | ☐ |
| 9.4 | Update `reports/mission30/09_TEST_RESULTS.md` with actual results | Medium | 9.3 | ☐ |

**Success criteria:** All 64+ tests run; pass/fail documented; env failures separated and documented.

---

### B-10: Dashboard Phase 12 Wiring

**Current status:** AdminDashboardSection.tsx has tabs; not wired to `/api/v1/autonomous/*` for M30 ops.
**Goal:** Wire admin tabs to new Mission 30 endpoints.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 10.1 | Identify which `/api/v1/autonomous/*` endpoints need dashboard wiring | Medium | API router review | ☐ |
| 10.2 | Modify `AdminDashboardSection.tsx` to add Mission 30 operation tabs | Medium | 10.1 + TypeScript/React | ☐ |
| 10.3 | Wire tabs to API calls (GET/POST to mission30 ingestion/quarantine/learning endpoints) | Medium | 10.2 + API knowledge | ☐ |
| 10.4 | Verify RBAC preserved (admin/operator only) | Low | 10.3 | ☐ |
| 10.5 | Test in browser: tabs render; API calls succeed for admin; 403 for member | Medium | 10.4 | ☐ |

**Success criteria:** Admin dashboard tabs wired to Mission 30 endpoints; RBAC preserved; tested in browser.

---

### B-11: Deterministic Lockfile

**Current status:** No Python lockfile under reports/ (noted as absent in dependency audit).
**Goal:** Create deterministic lock artifact.

| Step | Action | Effort | Dependencies | Done |
|---|---|---|---|---|
| 11.1 | Run `pip freeze > reports/mission30/requirements-lock.txt` | Low | Pinned packages | ☐ |
| 11.2 | Or use `pip-tools`/`pipenv` to generate deterministic lock | Medium | pip-tools or pipenv | ☐ |
| 11.3 | Verify lockfile resolves to same package versions | Medium | 11.1 or 11.2 | ☐ |
| 11.4 | Add lockfile to `.gitignore` if not tracked; document in `06_LATEST_DEPENDENCY_AUDIT.md` | Low | 11.3 | ☐ |

**Success criteria:** `reports/mission30/requirements-lock.txt` present and verified.

---

## Complete Plan Summary

| Priority | Blocker(s) | Steps | Total |
|---|---|---|---|
| 1 (Critical) | B-1, B-2 | 4 + 4 = 8 steps | 8 |
| 2 (High) | B-3/B-4, B-5 | 5 + 5 = 10 steps | 10 |
| 3 (Medium) | B-6, B-8, B-7 | 4 + 4 + 4 = 12 steps | 12 |
| 4 (Low) | B-9, B-10, B-11 | 4 + 5 + 4 = 13 steps | 13 |

**Total steps: 43** across all blockers

**Estimated effort:** 
- Critical path (B-1, B-2): depends on host environment
- High priority (B-3/B-4, B-5): 2-3 weeks if resources available
- Medium priority (B-6, B-8, B-7): 1-2 weeks
- Low priority (B-9, B-10, B-11): 1 week

**Done when:** All 21 remaining requirements verified with reproducible evidence; all blockers either resolved or documented with acceptance criteria.
