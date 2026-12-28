# Mission 3.1 — 01 GitHub Actions Failure Analysis

## 1. Latest failed runs (via `gh run list` / `gh run view`)

| Run ID | Event / branch | Commit | Result | Duration | Root cause evidence |
|---|---|---|---|---|---|
| 52062984875 | push `main` | `e2d1efe` "Create codeql.yml" | failure (dashboard 36s, backend 41s, container skipped) | 47s | Both jobs fail at step `Run actions/checkout@v4`: `couldn't find remote ref e2d1efeb773491effa9f95428c104ad19224206cec0fbd1d091e1a8ad231c59b` (`The process '/usr/bin/git' failed with exit code 128`). `git ls-remote origin main` now returns exactly `e2d1efe... refs/heads/main`, so the ref exists now; this looks like a race/transient during the push. It is not a test or build failure. |
| 52060831427 | push `main` (PR #9 merge) | `fa3f681` | failure | 8s | Annotation: "The job was not started because recent account payments have failed or your spending limit needs to be increased." Jobs `dashboard`, `backend` not started; `container` skipped. |
| 52060777225 | pull_request (`mission-27-4`) | `9c5fb97` | failure | 9s | Same billing/spending-limit annotation for `backend` and `dashboard`. |
| 51962916852 / 51962899665 / 51945100492 / 51945087696 / 51928142592 / ... | earlier pushes/PRs | older | failure | 8–22s | Same pattern; every recent `NEXUS TOOLX CI` failure is account-level (no steps executed) or checkout-ref. No workflow has reached lint/test steps on GitHub since at least 2026-12-26. |

### Root cause classification
1. **Account billing / Actions spending limit** — external to the repository. It prevents `backend`, `dashboard` and `container` jobs from starting. It cannot be fixed in code. **BLOCKED until the GitHub account owner resolves Billing & plans / spending limit.**
2. **Checkout "couldn't find remote ref" on run 52062984875** — transient ref race at push time; main currently equals that SHA. Re-running the workflow after billing is restored should confirm.
3. **Latent code/workflow defects that would have failed once jobs started** — found by local reproduction and fixed (see §3): Dockerfile missing `nexus_installer`; container smoke env rejected by production validation; dependency pin drift.
4. **CodeQL workflow** (`origin/main:.github/workflows/codeql.yml`, new commit `e2d1efe`): the GitHub-created default matrix includes languages not present in this repository (`c-cpp`, `csharp`, `go`, `java-kotlin`, `swift`) plus `actions`, `javascript-typescript`, `python`. It uses `actions/checkout@v7` and `github/codeql-action/init|analyze@v4`. A CodeQL run is `in_progress` (13+ min at time of check). This workflow is not part of this branch's working tree; not modified. It will likely cost Actions minutes on languages with no code and is subject to the same billing block.

Minor warnings in logs: `actions/checkout@v4` targets Node 20 and is forced onto Node 24 (deprecation notice).

## 2. Local reproduction of every CI step

Environment: Windows 10 19045, Python 3.12.16 (`.venv`), node v26.13.0 (CI uses 22), npm 11.20.0, Docker not installed (container steps cannot run locally).

| CI step | Local command / outcome | Result |
|---|---|---|
| Dependency resolution | `pip install --dry-run -r requirements-dev.txt` (before fix) → exit 0, would install `cryptography-46.0.7`; updated pins now match installed 50.0.0 | PASS (after pin fix) |
| Ruff (`ruff check` exact CI path list) | `All checks passed!`, exit 0 | PASS |
| Pytest full suite | Before changes: `88 passed in 362.19s`; after fixes (final run, see report 05) | PASS |
| Alembic cycle (`upgrade head` → health → `downgrade base` → `upgrade head` → health) | All exit 0; `check_db_health()` healthy; fresh migrated DB contains all 52 ORM tables/columns including `temporary_registry` | PASS |
| `python main.py integration-audit` | overall `PASS`; checks `modules, config, registry, providers, mcp_server, agents, api` all `PASS`; exit 0 | PASS |
| `python main.py integration-test` | overall `PASS`; stages `auth_jwt, mcp_e2e_discover_and_execute, secure_execution_governance, memory_roundtrip, multi_agent_collaboration, security_isolation` PASS; `real_provider_e2e` BLOCKED (no provider keys); exit 0 | PASS (1 stage BLOCKED) |
| `python main.py benchmark --count 10500` | 10,500 inserted; 1,146.5 rows/s; insert 9.16 s; pagination 333.6 ms; category filter 18.5 ms; keyword search 312.7 ms; aggregation 489.7 ms; SQLite 10.62 MB; exit 0 | PASS |
| Dashboard `npm ci` lockfile consistency | `npm ci --dry-run` exit 0 (no package-lock drift) | PASS |
| Dashboard `npm run build` (`tsc -b && vite build`) | exit 0; 1,580 modules; dist JS 174.00 kB (gzip 54.35 kB), CSS 4.84 kB; ~11–16 s | PASS |
| Dashboard `npm run lint` (`eslint .`) | exit 0 | PASS |
| Container build + smoke test | `docker` not found on this machine | NOT VERIFIED locally |

## 3. Defects found and fixed from local reproduction

1. **Dockerfile missing `nexus_installer`** — `main.py` executes `from nexus_installer.cli import ...` for every CLI command (including `api`), but the runtime image never copied the package. `python main.py api` in the image would crash before starting uvicorn. Fixed: `COPY nexus_installer ./nexus_installer`.
2. **Container smoke env invalid for production validation** — the workflow ran `APP_ENV=production` with `DATABASE_URL=sqlite:////app/data/nexus_toolx.db` and no `REDIS_URL`. `Settings.production_config_errors()` returns `['PostgreSQL is required for production instead of SQLite.', 'REDIS_URL must be set for production distributed coordination.']` and the app refuses startup. Fixed: the `container` job now declares `postgres` (`pgvector/pgvector:pg16`) and `redis` (`redis:7-alpine`) service containers with health checks and passes PostgreSQL `DATABASE_URL`, `REDIS_URL`, `CORS_ORIGINS=https://nexus.example.com`, and `SANDBOX_ALLOW_NETWORK=false`. This has not been run on GitHub (billing block) and could not be run locally (no Docker).
3. **Dependency pin conflict + revert** — `requirements.txt` and `pyproject.toml` pinned `cryptography==46.0.7` on the working branch while `origin/main` had 50.0.0 from PR #6 (the branch predates that merge). 4 open Dependabot alerts require >= 48.0.1/49.0.0/50.0.0. Fixed: restored PR #6 files from `origin/main` (also `actions/spotify_mcp_server/package.json` + lock) and bumped `pyproject.toml` to `50.0.0`; both dependency files now match (21/21 pins identical).
4. **Test fixture conflict with the new registry invariant** — `test_mission24_security_and_release.py::test_client_has_approval_flag_cannot_bypass_tool_or_workflow_approval` set a Global-scoped calculator to `UNTRUSTED` and expected execution after approval. Under the three-registry rule such a tool is Temporary/Quarantine and must not execute. The fixture now makes the calculator tenant-private before making it UNTRUSTED. All assertions (forged flag 403, viewer cannot decide 403, approved execution 200, workflow approval 409→200, re-decide 409) are unchanged. The new invariant itself is covered by the new test in `tests/test_registry_structure.py`.

## 4. CI workflow assessment (remaining notes)

- `.github/workflows/ci.yml`: jobs `backend`, `dashboard`, `container`; triggers push/PR to `main`; `permissions: contents: read`. No cache for pip/npm, no concurrency group, tests are sequential (pytest defaults to single worker). Ruff path list matches files that exist and passes.
- `deploy.yml` is `workflow_dispatch` with approval-gated environment; not exercised. `release-image.yml` triggers on `v*` tags; not exercised.
- `codeql.yml` (new on `main`, not in this branch): default matrix includes unsupported languages; consider trimming to `python`, `javascript-typescript`, `actions`.
- **GitHub Actions results cannot be declared green until billing is restored and the workflow is re-run.** Local equivalents all pass.
