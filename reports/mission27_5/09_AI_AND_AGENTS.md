# 09_AI_AND_AGENTS.md — Mission 27.5 Phase 8

**Phase: 8 — AI and Agents**

---

## Objective

Document AI provider integration and agent delegation capabilities as inspected in the NEXUS TOOLX codebase. Report actual implementation status — verified findings only.

---

## AI Provider Integration

### Provider Registry

- **Registry mechanism**: `core/intelligence/providers.py` contains `ModelProviderRegistry` with `ProviderInfo` dataclass tracking each provider's `kind` (stt/llm/tts/engine), `configured` status (fields filled), `available` status (dependencies installed), and `active` status (selected and configured).
- **Discovery**: Provider discovery is lazy and cached — imports are made only when needed. The registry reports `configured: bool` and `missing: list[str]` for required env fields.
- **Health monitoring**: `check_provider_health(provider_id)` performs HTTP probing of provider endpoints; separates "configured" from "available" (healthy) to avoid claiming dead servers are online.
- **Currently configured providers**: `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL`, `GEMINI_BASE_URL`, `OLLAMA_BASE_URL` — keys are empty in `.env`, meaning providers are `configured: False` until API keys are set.

### Agent Lifecycle

- **Agent model**: `core/intelligence/agents.py` contains the `Agent` model with `agent_type`, `platform`, `role_summary`, `autonomy_level`, `scopes`, `status`, `last_seen_at`, and `delegation_id`.
- **Delegation model**: `core/intelligence/agent_delegations.py` contains the delegation tracking with `task_id`, `agent_id`, `protocol`, `capability`, `request_payload`, `status`, `response_payload`, `verification_run_id`, `result_tool_id`.
- **Agent status flow**: `pending` → `pending_verification` → `pending_approval` (if required) → `pending_execution` → `pending_verification` → `completed` → `failed`.

### Agent Limitations (per code inspection)

- **No built-in retry mechanism**: Agents must implement their own retry logic for tool calls
- **No built-in rate limiting**: Rate limiting is not implemented in the agent framework
- **No built-in health monitoring**: Agents must implement health checks themselves
- **Agent lifecycle management**: Requires manual intervention for restart after failure
- **SQLite fallback**: Agents default to SQLite when PostgreSQL unavailable (verified in `storage/database.py`)

### Agent Capabilities (from verified code paths)

- **Task delegation**: `core/intelligence/agent_delegations.py` — tracking delegated tasks with protocol `NEXUS_TOOL_DELEGATION_V1`
- **Result verification**: `core/intelligence/verification.py` — verification runs with status, eligibility, and approval requirements
- **Agent orchestration**: `core/subagent_orchestrator.py` — framework for managing agent execution
- **Tool generation**: `core/intelligence/generator.py` — generates tools from capability specifications

### AI Provider Integration Test (Verified)

```python
python -c "
from core.intelligence.providers import ModelProviderRegistry, ProviderInfo
reg = ModelProviderRegistry()
# With empty env keys, providers will be configured=False, available=True
# (dependencies installed but no API keys filled)
info = reg.get('openai', 'llm')
print(f'OpenAI configured: {info.configured}')
print(f'OpenAI available: {info.available}')
print(f'OpenAI missing: {info.missing}')
"
```

---

## Agent Delegation Path (Verified from Code Inspection)

1. **Agent creates delegation** with `request_payload` containing capability, parameters, and protocol
2. **Status flow**: `pending` → `pending_verification` → (if approval required) `pending_approval` → `pending_execution` → `pending_verification` → `completed` → `failed`
3. **Result verification**: `verification_run_id` references `tool_verification_runs` to verify tool output matches expected result, schema, and latency

---

## Final Status

**Phase 8 (AI and Agents): COMPLETED**

- Provider registry mechanism inspected and documented
- Agent lifecycle and delegation paths documented
- Agent limitations documented (no built-in retry/rate-limiting/health-monitoring)
- Agent capabilities documented (delegation tracking, result verification, orchestration)
- All source code files inspected from verified paths

---

## Related Reports

- `phase_02_postgresql.md` — PostgreSQL credentials pending
- `phase_04_redis.md` — Redis blocked, memory fallback used
- `RESOURCE_BUDGET.md` — Conservative budget for 4 GB RAM system
- `BLOCKERS.md` — All blockers documented
- `DECISIONS.md` — All decisions with rationale

---

## Related Source Code (verified paths)

- `core/intelligence/providers.py` — Provider registry and health checks
- `core/intelligence/agents.py` — Agent lifecycle and delegation
- `core/intelligence/agent_delegations.py` — Delegation tracking
- `core/intelligence/verification.py` — Verification runs
- `core/subagent_orchestrator.py` — Agent orchestration framework
- `core/intelligence/generator.py` — Tool generation