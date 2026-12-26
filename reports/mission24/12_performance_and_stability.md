# Mission 24.11 — Performance & Stability

All numbers below are measured in this environment (Windows, local SQLite, loopback). No benchmark or latency figure is invented.

## Measured values (2026-12-26)

### Registry benchmark — `python main.py benchmark --count 10500`
| Metric | Value |
|---|---|
| Inserted rows | 10,500 (all flagged benchmark metadata; cleanup after run) |
| Insert total | 7,001.38 ms → **1,499.7 rows/s** |
| Pagination query (50 rows) | 305.24 ms |
| Category filter (420 rows) | 49.69 ms |
| Keyword search | 949.43 ms (1 match) |
| Category aggregation | 241.88 ms (25 categories) |
| SQLite DB size during test | 9.64 MB |

### Test suite timing (`pytest --durations=12`, 44 tests total 132.09 s)
| Slowest test | Duration | Note |
|---|---|---|
| `test_federation_real_stdio_discover_execute_health_and_revoke` | 29.43 s | multiple cold stdio subprocess sessions (~8–10 s each) |
| `test_10k_tool_metadata_registry_benchmark` | 13.89 s | in-test benchmark |
| `test_real_mcp_sdk_client_stdio_lifecycle` | 11.64 s | one cold stdio subprocess |
| `test_streamable_http_real_client_lifecycle_and_errors` setup | 9.91 s | cold MCP HTTP server startup |
| `test_federation_streamable_http_discover_health_approval_and_remote_execute` | 3.31 s | discover + health + approve + execute + revoke |
| Provider API lifecycle (mock) | 5.79 s | includes mock server + API overhead |

### Local operational observations
- Local API startup with uvicorn (SQLite already initialized): ready within ~3 s; `/api/v1/ready`, `/api/v1/health`, `/api/v1/version`, `/api/v1/engines` 200.
- Streamable HTTP MCP server cold startup: **~9.9 s** (Python imports + bootstrap).
- Observed HTTP calls to local MCP server in test logs: ~0.1–0.4 s each after startup.
- Worker loop with `stop_event` set and `max_iterations` limits returned immediately / bounded (tested).
- 44-test suite passes consistently on reruns (no flakiness observed in 2 full runs).

## Bounds and resource controls (inspected)
- MCP session pool: 3 attempts max, capped exponential backoff 0.5→8 s; closes transport/session in same task; `DELETE /mcp` cleans server session.
- External MCP output: ≤256 KB, depth ≤16, ≤10,000 items; timeout passed to SDK read timeout.
- Provider retries: max 2 attempts; timeout per request; stream closing.
- Workflow: parallel levels max 4 threads; per-thread DB sessions; retries 0–3; workflow timeout default 120 s; cancellation/emergency stop checks.
- Agents: `max_agents` clamped 2–8; collaboration bounded by iterations/depth; pipeline memory search limit 5.
- Sandbox: timeout, memory, CPU, network flags; subprocess with isolated work dir.
- Database: SQLAlchemy pool 10 + 20 overflow for PostgreSQL; SQLite single-file WAL + 5 s busy timeout.
- API pagination capped (`page_size ≤ 200`, executions limit ≤ 200).

## Known performance issues / leaks not ruled out
- **Cold stdio cost**: each discovery/health/execute can spawn a new stdio subprocess because discovery closes pooled sessions and bridge opens/closes per call. This is a clear future optimization (session reuse) and a latency cost (~8–10 s cold).
- **No load/stress test** of concurrent API requests, concurrent agent pipelines, 4-way parallel heavy workflow steps, or multi-worker PostgreSQL. Not measured.
- **Memory growth/leak profiling** not performed; process memory snapshot was ~116 MB at idle API startup (Mission 23 run); no long-running soak test.
- **Redis/queue scalability** not tested (no Redis runtime); cache fallback is process-local.
- **SQLite contention** under parallel writes mitigated by WAL/busy timeout but not stress-verified; production should use PostgreSQL.
- **Two SQLite benchmark runs differed** (1,090 rows/s in Mission 23 vs 1,499.7 rows/s now); report ranges as observed, not guarantees.

## Stability checks
- Graceful shutdown: uvicorn handles SIGTERM; worker installs SIGTERM/SIGINT handlers and exits after current job (logic tested via stop_event/max_iterations; real OS signal not exercised under test).
- Session pool teardown works across stdio and HTTP (reconnect test passes, no cancel-scope errors).
- Backup/restore safe on locked DB (online backup API).
