# Mission 30 Baseline Audit

## Scope and repository state

- Repository: `D:/FTP/NEXUS-TOOLX`
- Branch: `mission-27-4`
- HEAD: `af9ce61` (`new update`)
- Working tree at Mission 30 start: modified/untracked pre-existing Mission 27–29 and platform work. No Mission 30 implementation files or `reports/mission30/` existed before this audit. Mission 30 changes are additive; no existing feature, report, or uncommitted user work was reset, cleaned, stashed, amended, committed, pushed, or deployed.
- Runtime used for verification: Python `3.15.2`; project declares `requires-python >= 3.12`.

## Existing architecture relevant to Mission 30

| Area | Existing implementation | Baseline gap addressed by Mission 30 |
|---|---|---|
| Tool registry | `registry/registries.py` (`RegistryStructureService`), `registry/service.py`, `ToolRegistryRecord`, `ToolVersion`, `TemporaryRegistry` | Registry movement exists, but there is no complete backend-enforced transition table/history, no durable ingestion queue, and no Mission 30 remediation/collaboration workflow. |
| Import | `engines/autonomous/import_policy.py`, `api/autonomous.py` | Legacy `/autonomous/import-requests` verifies synchronously and keeps its Mission 29 contract (`verified_temporary` / `verification_failed` / `pending_user_approval`). Mission 30 needs a separate staged, durable, resumable ingestion path without breaking this contract. |
| Verification / sandbox | `engines/tool_intelligence/verification.py` (`CandidateVerifier`), `execution/sandbox/static_analyzer.py`, `execution/sandbox/runner.py` | Independent manifest, static security, sandbox execution, risk-policy and final-verdict evidence already exists. Development backend is an isolated-subprocess AST sandbox and explicitly not OS-hardened; production fails closed. Docker/Podman are unavailable. |
| Dedup / benchmark | `engines/tool_intelligence/dedup.py`, `benchmark.py` | Multi-signal semantic duplicate classification and security-gated benchmarking exist; Mission 30 needs them wired into the ingestion/automated-testing gate and evidence trail. |
| Providers | `engines/autonomous/providers.py`, `models/providers/adapters.py`, `models/router/engine.py` | Honest configured-vs-probed-healthy distinction and failover selection exist; Mission 30 needs admin-configurable hybrid/online/offline policy, budgets/rate limits, and routing evidence without claiming unconfigured providers are available. |
| Learning / evaluation | `core/intelligence/learning_engine.py`, `ImprovementProposal`, `EvaluationRun`, `/improvements` endpoints | Improvement proposals/evaluations exist, but there is no versioned verified learning store with candidate evaluation, independent approval, activation and rollback. |
| Database | SQLAlchemy 2.0 ORM in `storage/models.py`, sessions in `storage/database.py`, Alembic revisions `0001`–`0004` | Mission 30 tables must be additive and get an idempotent `0005` migration. During tests `init_db()` creates tables from ORM metadata on isolated SQLite. PostgreSQL was not available for verification. |
| API | FastAPI app in `api/app.py`; routers `api/autonomous.py`, `api/registries.py`, `api/tool_center.py`, `api/tool_intelligence.py` | Add an authenticated Mission 30 admin/operator router while preserving all existing routes and RBAC. |
| Dashboard | `dashboard/src/sections/AdminDashboardSection.tsx` | Existing admin tabs cover users/tools/registry/providers/verification/harvester/security/audit; Mission 30 needs an admin operations surface. |

## Existing security invariants that must be preserved

1. Untrusted candidate code is never executed outside the sandbox runner; static/manifest gates run before sandbox execution, and failed gates skip execution.
2. Security findings cannot be waived by import policy, provider configuration, benchmark score, or AI output. High/critical/blocking findings fail closed.
3. `ALL ALLOW` / `ASK` import policy controls approval flow only; it never bypasses verification, licensing, provenance, sandbox or registry gates.
4. Global Registry eligibility requires approved/verified metadata, passing tests, clean security status, active lifecycle, enabled execution and no revocation.
5. Temporary and Quarantine registries are not public and not executable. Quarantine contains failed, suspicious or blocked tools; revoked tools cannot be released.
6. Registry verification evidence is bound to source hash, version, dependencies, policy snapshot, required stages and sandbox metadata. Client-supplied verification verdicts are rejected by `RegistryVerifyRequest`.
7. Provider configuration is not availability. Only a real health probe returning healthy marks a live LLM provider available; `local_deterministic` is a non-LLM fallback and cannot satisfy live-review requirements.
8. REA integration is NEXUS-native (`registry/metadata/re_tools.py`, `engines/reverse_engineering/*`); Mission 30 must not connect to, download from, or launch an external REA MCP server.

