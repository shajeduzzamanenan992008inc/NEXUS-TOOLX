# Mission 29 — 04 MCP Discovery and Import Report

## Architecture (as enforced in code, not documentation)

- **External agents stay external.** Codex, Claude and other compatible local agents are external AI agents, not NEXUS Internal Agents. The 12 Mission 29 specialists are Internal Agents under the central orchestrator.
- **Same-agent authorization boundary.** `ExternalAgentAuthorization` (table `external_agent_authorizations`) is created only by Admin/Operator with an explicit `federation:write` scope, bound to one `Agent` + one `McpConnection`, with a consent reference and revocable. Discovery (`discover_authorized_tools`) returns tools only from connections with an **active, non-revoked** authorization of the same agent. If none exists the API returns an explicit `note` that no traffic visibility is claimed.
- **Agent-created tool discovery** flows through `AgentDelegation.result_tool_id` — a tool is surfaced only when a completed, same-agent delegation actually produced and registered a tool. No scraping of arbitrary agent traffic.
- **No external REA MCP server.** `actions/rea_mcp_client.py` is a fail-closed deprecated stub; the REA surface is the NEXUS-owned JSON catalog (`registry/metadata/rea_tool_catalog.json`) plus 6 in-process native adapters.

## Import policy (ALL ALLOW / ASK)

| | ALL ALLOW | ASK |
|---|---|---|
| On `submit_import` | Runs `CandidateVerifier` immediately | Status `pending_user_approval`, nothing executed |
| Where it lands | Temporary Registry only (`registry_scope="temporary"` forced) | Same, after approval |
| `promotion_allowed` | `False` in every case | `False` in every case |
| Security/license/provenance/sandbox gates | Never bypassed | Never bypassed |
| Admin approval | Still required to publish Global | Required to start verification at all |

Duplicate candidates: `submit_import` checks the existing canonical and records `duplicate_check=existing_canonical_present` with `proposed_canonical=existing_until_independent_comparison_passes` — a replacement of an existing canonical version requires a completed `duplicate_comparison` mission with reproducible benchmark evidence.

## Tests (evidence)

- `test_same_agent_authorization_discovery_and_isolation`: authorized connection discovered → revoked → discovery returns zero connections. Pass.
- `test_all_allow_and_ask_import_workflows`: all-allow candidate reaches `verified_temporary` with a registered tool; ask-mode candidate waits and rejects cleanly. Pass.
- `test_unsafe_candidate_is_blocked_by_verifier`: `os.system` candidate fails the 22-stage verifier → `verification_failed`, not imported. Pass.

## Counts (this host, 2026-12-28)

- Active same-agent authorizations: 0 (none seeded; API-only creation path).
- External import requests: 0 pending in production data; test coverage exercised both policy modes.
