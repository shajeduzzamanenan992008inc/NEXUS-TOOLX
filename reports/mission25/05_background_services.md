# Mission 25.4 — Background Services & Redis

## Actual architecture inspected
- Background jobs use the SQL database table `background_jobs` with statuses `queued`/`running`/`completed`/`failed`, `attempts`, `max_attempts`, `payload`, `result`, `error_message`, timestamps (`workers/worker.py`, `storage/models.py`).
- `enqueue_job(tenant_id, job_type, payload)` inserts queued jobs. Supported types: `generate_improvement_proposals`, `database_backup`, `noop_healthcheck`; unknown type fails and retries until `max_attempts`.
- `process_one_job()` claims one queued job (`status=running`, increments attempts), executes with tenant-scoped system principal, records result or error; on exception, sets `failed` at max attempts else requeues `queued`. No dead-letter queue exists (failed rows remain queryable via `/api/v1/admin/jobs`).
- Worker loop `run_worker_loop(poll_seconds, stop_event=None, max_iterations=None)`:
  - Now registers SIGTERM/SIGINT handlers (main thread) that set a stop flag; current job completes, then loop exits and logs `NEXUS TOOLX background worker stopped.`; previous handlers restored.
  - Uses `stop.wait(poll_seconds)` so signals stop the sleep immediately; bounded test hooks `stop_event` and `max_iterations`.
- Redis: `storage/cache.py::CacheBackend` connects to `REDIS_URL` (ping on init, 2 s connect timeout). If Redis is unavailable it falls back to `memory_fallback` (status `healthy`, backend `memory_fallback`), and diagnostics warns that the cache is process-local. Redis key/value, expiry, and FIFO queue helpers exist (`get/set/delete/enqueue/dequeue`), but the worker currently polls the DB job table and does **not** consume Redis queues.
- Background worker does not require Redis for core API/worker startup; Redis failure degrades cache to memory with warning (not claimed as shared cache).

## Verification
- `test_background_worker_and_backup_restore` (existing) — **PASS**: enqueue noop, process one job → completed, result echo; backup/restore path.
- `test_worker_graceful_shutdown_and_bounded_execution` (new) — **PASS**: run loop with pre-set `stop_event` exits; run with `max_iterations=1` returns; job completion remains bounded.
- API `POST /api/v1/admin/jobs/backup` enqueues `database_backup` and runs inline SQLite snapshot (admin/operator only) — covered by RBAC role check; API admin listing tested via browser/API.
- Real OS SIGTERM delivery and process-level graceful shutdown in a container: **NOT TESTED** (Docker absent; Windows signal semantics differ).
- Worker failure/retry exhaustion/dead-letter: code inspected, no dedicated test exercising repeated failing job to `failed` state → **NOT TESTED**.
- Redis connectivity/fallback/failover: **BLOCKED** — no Redis server available; fallback code path is deterministic but not exercised with a real Redis instance.

## Operational guidance
- Run `worker` as a separate compose service (`docker compose up -d worker`); it needs the same DB/Redis/secrets as API.
- Monitor `/api/v1/admin/jobs` (failed jobs, attempts) and worker logs; alert on failed jobs/queue growth.
- Redis is optional; for multi-worker shared cache/rate limiting it is required and currently only cache primitives use it. No distributed task queue/ack/dead-letter system is implemented; this is a documented limitation.
- Job claim uses a single-row select then update without `FOR UPDATE SKIP LOCKED`; concurrent workers may race to claim the same job. Single-worker deployment is recommended until DB-level locking/lease is implemented. This is a **known concurrency limitation** (not stress-tested).
- Worker Dockerfile healthcheck issue: compose inherits HTTP healthcheck from image for worker too; worker has no HTTP port, so container health reporting may show unhealthy. Needs a worker-specific health strategy before production (blocker).

## Status
**PARTIAL** — graceful shutdown logic and job lifecycle verified locally; Redis and real container signal/health verification BLOCKED; no dead-letter/distributed locking.