## Registry baseline

- Seed baseline from `registry/metadata/re_tools.py`: **6** Global REA tools and **296** Temporary REA tools per seeded tenant.
- `TemporaryRegistryStatus` values: `PENDING_VERIFICATION`, `AI_LIMIT_PAUSED`, `PROVIDER_UNAVAILABLE`, `TESTING_IN_PROGRESS`, `VERIFICATION_BLOCKED`, `READY_FOR_PUBLICATION`, `SECURITY_FAILED`, `VERIFICATION_FAILED`, `REJECTED`, `APPROVED`.
- Scope groups: Global (`global`, only when eligible), Temporary (`temporary`), Quarantine (`quarantine`), plus private `personal`/`project`.

## Test and tooling baseline

- Collected tests at audit start: **147** across 20 test files (`pytest --collect-only -q`).
- `tests/test_mission29_autonomous.py` preserves the Mission 29 import contract: ALL_ALLOW returns synchronous `verified_temporary`; ASK returns `pending_user_approval`; unsafe candidates are rejected or held for approval. Mission 30 must not break these tests.
- Known pre-existing environment issue from `reports/mission33/FINAL_VERIFICATION_REPORT.md`: 4 `tests/test_mission2_installer.py` tests fail in subprocesses when the isolated HOME/APPDATA hides user-site packages; they pass with the user-site path on `PYTHONPATH`. This was not caused by Mission 30.
- Test database fixture (`tests/conftest.py`): isolated SQLite per test, sandbox work directory under `tmp_path`, provider API keys cleared.
- No Docker or Podman CLI was available in the prior verification run; hardened sandbox isolation and real PostgreSQL integration remain pre-existing blockers.

## Dependencies at baseline

Pinned in `requirements.txt` / `requirements-dev.txt` and mirrored in `pyproject.toml`:

- Runtime: `mcp==2.4.1`, `fastapi==0.168.5`, `uvicorn[standard]==0.58.0`, `pydantic==2.14.4`, `email-validator==2.4.0`, `pydantic-settings==2.16.4`, `sqlalchemy==2.1.10`, `alembic==1.20.1`, `psycopg[binary]==3.2.11` (baseline file value `3.3.11`), `aiosqlite==0.22.1`, `httpx==0.29.0`, `argon2-cffi==25.1.0`, `PyJWT==2.15.1`, `cryptography==50.0.0`, `jsonschema==4.26.0`, `psutil==7.2.2`, `python-dotenv==1.2.4`, `python-multipart==0.0.37`, `PyYAML==6.0.5`, `opentelemetry-api==1.46.2`, `redis==6.4.0`.
- Dev: `pytest==9.2.0`, `pytest-asyncio==1.5.0`, `ruff==0.17.8`.
- Dashboard lockfile `dashboard/package-lock.json` is present. Lockfiles are absent for Python at baseline; Mission 30 adds a deterministic lock artifact under `reports/mission30/` after verification rather than rewriting package pins without compatibility evidence.

## Mission 30 design constraints derived from baseline

- Add a separate staged ingestion endpoint/service so Mission 29 synchronous behavior remains intact.
- Reuse `RegistryStructureService`, `CandidateVerifier`, `SemanticDeduplicator`, `ToolBenchmarkEngine`, `ProviderCoordinator`, and the existing audit/security event helpers rather than creating parallel registries or verifiers.
- Store durable queue state, transition history, remediation cases, quarantine collaboration, provider policy and verified learning versions in additive ORM tables with an idempotent migration.
- Keep execution offline-first where possible; when a live AI provider is genuinely required and unavailable, persist the job in a paused/blocked state with a checkpoint instead of fabricating completion.
- Require separation of duties for security-sensitive patches and learning activation: an AI author cannot be the independent approver; unresolved findings block promotion.
- Document honest limits: hardened OS/container sandbox, real PostgreSQL, Docker/Podman, and live external providers are not available unless actually verified.
