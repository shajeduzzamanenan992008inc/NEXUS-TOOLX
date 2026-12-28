# Mission 30 — Hybrid Offline/Online Internal AI

## Overview

Implementation of task-specialized Offline AI profiles, with optional online AI
providers configured through the Admin Dashboard `Add Provider`. Offline AI is
the first line of remediation; online AI assists with complex cases but does not
replace mandatory independent verification.

## 7.1 Offline AI Profiles (13 specialist profiles)

Each profile defines: supported tasks, required capabilities, model/runtime
configuration, resource limits, confidence and escalation thresholds, input/output
contracts, and independent verification requirements.

| # | Profile | Supported Tasks |
|---|---|---|
| 1 | Registry & Dedup Agent | Duplicate detection, canonical selection, semantic comparison |
| 2 | Comparison & Ranking Agent | Tool comparison, benchmark weighting, reliability/accuracy scoring |
| 3 | Security & Validation Agent | Static security analysis, sandbox verification, CVE checking |
| 4 | Import & Routing Agent | Ingestion pipeline routing, policy enforcement, approval workflow |
| 5 | Tool Harvester Agent | External agent discovery, MCP trace collection, provenance extraction |
| 6 | Tool Builder Agent | Generate NEXUS-native adapters, wrapper code, MCP protocol compliance |
| 7 | Code Repair Agent | Bug fixes, dependency updates, schema repairs |
| 8 | Compatibility Agent | MCP protocol compatibility, input/output schema validation |
| 9 | Testing Agent | Unit test design, functional test generation, regression test execution |
| 10 | Benchmark & Optimization Agent | Performance/latency benchmarking, resource consumption analysis |
| 11 | Documentation Agent | Tool doc generation, change logs, usage examples |
| 12 | Learning & Evaluation Agent | Verified trace collection, prompt/distillation, LoRA/fine-tuning management |
| 13 | Central AI Orchestrator | Coordinates all above agents; task decomposition; provider selection |

### Model/runtime configuration

- Each profile maps to a `ModelProfile` row (or `ModelProvider` + health status).
- Local model availability is verified at startup; if a local model exists and its
  capabilities and resource budget are suitable, it is used. Otherwise, the profile
  enters `PENDING_PROVIDER` state.
- **Do not assume a local model exists or is powerful enough** — verify actual
  model availability and inference capability at runtime before assigning work.

### Confidence and escalation thresholds

- Each profile has a `min_confidence` (default 0.6) and `max_confidence` (default 0.95).
- If confidence falls below `min_confidence`, the task is escalated to a higher-
  capability profile or to an online provider (if configured and available).
- If confidence exceeds `max_confidence`, the result is flagged for independent
  review (separation of duties).

### Resource limits

- Per-profile `max_tokens` (default 32000), `timeout_seconds` (default 60), and
  `cost_per_request` (tracked; budget enforced by `ModelProvider.rate_limit_rpm`).
- Online provider credits exhausted → switch to `PENDING_PROVIDER`; resume when
  capacity becomes available.

### Input/output contracts

- Each profile has a well-defined JSON payload structure for task delegation.
- Output is always a structured result (not freeform text), enabling automated
  downstream consumption and independent verification.

**Key modules**: `engines/mission30/providers.py` (`ProviderService` with 4 policy
modes), `engines/autonomous/providers.py` (`ProviderCoordinator`), `models/providers/`

## 7.2 Admin Dashboard — Add Provider

### Integratable online AI providers:

- **OpenAI** (`OPENAI_API_KEY`, `OPENAI_BASE_URL`)
- **Anthropic** (`ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`)
- **OpenRouter** (via OpenAI-compatible endpoint)
- **Other supported compatible APIs**
- **Custom OpenAI-compatible endpoints** where supported

### Admin controls (per provider):

- **Provider credentials**: stored encrypted in `ModelProvider.api_key_env`; never
  exposed in logs, browser responses, reports or tool traces.
- **Model selection**: one or more `ModelProfile` rows per provider; each with
  `name`, `context_window`, `cost_per_token`, `multimodal`, `coding_preference`,
  `reasoning_preference`.
- **Capability mapping**: each provider model ranked by `ModelIntelligenceRouter.rank_models()`
  via task-type, context window, cost, multimodal, coding/reasoning preferences.
- **Provider priority**: ordered list; first available healthy provider selected.
- **Health checks**: `probe_all()` → `check_provider_health()`; results stored in
  `ModelProvider.health_status` and `ModelProvider.metadata_json`.
- **Credit and rate-limit status**: `ModelProvider.rate_limit_rpm`; `probe_all()`
  sets `metadata_json.credits_status`.
- **Enable/disable controls**: admin can toggle provider on/off; disabled providers
  are excluded from routing.
- **Escalation policies**: per-provider fallback chain; if primary unavailable,
  next in priority probed.

### Provider health auditing

- `probe_all()` runs on startup and periodically; results stored auditably.
- Unhealthy providers excluded from `select_for_task()` eligibility.
- Last health error stored in `metadata_json.last_health_error` (redacted of
  actual key material).
- Provider usage logged in `mission30_provider_usage` table (count, cost, last
  requested at).

**Key modules**: `engines/mission30/providers.py`, `integrations/diagnostics.py`,
`models/providers/adapters.py`, `models/router/engine.py`

## 7.3 Honest Provider Availability

> **Provider configuration is not availability.** Only a real health probe returning
> healthy marks a live LLM provider available. `local_deterministic` is a
> non-LLM fallback and cannot satisfy live-review or security-critical provider
> requirements.

This principle is enforced throughout:
- `ProviderCoordinator._is_live()` returns `False` for `local_deterministic`.
- `select_for_task()` blocks `local_deterministic` when `require_live=True`.
- Health probe results (`healthy` status) are the sole determinant of provider
  availability for live-review requirements.
- Online providers are never assumed available; if unavailable, checkpoint is
  saved and work resumes when capacity returns.

**Key modules**: `engines/autonomous/providers.py` (`ProviderCoordinator`),
`engines/mission30/providers.py` (`ProviderService`)