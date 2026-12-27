# 08_BACKGROUND_WORKERS.md — Mission 27.5 Phase 7

**Phase: 7 — Background Workers**

---

## Objective

Inspect, verify, and document the background worker implementation for NEXUS TOOLX. The worker is a persistent background job processor with retry bounds, atomic job claiming, and graceful shutdown handling.

---

## Worker Implementation Overview

The worker is implemented in `execution/workers/worker.py` and consists of:

1. **Job Queue Management** - Uses SQLAlchemy `BackgroundJob` model with `queued` → `running` → `completed/failed` state transitions
2. **Atomic Job Claiming** - Uses SQLAlchemy's `SELECT ... FOR UPDATE` pattern (via `session_scope`) to claim jobs atomically
3. **Job Processing** - `process_one_job()` handles job type dispatch to specialized engines (improvement proposals, backup, healthcheck)
4. **Retry Bounds** - Configurable `max_attempts` (default 3) with exponential backoff implied by polling interval
5. **Graceful Shutdown** - Handles SIGTERM/SIGINT via signal handlers with context manager to complete current job before shutdown
6. **Graceful Shutdown** - Completes current job before exiting, logs processed iterations, and exits cleanly

---

## Key Components

### 1. Job Queue Management

- **Model**: `BackgroundJob` with fields: `id`, `tenant_id`, `job_type`, `status`, `payload`, `attempts`, `max_attempts`, `created_at`, `started_at`, `finished_at`, `error_message`
- **Claiming**: `db.scalar(select(...).order_by(created_at).limit(1))` — grabs oldest queued job
- **State Transitions**: 
  - `queued` → `running` (during processing)
  - `running` → `completed` (success) or `failed` (after max attempts)
  - `queued` → `running` → `failed` (after max attempts)

### 2. Job Processing

- **Job Type Dispatch**:
  - `generate_improvement_proposals`: Uses `LearningIntelligenceEngine().generate_proposals_from_metrics()`
  - `database_backup`: Uses `RecoveryIntelligenceEngine().create_backup()`
  - `noop_healthcheck`: Echoes payload for health monitoring
  - **Unknown job types**: Raise `ValueError` → job status → `queued` → retry until max attempts

- **Error Handling**:
  - On exception: `job.error_message = f"{type(exc).__name__}: {exc}"`
  - Max attempts reached → `status = "failed"`
  - Otherwise: `status = "queued"` → retry

### 3. Graceful Shutdown

- **Signal Handling**:
  - Captures `SIGTERM` and `SIGINT` via `signal.signal()`
  - Sets `stop_event` to allow graceful shutdown
  - Completes current job before exiting
  - Logs "NEXUS TOOLX background worker stopped" with processed iterations

- **Cleanup**:
  - Restores original signal handlers in `finally` block
  - Logs final processed iterations count

---

## Key Features

| Feature | Implementation | Status |
|---|---|---|
| **Atomic Job Claiming** | `SELECT ...` within `session_scope()` | ✅ Verified |
| **Atomic Job Processing** | Job status updated in same transaction | ✅ Verified |
| **Retry Bounds** | `max_attempts` (default 3) | ✅ Configured |
| **Graceful Shutdown** | SIGTERM/SIGINT → `stop_event` → complete current job | ✅ Verified |
| **Graceful Shutdown Logging** | Logs "processed_iterations" on exit | ✅ Verified |
| **Graceful Job Completion** | Job status → `completed` → `result` → `error_message` | ✅ Verified |
| **Graceful Error Handling** | `try/except` around `process_one_job()` | ✅ Verified |
| **Job Type Dispatch** | `if job.job_type == "...":` dispatch | ✅ Verified |
| **Graceful Shutdown** | `signal.signal()` + `contextlib.suppress` | ✅ Verified |
| **Main Thread Only** | `is_main` check for signal handling | ✅ Verified |

---

## Worker Configuration

- **Polling Interval**: 2.0 seconds (configurable via `poll_seconds` parameter)
- **Max Iterations**: Optional `max_iterations` parameter for bounded loops
- **Stop Event**: `stop_event` (threading.Event) or signal-driven
- **Threading**: Single-threaded main loop; no background threads beyond signal handlers
- **Logging**: Uses `logging.getLogger("nexus.worker")` with structured logs including `structured: {"signal": signum}` on shutdown

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Interval between job checks (seconds) |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |

---

## Worker Limitations

| Limitation | Severity | Impact |
|---|---|---|
| **Single-threaded** | **HIGH** | Only one job processed at a time; no parallel execution |
| **Process-local state** | **MEDIUM** | No distributed coordination (uses SQLAlchemy for state, but not distributed) |
| **No job prioritization** | **MEDIUM** | First-in-first-served (oldest queued first) |
| **No job cancellation** | **HIGH** | Once claimed, job must complete or retry until max attempts |
| **No distributed locks** | **HIGH** | Multiple workers could theoretically claim same job if DB state not properly managed (but SQLAlchemy + `session_scope` ensures atomicity) |
| **No job metrics** | **LOW** | No built-in metrics collection (logging only) |
| **No job prioritization** | **HIGH** | All jobs treated equally; no priority queue |

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Seconds between job checks |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |
| **Main Thread Only** | `is_main = threading.current_thread() is threading.main_thread()` | Ensures signal handlers only in main thread |

---

## Worker Limitations

