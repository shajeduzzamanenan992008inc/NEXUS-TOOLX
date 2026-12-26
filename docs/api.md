# NEXUS TOOLX API Reference (Summary)

Base path: `/api/v1`. Authentication: `Authorization: Bearer <JWT>` from
`POST /auth/register` or `POST /auth/login`, or scoped API keys via
`/auth/api-keys`. Errors use `{"error": code, "message": text, "details": {}}`.

## Health, diagnostics, engines
- `GET /health` — overall status (`healthy` / `degraded` / `unavailable`), database, cache, runtime; production warnings are omitted in production.
- `GET /ready` — readiness probe; returns HTTP 503 when the database is unavailable.
- `GET /version` — `version` (`1.0.0-rc.1` from `core/version.py`), `build_id`, `git_commit`, `environment`.
- `GET /diagnostics` — authenticated component diagnostics with verifiable states and warnings.
- `GET /engines` — 30 engines with `declared_status` and verified `runtime_status` (`loaded` / `unavailable`).
- `GET /overview`, `GET /analytics` — live tenant metrics.

## Auth & keys
- `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
- `POST /auth/api-keys`, `GET /auth/api-keys`

## Tools & execution
- `GET /tools`, `GET /tools/recommend`, `GET /tools/duplicates`
- `POST /tools/factory`, `POST /tools/import`, `GET /tools/imports`
- `POST /tools/{id}/execute` — body `{params, timeout_seconds}`. Approval is verified server-side from approved `ApprovalRequest` rows; there is no client approval flag.
- `POST /tools/{id}/request-approval` — request approval for an UNTRUSTED or higher-autonomy tool (admin/operator decides via `/approvals/{id}/decide`).
- `POST /tools/{id}/verify`, `POST /tools/{id}/lifecycle`, `POST /tools/{id}/promote`, `POST /tools/{id}/rollback`
- `GET /executions` — execution history

## Agents & multi-agent
- `GET /agents`, `POST /agents`, `GET /agents/specialists`, `GET /agents/compatibility`
- `POST /agents/pipeline` — full agent pipeline (`objective`, `max_agents`, `allowed_tool_names`)
- `POST /multi-agent/run` — bounded multi-agent collaboration

## Models & providers
- `GET /models` — provider profiles + configured flags + recorded health
- `POST /models/{id}/health` — live HTTP health check; updates `health_status`
- `GET /models/{id}/models` — live model discovery from provider endpoint
- `POST /models/route` — rank/route; `invoke: true` calls the selected adapter and records usage

## Orchestration, research, simulation
- `POST /orchestrate`, `POST /decisions/analyze`, `POST /simulations/monte-carlo`
- `GET/POST /research/sources`, `GET /research/synthesize`

## Memory & knowledge graph
- `GET/POST /memory`, `PUT/DELETE /memory/{id}`, `GET /memory/{id}/versions`
- `GET /knowledge/graph`, `POST /knowledge/entities`, `POST /knowledge/links`

## MCP federation
- `GET/POST /federation/connections`
- `POST /federation/connections/{id}/discover` — connect and sync tools/resources/prompts
- `POST /federation/connections/{id}/health` — ping round-trip
- `POST /federation/connections/{id}/revoke` — disable + wipe credentials

## Workflows
- `GET/POST /workflows`, `GET /workflows/executions`
- `POST /workflows/{id}/execute` — body `{input_payload}`; approval gates are checked server-side only (client flags are ignored).
- `POST /workflows/{id}/request-approval` — create human approval request (admin/operator decides; requesters cannot self-approve unless admin).

## Security, approvals, audit, admin
- `GET /security/posture`, `POST /security/scan`, `POST /security/emergency-stop` (admin/operator)
- `GET /approvals`, `POST /approvals/{id}/decide` (admin/operator)
- `GET /audit`
- `GET /evaluations`, `GET/POST /improvements`, `POST /improvements/{id}/approve|rollback` (approval gates)
- `GET /admin/users`, `GET /admin/jobs`, `POST /admin/jobs/backup`

## Authorized reverse engineering
- `POST /reverse-engineering/openapi`, `/python`, `/format` (bypass/DRM/credential theft requests are rejected and logged)
