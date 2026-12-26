# Mission 25.7 — CI/CD Pipeline

## Pipeline files
1. `.github/workflows/ci.yml` (updated):
   - Triggers: push/PR to `main`; `permissions: contents: read`.
   - `backend` job: checkout; Python 3.12; `pip install -r requirements-dev.txt` (pinned versions); scoped ruff lint on mainline; `pytest -v` (project-owned tests only); Alembic upgrade → downgrade → upgrade cycle + health check; `python main.py integration-audit`; `python main.py integration-test`; `python main.py benchmark --count 10500`.
   - `dashboard` job: Node 22; `npm ci`; `npm run build` (tsc + vite); `npm run lint` (eslint).
   - `container` job (needs backend + dashboard): `docker build -t nexus-toolx:ci .`; runs container with `APP_ENV=production`, random strong JWT/ENCRYPTION_KEY, `ALLOW_TENANT_SELF_SIGNUP=false`, `ENABLE_API_DOCS=false`, SQLite URL in `/app/data`; polls `/api/v1/ready` up to 60 s; checks `/api/v1/version`; prints logs on failure; removes container always.
2. `.github/workflows/release-image.yml` (new, prepared):
   - Triggers: tags `v*` or manual dispatch with tag input.
   - Permissions: `contents: read`, `packages: write`, `id-token: write`.
   - Uses `docker/setup-buildx-action`, `docker/login-action` (GHCR, `GITHUB_TOKEN`), `docker/build-push-action` with immutable tags (`<tag>` and `sha-<commit>`), OCI revision/source labels, `provenance: true`, `sbom: true`.
3. `.github/workflows/deploy.yml` (new, prepared, **not executed**):
   - Manual `workflow_dispatch` with `environment` (staging|production), `image_tag`, and literal `DEPLOY` confirmation; job bound to GitHub Environment `environment` so required reviewers enforce approval.
   - Validates tag characters; SSHes with secrets (`DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH`) to run `docker compose pull api worker`, `up -d --no-build api worker`, poll `http://127.0.0.1:8000/api/v1/ready`; prints compose logs on failure.
   - Uses third-party action `appleboy/ssh-action@v1.2.0` (version pinned by tag, not SHA — future hardening).

## Mapping to required stages
| Required stage | Implemented | Executed/verified locally |
|---|---|---|
| 1 Repository validation | checkout + scoped lint | yes (local) |
| 2 Dependency installation | pinned requirements; npm ci | yes (local) |
| 3 Backend lint | ruff | yes PASS |
| 4 Backend tests | pytest (44) | yes PASS |
| 5 Frontend lint | eslint | yes PASS |
| 6 Frontend tests | **absent** (no test suite/script) | NOT TESTED / missing |
| 7 Frontend build | tsc -b + vite build | yes PASS |
| 8 Type checking | included in `npm run build` (`tsc -b`) | yes PASS |
| 9 Migration verification | upgrade→downgrade→upgrade | yes (SQLite) |
| 10 Security checks | security tests in pytest; **no pip-audit/SBOM scan gate** | PARTIAL |
| 11 Container build | container job | **NOT TESTED locally (no Docker)** |
| 12 Artifact validation | `/ready` + `/version` smoke in container job | prepared, NOT TESTED |
| 13 Staging approval | GitHub Environment approval in deploy workflow | prepared; NOT TESTED |
| 14 Staging smoke tests | procedure documented; not automated workflow | BLOCKED |
| 15 Production approval | GitHub Environment `production` required reviewers | prepared; NOT TESTED |
| 16 Production deployment | deploy workflow | prepared; NOT TESTED / BLOCKED (no host) |
| 17 Post-deployment verification | readiness + version endpoint steps + docs checklist | prepared; NOT TESTED |

## Local reproducibility evidence
- `pytest -q`: 44 passed (132.09 s).
- ruff mainline: clean.
- dashboard `npm run build` + `npm run lint`: pass.
- YAML `safe_load`: all 3 workflows + compose + render parse.
- Alembic cycle: 33/1/33; benchmark: 10,500 rows; integration-audit/test: PASS with real provider BLOCKED.
- Actual GitHub Actions run: **NOT TESTED** — no commit/push/PR authorized. Secrets/environments not configured. No deployment practiced.

## Decision gates / limits
- Deployment only from approved branches (`on: workflow_dispatch` on default branch; environment reviewers); tags immutable; no secrets printed in logs (secrets passed via GitHub interpolation; SSH action masks keys).
- Production deployment requires explicit approval and owner authorization. No workflow was triggered.
- Frontend test stage and dependency vulnerability scan are gaps (documented blocker).

## Status
**PARTIAL** — CI workflow and prepared release/deploy workflows are syntactically valid and use reproducible local command equivalents; actual CI/container/release/deploy runs are **NOT TESTED/BLOCKED**.
