# Mission 32.1 — 09 Provider Verification

## Result

- **Implementation and local mock-HTTP verification: PASS** (6 behavioral tests).
- **Live vendor inference/authentication/model-discovery verification: BLOCKED** — no authorized live provider credentials or paid credits are configured (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` unset).

## Test execution

`tests/test_mission32_live_providers.py` contains **6 test functions**, all executed in the final targeted run (`scratchpad/m321_targeted_final.log`):

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
...
EXIT:0
```

The targeted run collected 85 tests (81 passed + 4 PostgreSQL skips), exit 0; all 6 provider tests passed. The final full suite (236 items = 232 passed + 4 skipped, exit 0) also passed all 6; full-suite evidence is in `04_FULL_REGRESSION.md`.

Verified behaviors (using local mock HTTP servers only, never external networks):

1. `test_provider_authentication_headers_and_model_discovery` — credential handling/auth headers and model discovery against mock servers;
2. `test_provider_real_inference_retry_after_timeout_and_failure_classification` — real inference request/response through the provider adapter against mock servers, including a genuine adapter timeout (`mock-slow` delays 0.8 s while adapter timeout is 0.15 s; the call raises `httpx.TimeoutException` and `classify_provider_error` returns `"timeout"`), a real HTTP 400 raising `httpx.HTTPStatusError`, and an empty/unconfigured credential failing before any network call via `monkeypatch.setenv` (`not_configured`);
3. `test_retry_after_header_parser_handles_seconds_dates_and_invalid` — `Retry-After` parsing for integer seconds, HTTP dates, and invalid values;
4. `test_router_real_inference_and_provider_failure_recovery` — router inference and failover recovery after provider failure;
5. `test_specialist_provider_routing_and_absent_credentials_blocked_honestly` — specialist routing and honest blocking when credentials are absent;
6. `test_provider_credentials_not_exposed_by_api` — provider credentials not exposed by API responses/serialization.

## Code changes

`models/providers/adapters.py` added `Retry-After` parsing (seconds and HTTP dates), bounded retry-delay handling, and retry behavior. `tests/test_mission30_hybrid_learning.py` (E1–E3) additionally verifies offline fallback, provider exhaustion/checkpointing, and credential redaction through production paths.

These tests are **local mock verification**, not live vendor verification.

## Blocked live check

No live provider API keys/credits are configured for this run. No call to OpenAI/Anthropic/Gemini/Ollama was made. To clear: provide authorized credentials for the intended vendor(s) and run a live probe/inference check; mock-server results must remain labeled as mock verification.
