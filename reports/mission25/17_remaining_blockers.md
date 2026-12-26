# Mission 25.17 — Remaining Blockers & Required Owner Actions

## Blocking production certification
| # | Blocker | What was done | What is needed |
|---|---|---|---|
| 1 | No Docker/Compose runtime on workstation | Hardened Dockerfile, `.dockerignore`, compose, Render, CI container job; YAML parsed | Run `docker build` / `docker compose up` on a Docker host or in GitHub Actions; verify non-root, read-only FS, `/api/v1/ready`, worker startup |
| 2 | No staging or production host/domain/TLS/DNS | Deployment guide, Caddy example, staging plan, approval-gated deploy workflow prepared | Owner provides host, domain, DNS authorization, staging secrets; execute staging scenarios A–I; configure HTTPS/certificate |
| 3 | No PostgreSQL + pgvector runtime | `psycopg` URL normalization, pool config, SQLite migration cycle/backup verified, PG procedures documented | Provision PostgreSQL 16 + pgvector; run Alembic + SQL migrations, API tests, concurrency, `pg_dump`/`pg_restore` isolated restore drill |
| 4 | No real AI provider credentials | Provider runtime health/models/retry/stream and mock tests; honest `unconfigured`/fallback labels | Owner supplies keys in staging; run live health/models/invoke/stream/failover verification |
| 5 | No Redis runtime | Cache fallback + diagnostics warning; Redis config in compose/render | Provision Redis 7; verify connectivity, fallback, shared cache/queue behavior; decide whether app-level shared limiter is needed |
| 6 | GitHub Actions / release image / deploy never run | CI updated with container job + migration cycle; `release-image.yml`, `deploy.yml` prepared, YAML valid | Owner approves commit/push/PR; run CI; configure GitHub Environments/secrets/reviewers; publish image with provenance |
| 7 | Claude Desktop / Cursor / VS Code apps and third-party MCP servers unavailable | Config files `config/mcp_clients/*.json` validated; real SDK stdio + HTTP verified | Test actual client apps on a workstation; test against an external MCP server |
| 8 | Real deploy rollback not executed | Runbook in `docs/operations.md`/`13_rollback_runbook.md`; SQLite restore drill verified | Perform rollback drill on staging with previous immutable image and DB compatibility verification |

## Known engineering limitations (not hidden, not necessarily blockers for RC evaluation)
1. **Worker Docker healthcheck**: compose/image healthcheck checks HTTP `/api/v1/ready`; worker process has no HTTP server, so container health may report unhealthy. Needs worker-specific liveness (heartbeat file/process check) or compose override before production.
2. **Job-claim race**: worker selects one queued job then updates without row lock (`FOR UPDATE SKIP LOCKED`/lease); concurrent workers could process the same job. Single worker recommended; fix before horizontal scaling.
3. **Workflow scheduling**: cron/interval scheduling not implemented; workflow timeout path not live-tested; parallel steps commit independently.
4. **MCP HTTP auth**: Streamable HTTP server has no built-in request authentication; must stay loopback/private or behind authenticated proxy. Cold stdio/HTTP startup ~9–10 s; federation discovery closes sessions instead of reusing across calls.
5. **Rate limiting & request size**: app-wide rate limiter absent; body size limit only in reverse-proxy example. Enforce at proxy/WAF.
6. **Security depth**: sandbox is AST + subprocess, not kernel/container isolation; legacy ecosystems B/C still in repo; no `pip-audit` dependency scan; OTel exporter not configured; no backup retention automation.
7. **Frontend**: no frontend unit tests; preview native click did not activate some React handlers during automated check (DOM-triggered clicks used); no full device-matrix responsiveness test.
8. **Specialists deterministic**: agent pipeline and specialist algorithms are deterministic orchestration, not LLM reasoning; model-driven specialists not implemented.

## Non-blocking observations
- Local `main` is behind `origin/main` (`f8b0746` vs `9164abf`); remote `phase-21-integration` deleted after PR merge. Integration plan in `reports/mission24/04_git_integration_plan.md`; no commit/push performed.
- Legacy foreign tests/lint remain excluded from mainline CI by design.
- Two SQLite benchmark runs varied (1,090 vs 1,499.7 rows/s); treat as environment-dependent observations, not guarantees.

## Owner authorization needed for next step
- Commit on a new branch from `origin/main`, push, open PR, run GitHub Actions.
- Provision staging (host/DNS/TLS/PostgreSQL/Redis/secrets) and run staging + rollback drills.
- Supply provider credentials and test real provider calls.
- Approve production release only after gates in `16_release_certification.md` pass.
