"""Engine #17 — Capability Assessment Engine.

Evaluates agent and tool capabilities from real recorded execution metrics.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from storage.models import Agent, AgentCapability, ToolExecution, ToolRegistryRecord


class CapabilityAssessmentEngine:
    """Computes evidence-backed capability readiness scores from recorded telemetry."""

    def assess_tenant(self, db: Session, tenant_id: str) -> dict[str, Any]:
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == tenant_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        executions = list(
            db.scalars(select(ToolExecution).where(ToolExecution.tenant_id == tenant_id).limit(500))
        )
        agents = list(db.scalars(select(Agent).where(Agent.tenant_id == tenant_id)))
        caps = list(db.scalars(select(AgentCapability).where(AgentCapability.tenant_id == tenant_id)))

        total_exec = len(executions)
        ok_exec = sum(1 for e in executions if e.status == "success")
        success_rate = round(ok_exec / total_exec, 4) if total_exec else None
        approved_tools = sum(1 for t in tools if t.trust_status == "APPROVED")
        tested_tools = sum(1 for t in tools if t.test_status == "passed")

        return {
            "agents_count": len(agents),
            "declared_capabilities": len(caps),
            "verified_capabilities": sum(1 for c in caps if c.verified),
            "tools_total": len(tools),
            "tools_approved": approved_tools,
            "tools_tested": tested_tools,
            "executions_sampled": total_exec,
            "execution_success_rate": success_rate,
            "note": "Success rate is null until real tool executions are recorded." if total_exec == 0 else "Computed from live execution history.",
        }
