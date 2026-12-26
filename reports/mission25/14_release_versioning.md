# Mission 25.14 — Release & Version Management

## Implemented
- **Single version source:** `core/version.py` → `__version__ = "1.0.0-rc.1"`; `pyproject.toml` version `1.0.0-rc.1` (matches).
- **Build identity:** `build_info()` reads optional env `NEXUS_BUILD_ID` (default `dev-local`) and `NEXUS_GIT_COMMIT` (default `unknown`); `GET /api/v1/version` returns `product`, `version`, `build_id`, `git_commit`, `environment`; `/api/v1/health` includes `version: 1.0.0-rc.1`; MCP server metadata/status resource uses the same version source.
- **Changelog:** `CHANGELOG.md` created (Keep a Changelog style) with Unreleased hardening and `1.0.0-rc.1` summary.
- **Semantic versioning & process:** `docs/release_process.md` defines SemVer, RC suffix, release procedure, artifact checklist, approval gates.
- **Artifact identification / provenance:** `.github/workflows/release-image.yml` (prepared, not executed) builds/pushes `ghcr.io/<repo>:<tag>` and `:sha-<commit>` with OCI revision/source labels, BuildKit provenance, and SBOM on `v*` tags or manual dispatch. CI container build tags `nexus-toolx:ci`. Compose supports immutable `${IMAGE_TAG}` for API/worker.
- **Version endpoint tests:** `test_release_endpoints_headers_and_url_normalization` asserts version `1.0.0-rc.1`, build_id/git_commit present, health version, ready 200.

## Not done / not verified
- No git tag `v1.0.0-rc.1` created (no commit/tag/push authorization).
- No release image built/pushed; no SBOM/provenance artifact generated (Docker/GitHub unavailable).
- Release notes have not been published; `CHANGELOG.md` is the local draft.
- Version display in dashboard not explicitly shown; `/version` and health expose it; dashboard shows product/sections, no version badge verified.
- Older Mission 23 docs/reports refer to version `"1.0.0"` where they record historical state; Mission 24/25 docs use `1.0.0-rc.1`.

## Status
**PASS (source-level versioning/endpoints/changelog)**; artifact/tag/publication workflow **NOT TESTED / BLOCKED** (requires commit/push/registry access and Docker).
