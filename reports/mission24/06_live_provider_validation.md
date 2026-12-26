# Mission 24.5 — Live AI Provider Validation

## Availability check
`.venv/Scripts/python.exe -c "..."` confirmed `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` are **all absent** in the environment. No repository `.env` exists; no credentials were stored in the repo. Per mission rules, no real provider call was attempted and no success was fabricated.

**Real provider validation: BLOCKED** for OpenAI, Anthropic, Gemini, and a live Ollama endpoint (no local Ollama server running).

## Verified with local mock endpoint (explicitly labeled mock)
Existing tests `tests/test_mission23_provider_runtime.py` (2) and provider tests in `tests/test_mission23_platform.py` (2) pass with a local mock OpenAI-compatible HTTP server on loopback:

| Check | Result | Evidence |
|---|---|---|
| Missing key → truthful `unconfigured` (not healthy) | **PASS** | health check with empty key returns `unconfigured`, error_kind `not_configured`; API test records `unconfigured`, live_models 0. |
| Wrong key → `unauthorized` | **PASS** | mock returns 401; classified `unauthorized`. |
| Valid key → `healthy` | **PASS (mock)** | mock GET `/models` returns model list; health `healthy`. |
| Model discovery | **PASS (mock)** | returns mock model IDs normalized. |
| Normal request + usage tracking | **PASS (mock)** | router invoked mock provider, response `mock-response-ok`, `UsageMetric` row created, `deterministic_fallback: false`. |
| Streaming | **PASS (mock)** | SSE `"hello world"` assembled, final `streaming: true`. |
| Retry behavior | **PASS (mock)** | transient 500 retried (2 calls) then success; 401 not retried. |
| Rate-limit/timeout classification | **PASS (unit)** | `classify_provider_error` covers 429/timeout/network; retryable set contains rate_limit/timeout/network/server_error. |
| Deterministic fallback labeling | **PASS** | deterministic adapter returns `is_real_model: false`, `deterministic_fallback: true`, `[local-deterministic]`; router note; never confused with a real model response. |
| No API key in responses/logs | **PASS (inspected + tests)** | `/models` returns only `api_key_env` name and `configured` flag; diagnostics/provider responses hide keys; logging redacts `api_key`/`token`/`authorization`/`secret`. No key appears in test logs. |
| Missing credentials produce truthful statuses | **PASS** | integration-test stage `real_provider_e2e` reports `BLOCKED`; diagnostics provider states `unconfigured`/`degraded`; UI shows `Key Missing` / `unverified`. |

## Not verified
- Real OpenAI/Anthropic/Gemini API compatibility, rate-limit headers, model IDs, or billing/usage reporting (BLOCKED: credentials).
- Real Ollama `/api/tags` and streaming (BLOCKED: no Ollama server).
- Live provider failover across multiple real providers (mock only).

## Owner action required
Set `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` (or point `OLLAMA_BASE_URL` to a running Ollama) in an authorized environment, restart the API, then call `POST /api/v1/models/{id}/health`, `GET /api/v1/models/{id}/models`, and `POST /api/v1/models/route` with `invoke:true`. Record results before claiming live provider support.
