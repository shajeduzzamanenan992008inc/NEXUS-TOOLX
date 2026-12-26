# Changelog

All notable changes to NEXUS TOOLX are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
Semantic Versioning. The application version source is `core/version.py`.

## [Unreleased] — Mission 24/25 hardening

### Security
- Approval is now verified from persisted `ApprovalRequest` rows; client-supplied
  `has_approval` flags are removed from tool and workflow execution APIs.
- Self-registration can no longer assign `admin` or `operator` roles in an existing
  tenant; new-tenant self-signup can be disabled with `ALLOW_TENANT_SELF_SIGNUP=false`.
- Production startup refuses weak/missing `JWT_SECRET`/`ENCRYPTION_KEY`, debug mode,
  wildcard CORS, enabled sandbox networking, API docs, or open tenant self-signup.
- Credential key rotation supported via `ENCRYPTION_KEY_PREVIOUS` (decrypt fallback).
- External MCP tool output is bounded (size, items, nesting depth) before use.
- Security headers add CSP, Permissions-Policy, and HSTS (production).
- `/api/v1/ready` returns 503 when the database is unavailable; `/api/v1/health`
  hides configuration warnings in production; `/docs` is disabled in production.
- Fixed autonomy enforcement so an explicitly approved operation satisfies a
  higher required autonomy level (previously approval raised an authorization error).

### Fixed
- MCP Streamable HTTP client unpacked three values from `streamable_http_client`;
  the installed SDK yields two. Both the session pool and tests are fixed.
- PostgreSQL URLs from Render/Railway (`postgres://`, `postgresql://`) now map to the
  installed `psycopg` driver automatically.
- SQLite backup uses the online backup API (WAL-consistent) and restores verify
  integrity and required tables; isolated restore paths are supported for drills.
- Worker handles SIGTERM/SIGINT gracefully and exits after the current job.

### Added
- `GET /api/v1/version`, `GET /api/v1/ready`.
- `POST /api/v1/tools/{id}/request-approval` for untrusted/high-autonomy tools.
- Production Dockerfile hardened, `.dockerignore`, hardened `docker-compose.yml`,
  updated `render.yaml`, CI container smoke job, release image workflow, and a
  prepared approval-gated deploy workflow.
- Deployment, operations, security baseline, release process, and backup/rollback docs.
- Mission 24 and Mission 25 verification reports.

## [1.0.0-rc.1] — Mission 23 integration baseline

### Added
- Unified diagnostics endpoint and runtime engine status verification.
- Real MCP stdio client/federation lifecycle tests; external MCP execution bridge;
  encrypted `stdio_env` storage.
- Provider health checks, model discovery, retries, error classification, streaming,
  and explicit deterministic-fallback labeling.
- Agent execution pipeline with tool permission enforcement and memory update.
- Workflow branching, bounded parallel execution, retries, approval gates,
  cancellation, and history.
- Real dashboard status from diagnostics; provider/federation health actions.
- Alembic upgrade/downgrade verification and SQLite `busy_timeout`.
