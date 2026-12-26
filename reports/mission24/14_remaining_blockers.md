# Mission 24 — Remaining Blockers

| # | Blocker | Impact | What is needed | Status |
|---|---|---|---|---|
| 1 | No real AI provider credentials (OpenAI/Anthropic/Gemini) and no running Ollama | Real provider health/model discovery/invoke/streaming/rate-limit behavior unverified | Owner supplies keys in an authorized environment; run live provider checks | **BLOCKED** |
| 2 | Claude Desktop, Cursor, VS Code MCP apps not installed | Actual third-party client app compatibility unverified | Test on workstation with these apps using `config/mcp_clients/*.json` | **BLOCKED** |
| 3 | No third-party external MCP server | Cross-vendor federation interop unverified | Provide an authorized external MCP server/URL | **BLOCKED** |
| 4 | No Docker / Docker Compose runtime | Production image build, compose stack, container health/non-root/read-only verification unverified | Run `docker build` + `docker compose up` on Docker host; CI container job on GitHub | **BLOCKED / NOT TESTED** |
| 5 | No PostgreSQL + pgvector server | PG migrations, indexes, pgvector, pooling, concurrency, pg_dump/pg_restore unverified | Provision authorized PostgreSQL 16 + pgvector; run `alembic upgrade head`, API tests, restore drill | **BLOCKED** |
| 6 | No Redis server | Redis cache/queue/shared rate limiter unverified; memory fallback only | Provision Redis 7 and test failover/fallback | **BLOCKED** |
| 7 | GitHub Actions / release image / deploy workflow never executed | CI pipeline, image provenance, approval-gated deploy unverified | Owner approves commit/push/PR; run workflows with environments/secrets configured | **NOT TESTED** (no push authorized) |
| 8 | No staging/production host, domain, or DNS authorization | Staging deployment and scenarios A/B/G/I staging runs unverified | Owner provides environment credentials and authorization | **BLOCKED** |
| 9 | Workflow scheduling not implemented; workflow timeout not tested live; parallel atomicity limited | Cron/interval workflows absent; timeout path untested | Mission 25+ feature work; add timeout test | Known limitation |
| 10 | No app-wide API rate limiter; MCP Streamable HTTP has no built-in auth | Abuse protection depends on reverse proxy; MCP HTTP must stay private/proxied | Configure rate limits/auth at proxy; optionally implement in-app limiter | Documented residual risk |
| 11 | No frontend unit tests; no dependency vulnerability scan (`pip-audit`) | Regression/vuln detection gaps | Add frontend test setup and `pip-audit` in CI | NOT TESTED |
| 12 | Legacy ecosystems B/C untouched, foreign tests failing if run globally | Repo hygiene/CI scoping only; not runtime | Owner decision to archive/remove or re-integrate | Out of scope by design |
| 13 | Browser preview native click did not trigger some React handlers | Browser test used DOM-triggered click/submit; real mouse interaction not independently confirmed | Re-run manual browser click check or update UI test harness | PARTIAL |
| 14 | Sandbox is subprocess/AST boundary, not kernel isolation; OTel exporter not configured | Defense-in-depth and external tracing gaps | OS-level sandbox; configure OTel collector | Documented residual risk |
