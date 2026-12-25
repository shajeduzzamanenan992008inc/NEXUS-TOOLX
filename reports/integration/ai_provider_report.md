# AI Provider Connectivity Report (Mission 21 §7)

**Status: CONFIGURED_ONLY → routing layer OPERATIONAL; external execution BLOCKED (no credentials).**

## Unified provider interface (existing, adapted — not replaced)
- Contract: `models/providers/adapters.py`
  - `CompletionRequest` / `CompletionResponse` dataclasses
  - `invoke_provider(provider_type, base_url, api_key_env, timeout_seconds, req)` (async, httpx)
  - `is_provider_configured(provider_type, api_key_env, is_local)` — honest state, no fake "connected"
- Supported `provider_type`: `openai`, `openai_compatible`, `anthropic`, `gemini`,
  `ollama`, `local_deterministic` (explicitly a non-LLM fallback, labeled as such).
- Router: `models/router/engine.py` (Engine #16) — DB-backed candidate ranking
  (task fit, reasoning/coding weights, context window, cost, latency, privacy tier,
  local preference), rate limiting, failover across candidates, `UsageMetric`
  recording, health status transitions (`healthy`/`degraded`).

## Configured provider rows (seeded by `models/capability_profiles/defaults.py`, verified in audit)
| Provider row | type | state (verified 2026-12-26) |
|---|---|---|
| openai (gpt-4.1) | openai | BLOCKED_NO_CREDENTIALS |
| anthropic (claude-sonnet-4) | anthropic | BLOCKED_NO_CREDENTIALS |
| gemini | gemini | BLOCKED_NO_CREDENTIALS |
| ollama-local | ollama | CONFIGURED_ONLY (no Ollama endpoint probed here) |
| nexus-local-deterministic | local_deterministic | DETERMINISTIC_FALLBACK (honest non-LLM) |

**Per Test C rule:** with no `OPENAI_API_KEY`/`ANTHROPIC_API_KEY`/`GEMINI_API_KEY` in the
environment, the real-provider stage of `integration-test` reports **BLOCKED, not PASSED**
(verified: stage status `BLOCKED`, reason "No external AI provider credentials configured").

## Mission §7 gaps (honest, not claimed)
The existing adapter contract is *narrower* than the target `ModelProvider` lifecycle
sketched in the mission (init/health_check/list_models/get_capabilities/generate/stream/
embed/close). Currently present: completion invoke + configured-check + usage metrics.
Currently absent: streaming (`stream()`), embeddings (`embed()`), capability discovery
calls, token/cost reporting beyond recorded metrics, per-connection lifecycle
(`close()` — adapters build short-lived `httpx.AsyncClient` per call, which is safe but
per-call). Phase 21.3 will widen the contract **without replacing** the working parts.

## Legacy (untouched, ecosystem B)
`models/providers/{base,registry,llm_openai,stt_whisper,tts_*,engine_pipeline,audio,schema}.py`
— a Gemini-Live-dialect audio-assistant provider stack (STT/LLM/TTS pipeline), file-config
via `config/api_keys.json`. Not imported by mainline; inventoried, not merged.
