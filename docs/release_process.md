# NEXUS TOOLX — Release & Version Management

## Versioning

- Semantic Versioning: `MAJOR.MINOR.PATCH`, pre-release suffix such as
  `1.0.0-rc.1`.
- Single source of truth: `core/version.py` (`__version__`). `pyproject.toml`
  version must match. `/api/v1/version` and `/api/v1/health` expose the version.
- Current candidate: **`1.0.0-rc.1`** (not a final GA release).

## Build identity and provenance

- Inject `NEXUS_BUILD_ID` (pipeline run ID or timestamp) and `NEXUS_GIT_COMMIT`
  (full commit SHA) at build/deploy time. `/api/v1/version` reports:
  `product`, `version`, `build_id`, `git_commit`, `environment`.
- Container images are tagged with an immutable `sha-<commit>` plus a release
  tag (`1.0.0-rc.1`). Release workflow
  `.github/workflows/release-image.yml` publishes to
  `ghcr.io/<owner>/nexus-toolx` with OCI provenance and SBOM on `v*` tags.
- Never deploy `latest` to production when an immutable tag is available.

## Release procedure

1. **Freeze changes** on a release branch from `main`.
2. **Run checks** locally or via CI:
   - `ruff check` on mainline paths
   - `pytest -v` (all project-owned tests)
   - `python main.py integration-audit`, `python main.py integration-test`
   - Alembic `upgrade head` → `downgrade base` → `upgrade head`
   - `python main.py benchmark --count 10500`
   - `cd dashboard && npm ci && npm run build && npm run lint`
   - Docker image build + `/api/v1/ready` smoke test (CI container job)
3. **Update `CHANGELOG.md`** and bump `core/version.py` /
   `pyproject.toml` consistently.
4. **Commit and tag**: `v1.0.0-rc.1` (requires explicit owner authorization; do
   not commit/push/tag without approval).
5. **Build and publish image** via `release-image.yml`; record image digest,
   commit SHA, and build ID in the release notes.
6. **Deploy to staging** with environment approval; run smoke scenarios from
   `reports/mission25/15_production_test_results.md` using synthetic data only.
7. **Production approval gate**: GitHub Environment `production` required
   reviewers approve `.github/workflows/deploy.yml` run with the staged image tag.
8. **Post-deployment verification**: `/api/v1/ready` 200, `/api/v1/version`
   expected version/SHA, login, diagnostics, worker job processing, logs clean;
   keep previous image tag for rollback (`docs/operations.md` §5).
9. **Publish release notes** with compatibility matrix, known issues, and
   external dependency requirements.

## Compatibility notes

- Database: SQLite for dev/small deployments; PostgreSQL + pgvector recommended
  for production. Migration `0001_initial_schema` is the only Alembic revision.
- MCP clients: stdio verified with NEXUS server; Streamable HTTP verified with
  official SDK client; Claude Desktop/Cursor/VS Code configs provided but apps
  not run here; third-party servers not tested.
- Providers: real provider calls require owner-supplied credentials; deterministic
  local fallback is explicitly labeled.
- Deployment: Docker Compose canonical; Render config updated but not deployed.

## Release artifacts checklist

- [ ] `CHANGELOG.md` updated
- [ ] Version consistent (`core/version.py`, `pyproject.toml`)
- [ ] Test report attached (`reports/mission24/11_ci_and_test_results.md`)
- [ ] Security summary attached (`reports/mission24/03_security_audit.md`)
- [ ] Migration summary attached (`reports/mission24/09_database_migration_validation.md`)
- [ ] Known issues & blockers attached (`reports/mission25/17_remaining_blockers.md`)
- [ ] Image digest / build provenance recorded
- [ ] Rollback plan acknowledged by operator