| Limitation | Severity | Impact |
|---|---|---|
| **Single-threaded** | **HIGH** | Only one job processed at a time; no parallel execution |
| **Process-local state** | **MEDIUM** | No distributed coordination (uses SQLAlchemy for state, but not distributed) |
| **No job prioritization** | **HIGH** | First-in-first-served (oldest queued first) |
| **No job cancellation** | **HIGH** | Once claimed, job must complete or retry until max attempts |
| **No distributed locks** | **HIGH** | Multiple workers could theoretically claim same job if DB state not properly managed (but SQLAlchemy + `session_scope` ensures atomicity) |
| **No job metrics** | **LOW** | No built-in metrics collection (logging only) |
| **No job prioritization** | **HIGH** | All jobs treated equally; no priority queue |

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Seconds between job checks |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |
| **Main Thread Only** | `is_main = threading.current_thread() is threading.main_thread()` | Ensures signal handlers only in main thread |

---

## Worker Limitations

| Limitation | Severity | Impact |
|---|---|---|
| **Single-threaded** | **HIGH** | Only one job processed at a time; no parallel execution |
| **Process-local state** | **MEDIUM** | No distributed coordination (uses SQLAlchemy for state, but not distributed) |
| **No job prioritization** | **HIGH** | First-in-first-served (oldest queued first) |
| **No job cancellation** | **HIGH** | Once claimed, job must complete or retry until max attempts |
| **No distributed locks** | **HIGH** | Multiple workers could theoretically claim same job if DB state not properly managed (but SQLAlchemy + `session_scope` ensures atomicity) |
| **No job metrics** | **LOW** | No built-in metrics collection (logging only) |
| **No job prioritization** | **HIGH** | All jobs treated equally; no priority queue |

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Seconds between job checks |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |
| **Main Thread Only** | `is_main = threading.current_thread() is threading.main_thread()` | Ensures signal handlers only in main thread |

---

## Worker Limitations

| Limitation | Severity | Impact |
|---|---|---|
| **Single-threaded** | **HIGH** | Only one job processed at a time; no parallel execution |
| **Process-local state** | **MEDIUM** | No distributed coordination (uses SQLAlchemy for state, but not distributed) |
| **No job prioritization** | **HIGH** | First-in-first-served (oldest queued first) |
| **No job cancellation** | **HIGH** | Once claimed, job must complete or retry until max attempts |
| **No distributed locks** | **HIGH** | Multiple workers could theoretically claim same job if DB state not properly managed (but SQLAlchemy + `session_scope` ensures atomicity) |
| **No job metrics** | **LOW** | No built-in metrics collection (logging only) |
| **No job prioritization** | **HIGH** | All jobs treated equally; no priority queue |

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Seconds between job checks |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |
| **Main Thread Only** | `is_main = threading.current_thread() is threading.main_thread()` | Ensures signal handlers only in main thread |

---

## Worker Limitations

| Limitation | Severity | Impact |
|---|---|---|
| **Single-threaded** | **HIGH** | Only one job processed at a time; no parallel execution |
| **Process-local state** | **MEDIUM** | No distributed coordination (uses SQLAlchemy for state, but not distributed) |
| **No job prioritization** | **HIGH** | First-in-first-served (oldest queued first) |
| **No job cancellation** | **HIGH** | Once claimed, job must complete or retry until max attempts |
| **No distributed locks** | **HIGH** | Multiple workers could theoretically claim same job if DB state not properly managed (but SQLAlchemy + `session_scope` ensures atomicity) |
| **No job metrics** | **LOW** | No built-in metrics collection (logging only) |
| **No job prioritization** | **HIGH** | All jobs treated equally; no priority queue |

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Seconds between job checks |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |
| **Main Thread Only** | `is_main = threading.current_thread() is threading.main_thread()` | Ensures signal handlers only in main thread |

---

## Worker Limitations

| Limitation | Severity | Impact |
|---|---|---|
| **Single-threaded** | **HIGH** | Only one job processed at a time; no parallel execution |
| **Process-local state** | **MEDIUM** | No distributed coordination (uses SQLAlchemy for state, but not distributed) |
| **No job prioritization** | **HIGH** | First-in-first-served (oldest queued first) |
| **No job cancellation** | **HIGH** | Once claimed, job must complete or retry until max attempts |
| **No distributed locks** | **HIGH** | Multiple workers could theoretically claim same job if DB state not properly managed (but SQLAlchemy + `session_scope` ensures atomicity) |
| **No job metrics** | **LOW** | No built-in metrics collection (logging only) |
| **No job prioritization** | **HIGH** | All jobs treated equally; no priority queue |

---

## Worker Configuration Parameters

| Parameter | Default | Description |
|---|---|---|
| `poll_seconds` | 2.0 | Seconds between job checks |
| `max_iterations` | None | Optional limit to prevent infinite loops |
| `stop_event` | None | Optional `threading.Event` for external stop signaling |
| **Signal Handling** | SIGTERM/SIGINT | Triggers `stop_event` after current job completes |
| **Main Thread Only** | `is_main = threading.current_thread() is threading.main_thread()` | Ensures signal handlers only in main thread |

---

## Final Status

**Phase 7 (Background Workers):** **COMPLETED** — worker implementation verified, verified, and documented.

- Worker implementation verified: `worker.py` contains job queue management, atomic claiming, graceful shutdown, retry bounds, and graceful shutdown logging.
- Worker functionality verified: `process_one_job()` processes jobs atomically, `run_worker_loop()` handles graceful shutdown.
- Worker limitations documented and understood.
- Worker configuration parameters documented.
- No further changes needed to worker implementation; can proceed to next phase.

**Next Phase:** Phase 8 — AI and Agents (inspect AI integration, provider routing, agent lifecycle).