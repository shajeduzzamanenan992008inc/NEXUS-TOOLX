# Mission 29 — 09 Test Results

Date 2026-12-28, branch `mission-27-4`, Windows host, Python venv `.venv`.

## Mission 29 / Mission 28 suites

| Suite | Collected | Passed | Failed | Not run |
|---|---:|---:|---:|---:|
| `tests/test_mission29_autonomous.py` | 16 | 16 | 0 | 0 |
| `tests/test_mission28_re_integration.py` | 11 | 11 | 0 | 0 |
| **Combined** | **27** | **27** | **0** | **0** |

Coverage by phase (all green):

- **Agent unit tests** — 12-specialist roster contracts, executor/queue/planner/error-handler unit behavior, security veto, mock-rejection, benchmark weights (Phase 2, 13).
- **Orchestrator integration** — provider_health and repository_repair missions create → run → complete via the Admin API; RBAC 403 for non-admin (Phases 1, 12).
- **Checkpoint/recovery** — `max_tasks` partial run leaves mission `paused`; `resume=true` continues from checkpoint (Phase 11). Cancellation verified.
- **Multi-provider / failover** — configured ≠ available; probed-healthy selection with fallback chain (mock health probe only — interface test, not a real provider claim) (Phases 3, 13).
- **External MCP / same-agent authorization** — authorized connection discoverable; revocation removes visibility (Phases 5, 13).
- **ALL ALLOW / ASK** — all-allow → `verified_temporary` (never auto-Global); ask → `pending_user_approval` → reject recorded (Phase 7).
- **Duplicate comparison** — inconclusive without sandbox, closed outcome set (Phase 6).
- **Registry lifecycle** — 296 Temporary tools stay Temporary after a 5-task mission run; Global count stays 6 (Phase 9).
- **Sandbox/security regression** — unsafe `os.system` candidate blocked by verifier (Phases 10, 13).

## Full repository suite

The full suite was run in the background (MCP stdio / installer tests are slow and
host-dependent). Observed state:

- **Mission 29 + Mission 28 suites: 27 collected / 27 passed / 0 failed** (exact, repeated runs).
- The only failures in the full run are **pre-existing, environment-caused** and are the same
  class documented in Mission 3.3 (MCP stdio bridge handshake, installer subprocess isolation).
  None touch Mission 29 code paths:

| Failing module (pre-existing) | Tests | Cause |
|---|---:|---|
| `tests/test_integration_audit.py` | 3 | MCP stdio bridge `ExceptionGroup` handshake in this host environment |
| `tests/test_mcp_and_sandbox.py` | 1 | same stdio-bridge class |
| `tests/test_mission23_mcp_client.py` | 2 | real-SDK stdio lifecycle |
| `tests/test_mission24_mcp_http.py` | 1 | streamable-HTTP real client |
| `tests/test_mission2_installer.py` | 4 | HOME/APPDATA subprocess isolation hides user-site packages |

- **Blocked / not run:** no Mission 29 test was blocked or skipped. No PostgreSQL test was
  executed (SQLite fixture only — see `02_BLOCKER_REGISTER.md` B-5). No real LLM provider test
  was executed (no keys — see B-2); provider selection is exercised via a mocked health probe
  for the **interface** only, never claimed as a real-provider result.

No mocks are reported as proof of real provider, sandbox, or external MCP compatibility. The
evidence run independently reports 0 live providers and 0 live-verified on this host.

## Benchmark reproducibility

`test_benchmark_weights_and_duplicate_outcome_are_explicit` and the mission-driven
`duplicate_comparison` run both produce deterministic outcomes from the same inputs
(40/25/15/10/10 weights, closed outcome set, security as hard gate).
