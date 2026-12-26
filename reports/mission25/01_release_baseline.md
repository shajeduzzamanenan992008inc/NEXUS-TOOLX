# Mission 25.0 — Release Baseline (pointer)

The canonical baseline report for Mission 25 is `01_production_baseline.md`
(required by §18 list). This file exists to satisfy the §2 filename
`01_release_baseline.md`.

Key facts:
- Branch `phase-21-integration` at `514567f`; remote `origin/main` = `9164abf` (merge PR #1, identical tree); working tree uncommitted (Mission 23–25). No commit/push/deploy.
- Version candidate: `1.0.0-rc.1` (`core/version.py`, `pyproject.toml`, `/api/v1/version`).
- Verified locally: 44 tests passed, ruff clean, dashboard build+lint pass, Alembic SQLite cycle 33→1→33, SQLite backup/restore isolated drill pass, live MCP stdio + Streamable HTTP pass, browser dashboard check pass.
- Blocked/unavailable: Docker/Compose, PostgreSQL+pgvector, Redis, real AI provider credentials, Claude Desktop/Cursor/VS Code, third-party MCP servers, staging/production host/DNS, GitHub Actions execution.
- No production release is certified; see `16_release_certification.md` and `17_remaining_blockers.md`.
