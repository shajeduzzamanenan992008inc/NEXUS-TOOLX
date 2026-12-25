# Agent Connectivity Report (Mission 21 §8)

**Status: CONNECTED (registration, discovery, bounded execution) — with one honest capability gap.**

## Verified components
- **13 specialist agents** (`agents/specialists/roster.py`): CHIEF_ORCHESTRATOR,
  RESEARCH, SCIENTIST, ENGINEERING, CODING, SECURITY, DATA, STRATEGY, CRITIC,
  VERIFICATION, SIMULATION, MEMORY, TOOL_ARCHITECT. Each has keywords, claims
  generation, and epistemic labeling. (README's "13 Specialists" claim: verified 13/13.)
- **MultiAgentOrchestrator** (`agents/collaboration/engine.py`, Engines #14/#15/#18):
  - Budgets enforced against settings: `max_depth ≤ MAX_AGENT_DEPTH`,
    `max_iterations ≤ MAX_AGENT_ITERATIONS`, `timeout ≤ MAX_WORKFLOW_TIMEOUT_SECONDS`,
    cancellation via `runtime_monitor`, loop detection via message signatures.
  - Critic engine separates evidence from opinion; `majority_is_proof: False` is
    always enforced (verified in audit output).
- **UniversalAgentGateway** (`agents/gateway/engine.py`, Engine #13): external agent
  registration with platform compatibility profiles (chatgpt/claude/gemini/local/custom),
  scoped API keys, session tracking.
- **API surface:** `/api/v1/agents` (list/create), `/agents/specialists`,
  `/agents/compatibility`, `/multi-agent/run` — all verified present in the 67-route audit.
- **MCP surface:** `nexus_multi_agent_run` tool executes a bounded contract through the
  official server (verified in `integration-test` multi_agent stage, PASS).

## Execution evidence
`integration-test` stage `multi_agent_collaboration`: 4 iterations, consensus
`evidence_supported`, all within budget — PASS.

## Honest gap (mission §8: "specialist agents must use real registered capabilities")
The 13 specialists currently run **deterministic rule-based analysis**
(`run_specialist_analysis` in `roster.py`) — they structure claims and score
epistemic labels without calling the model router or the tool registry. This is
by design today (no model dependency → reproducible, testable, no credentials
needed). Per mission §8, connecting specialists to the model router + capability
registry for *model-driven* analysis is a Phase 21.4 repair; it is flagged here
and not claimed as done. The loop/depth/cancellation budgets already prevent
uncontrolled recursion, so the connection can be added safely.

## Legacy (untouched, ecosystem B)
`actions/{coding_agent,dev_agent,shopping_agent,call_assistant}.py`,
`core/subagent_orchestrator.py` — OMEGA NEXUS PRIME standalone agents. Not wired
into the mainline orchestrator; inventoried in `component_inventory.md`.
