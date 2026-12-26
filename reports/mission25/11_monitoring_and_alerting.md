# Mission 25.11 — Monitoring & Alerting

## Implemented and verified evidence
| Signal | Endpoint / mechanism | Verified |
|---|---|---|
| API availability / DB + cache health | `GET /api/v1/health` (200 with `status: healthy/degraded/unavailable`, DB health, cache backend, runtime memory/CPU, emergency stop, active executions) | Local API returned healthy SQLite/memory; diagnostics warnings honest |
| Readiness probe | `GET /api/v1/ready` (200 only if DB healthy; 503 otherwise) | Local 200 verified; 503 branch inspected, not live-simulated with DB down |
| Component diagnostics | `GET /api/v1/diagnostics` (auth): DB, cache, built-in MCP probe, external MCP connections, provider live states, executable tools, agents, workflows, jobs, security, warnings, latency | Browser Overview rendered real values (30/30 modules, MCP healthy 9 tools/2 resources, providers degraded, external MCP not_tested) |
| Engine runtime status | `GET /api/v1/engines` | 30 engines imported at runtime verified |
| Version/provenance | `GET /api/v1/version` (`1.0.0-rc.1`, build_id, git_commit, env) | Tested |
| Tenant performance | `GET /api/v1/overview`, `/analytics` (p50/p95/max latency, error rate, metrics sampled) | Existing tests + browser |
| Request trace correlation | `X-Correlation-ID` response header and structured JSON logs with `correlation_id` | Tested header; observed in logs |
| Worker/job status | `/api/v1/admin/jobs`, `background_jobs` table, worker logs (`processed_iterations`, job result) | Existing worker test + admin UI browser load |
| Security events/audit | `/api/v1/security/posture`, `/api/v1/audit` with correlation IDs | Tests + Admin UI audit trail |

## Logging
- `core/logging_utils.py`: JSON logs to stderr with timestamp, level, logger, message, correlation ID, structured data; recursive redaction of keys containing password, password_hash, secret, jwt_secret, api_key, token, authorization, credential, encryption_key.
- API middleware sets correlation ID from `X-Correlation-ID` or new UUID and returns it.
- Observed: MCP subprocess and API logs printed structured JSON lines; no keys/tokens observed in captured output.

## Alerting / severity / incident response
- **No built-in pager/alert integration, Prometheus exporter, or OTel exporter endpoint configured.** External uptime monitor/APM must scrape `/ready`, `/health`, `/diagnostics` (authenticated) and host metrics. OTel API present; `OTEL_EXPORTER_OTLP_ENDPOINT` empty and no SDK exporter configured.
- Proposed alerts (documented in `docs/operations.md`): `/ready` non-200 > 2 min = Critical; `/health` unavailable/degraded > 5 min = High; diagnostics warnings/error rate > 5% = Medium; failed jobs/queue backlog = Medium; host CPU/mem/disk and Postgres/Redis connections.
- Severity levels SEV1–SEV4 and incident first steps are defined in `docs/operations.md`. Alerts must never contain credentials/prompts/user data; only service/endpoint/status/correlation IDs.
- Tested: none of the external alert delivery paths (no pager/monitoring service available) — **NOT TESTED**.

## Status
**PARTIAL** — real health/readiness/diagnostics/logging/correlation visibility verified locally; external metrics/alerting delivery and OTel export not implemented/configured (documented, NOT TESTED/BLOCKED by no monitoring service).
