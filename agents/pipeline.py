"""Unified AI agent execution pipeline (Mission 23.4).

User Request -> Intent Analysis -> Planning -> Agent Selection ->
Capability Discovery -> Tool Selection -> Permission Check -> Execution ->
Result Validation -> Memory Update -> Final Response.

Every step is recorded in the response trace. Tools are always executed
through the SecureExecutionEngine, so RBAC, trust status, schema validation,
sandboxing, and audit apply without bypass.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract
from core.errors import SecurityViolationError
from core.orchestrator.engine import analyze_intent
from core.planning.engine import StrategicPlanningEngine
from core.types import MemoryCategory, Principal, TrustStatus
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import require_scope
from execution.runtime.executor import SecureExecutionEngine
from memory.engine import PersistentMemoryEngine


def _derive_tool_params(tool: dict[str, Any], objective: str) -> dict[str, Any] | None:
    """Derive safe, schema-valid parameters only for known deterministic shapes.

    Returns ``None`` when parameters cannot be derived safely; the pipeline will
    not guess inputs for arbitrary tools.
    """
    # Bound the input before any regular expression runs, so a very long
    # objective cannot make the parameter patterns backtrack for long.
    objective = str(objective)[:4000]
    full_name = tool.get("full_name", "")
    schema = tool.get("input_schema") or {}
    props = schema.get("properties") or {}
    if full_name == "nexus.math.calculator" and "expression" in props:
        match = re.search(r"(-?\d+(?:\.\d+)?(?:\s*[-+*/%]\s*\(?\s*-?\d+(?:\.\d+)?\)?)+)", objective)
        if match:
            return {"expression": match.group(1)}
        return None
    if full_name == "nexus.text.text_metrics" and "text" in props:
        text = objective.split(":", 1)[1].strip() if ":" in objective else objective.strip()
        return {"text": text} if text else None
    if full_name == "nexus.security.digest_hash" and "content" in props:
        return {"content": objective}
    if full_name == "nexus.data.stats_summary" and "values" in props:
        match = re.search(r"\[([-\d.,\s]+)\]", objective)
        if not match:
            return None
        try:
            values = [float(v) for v in match.group(1).split(",") if v.strip()]
        except ValueError:
            return None
        return {"values": values} if values else None
    required = schema.get("required") or []
    return {} if not required else None


class AgentExecutionPipeline:
    """Runs a full, auditable agent task lifecycle against real platform services."""

    def __init__(self) -> None:
        self.planning = StrategicPlanningEngine()
        self.discovery = UniversalToolDiscoveryEngine()
        self.executor = SecureExecutionEngine()
        self.memory = PersistentMemoryEngine()
        self.multi_agent = MultiAgentOrchestrator()

    def run(
        self,
        db: Session,
        *,
        principal: Principal,
        objective: str,
        max_agents: int = 5,
        allowed_tool_names: list[str] | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "agents:run")

        # 1. Intent analysis
        intent = analyze_intent(objective)

        # 2. Planning
        plan = self.planning.build_plan(goal=objective, constraints=[])

        # 3. Agent selection
        agents = self.multi_agent.select_specialists(objective)[: max(2, min(max_agents, 8))]

        # Context from tenant-isolated memory
        memories = (
            self.memory.search_memories(db, principal=principal, query=objective, limit=5)
            if principal.has_scope("memory:read")
            else []
        )

        # 4. Capability discovery (tenant-isolated registry)
        recommended = self.discovery.recommend(db, principal=principal, intent=objective, limit=10)

        # 5. Tool selection (only APPROVED, non-revoked, non-benchmark tools)
        selected_tool: dict[str, Any] | None = None
        selected_params: dict[str, Any] | None = None
        selection_reason = "no_derivable_authorized_tool_in_intent"
        for candidate in recommended:
            if allowed_tool_names is not None and candidate["full_name"] not in allowed_tool_names:
                continue
            if candidate.get("trust_status") != TrustStatus.APPROVED.value or candidate.get("is_revoked"):
                continue
            if candidate.get("is_benchmark"):
                continue
            params = _derive_tool_params(candidate, objective)
            if params is None:
                continue
            selected_tool = candidate
            selected_params = params
            selection_reason = "best_approved_tool_with_derivable_params"
            break

        # 6. Permission check
        permission_check: dict[str, Any] = {
            "required_scope": "tools:execute",
            "principal_has_scope": principal.has_scope("tools:execute"),
            "allowed": False,
            "reason": "no_tool_selected",
        }
        if selected_tool is not None:
            if permission_check["principal_has_scope"]:
                permission_check["allowed"] = True
                permission_check["reason"] = "scope_granted"
            else:
                permission_check["reason"] = "missing_scope:tools:execute"
                record_security_event(
                    db,
                    tenant_id=principal.tenant_id,
                    severity="high",
                    event_type="agent_tool_permission_denied",
                    actor_id=principal.actor_id,
                    target=selected_tool["full_name"],
                    message="Agent pipeline attempted tool execution without tools:execute scope.",
                )

        # 7. Execution (governed by SecureExecutionEngine)
        tool_execution: dict[str, Any] | None = None
        validation: dict[str, Any] = {"checked": False}
        if selected_tool is not None and permission_check["allowed"] and selected_params is not None:
            execution = self.executor.execute_tool(
                db,
                principal=principal,
                tool_id=selected_tool["id"],
                params=selected_params,
            )
            output_valid = execution.status == "success" and execution.output_payload is not None
            validation = {
                "checked": True,
                "status": execution.status,
                "output_present": execution.output_payload is not None,
                "output_schema_enforced_by_executor": True,
                "valid": output_valid,
            }
            tool_execution = {
                "tool_id": selected_tool["id"],
                "full_name": selected_tool["full_name"],
                "params": selected_params,
                "execution_id": execution.id,
                "status": execution.status,
                "output": execution.output_payload,
                "error": execution.error_message,
                "sandbox_mode": execution.sandbox_mode,
            }

        # 8. Bounded multi-agent collaboration with shared task context
        context_items: list[dict[str, Any]] = [
            {"title": m["title"], "source": m.get("source") or "memory"} for m in memories[:4]
        ]
        if tool_execution is not None and tool_execution["status"] == "success":
            context_items.append(
                {
                    "title": f"tool result {tool_execution['full_name']}",
                    "source": f"tool_execution:{tool_execution['execution_id']}",
                }
            )
        contract = TaskContract(
            objective=objective,
            max_iterations=max(2, min(max_agents, 8)),
            selected_roles=agents,
            context_items=context_items,
        )
        multi_agent_result = self.multi_agent.execute_contract(contract)

        # 9. Memory update (authorization-aware; secrets are blocked by memory engine)
        memory_update: dict[str, Any]
        if principal.has_scope("memory:write"):
            try:
                tool_summary = (
                    f"Tool {tool_execution['full_name']} status={tool_execution['status']}."
                    if tool_execution
                    else "No tool executed."
                )
                summary = (
                    f"Agent pipeline finished objective: {objective[:180]}. "
                    f"{tool_summary} Consensus: {multi_agent_result['consensus']['status']}."
                )
                record = self.memory.create_memory(
                    db,
                    principal=principal,
                    category=MemoryCategory.AGENT,
                    title=f"agent-run:{intent['primary_intent']}:{contract.task_id}",
                    content=summary,
                    source="agent_pipeline",
                    confidence=0.7,
                    tags=["agent_pipeline", intent["primary_intent"]],
                )
                memory_update = {"stored": True, "memory_id": record.id}
            except SecurityViolationError as exc:
                memory_update = {"stored": False, "blocked": True, "reason": str(exc)}
        else:
            memory_update = {"stored": False, "blocked": False, "reason": "missing memory:write scope"}

        # 10. Final response
        if tool_execution and tool_execution["status"] == "success":
            final_response = (
                f"Objective handled by {len(agents)} agents. Executed {tool_execution['full_name']} "
                f"successfully with validated output. Consensus: {multi_agent_result['consensus']['status']}."
            )
        elif selected_tool is not None and not permission_check["allowed"]:
            final_response = (
                f"Objective analyzed by {len(agents)} agents. Tool execution denied: "
                f"{permission_check['reason']}. Consensus: {multi_agent_result['consensus']['status']}."
            )
        else:
            final_response = (
                f"Objective analyzed by {len(agents)} agents without tool execution. "
                f"Consensus: {multi_agent_result['consensus']['status']}."
            )

        run_id = uuid.uuid4().hex[:12]
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="agent.pipeline_run",
            resource_type="agent_pipeline",
            resource_id=run_id,
            outcome="success" if (tool_execution is None or tool_execution["status"] == "success") else "failed",
            details={
                "intent": intent["primary_intent"],
                "agents": [a.value for a in agents],
                "tool": tool_execution["full_name"] if tool_execution else None,
                "permission_allowed": permission_check["allowed"],
            },
        )

        return {
            "run_id": run_id,
            "task_id": contract.task_id,
            "objective": objective,
            "stages": {
                "intent_analysis": intent,
                "planning": plan,
                "agent_selection": [a.value for a in agents],
                "capability_discovery": {
                    "recommended_count": len(recommended),
                    "candidates": [r["full_name"] for r in recommended[:10]],
                },
                "tool_selection": {
                    "selected_tool": selected_tool["full_name"] if selected_tool else None,
                    "params": selected_params,
                    "reason": selection_reason,
                },
                "permission_check": permission_check,
                "execution": tool_execution,
                "result_validation": validation,
                "memory_update": memory_update,
                "final_response": final_response,
            },
            "specialists": [a.value for a in agents],
            "multi_agent": multi_agent_result,
            "final_response": final_response,
        }
