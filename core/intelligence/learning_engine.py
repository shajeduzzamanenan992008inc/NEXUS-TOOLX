"""Engine #11 — Learning Intelligence Engine (Controlled Self-Improvement).

Separates knowledge/workflow/tool optimization from security or production code.
Never self-modifies security rules or deploys changes without approval.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import NotFoundError, SecurityViolationError, ValidationFailureError
from core.types import Principal, UserRole
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from storage.models import ImprovementProposal, ToolRegistryRecord

_FORBIDDEN_CATEGORIES = {"security_policy", "auth_rules", "sandbox_disable", "rbac_override"}


class LearningIntelligenceEngine:
    """Evidence-based improvement proposal lifecycle (proposed -> tested -> approved -> rolled_out/rolled_back)."""

    def generate_proposals_from_metrics(self, db: Session, *, principal: Principal) -> list[ImprovementProposal]:
        require_scope(principal, "improvements:propose")
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        created: list[ImprovementProposal] = []
        for tool in tools:
            if tool.usage_count >= 1 and tool.error_count / max(tool.usage_count, 1) >= 0.25:
                prop = ImprovementProposal(
                    tenant_id=principal.tenant_id,
                    category="tool_optimization",
                    title=f"Reduce error rate on {tool.namespace}.{tool.name}",
                    evidence_summary=f"{tool.error_count}/{tool.usage_count} executions failed (avg {tool.avg_latency_ms}ms).",
                    proposed_change={"tool_id": tool.id, "action": "add_input_guards_and_regression_tests"},
                    baseline_metrics={"error_rate": round(tool.error_count / tool.usage_count, 4), "avg_latency_ms": tool.avg_latency_ms},
                    status="proposed",
                )
                db.add(prop)
                created.append(prop)
        db.flush()
        return created

    def create_proposal(
        self,
        db: Session,
        *,
        principal: Principal,
        category: str,
        title: str,
        evidence_summary: str,
        proposed_change: dict[str, Any],
        baseline_metrics: dict[str, Any] | None = None,
    ) -> ImprovementProposal:
        require_scope(principal, "improvements:propose")
        if category.lower() in _FORBIDDEN_CATEGORIES:
            raise SecurityViolationError("Self-improvement cannot alter security, auth, RBAC, or sandbox policies.")
        prop = ImprovementProposal(
            tenant_id=principal.tenant_id,
            category=category,
            title=title.strip()[:240],
            evidence_summary=evidence_summary.strip(),
            proposed_change=proposed_change,
            baseline_metrics=baseline_metrics or {},
            status="proposed",
        )
        db.add(prop)
        db.flush()
        return prop

    def approve_and_rollout(self, db: Session, *, principal: Principal, proposal_id: str, candidate_metrics: dict[str, Any] | None = None) -> ImprovementProposal:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        prop = db.get(ImprovementProposal, proposal_id)
        if prop is None:
            raise NotFoundError(f"Improvement proposal '{proposal_id}' not found.")
        require_tenant_match(principal, prop.tenant_id)
        if prop.status == "rolled_back":
            raise ValidationFailureError("Rolled-back proposal cannot be directly rolled out without re-testing.")
        if candidate_metrics:
            prop.candidate_metrics = candidate_metrics
        prop.status = "approved"
        prop.approved_by = principal.actor_id
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="improvement.approve",
            resource_type="improvement_proposal",
            resource_id=prop.id,
        )
        db.flush()
        return prop

    def rollback_proposal(self, db: Session, *, principal: Principal, proposal_id: str) -> ImprovementProposal:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        prop = db.get(ImprovementProposal, proposal_id)
        if prop is None:
            raise NotFoundError(f"Improvement proposal '{proposal_id}' not found.")
        require_tenant_match(principal, prop.tenant_id)
        prop.status = "rolled_back"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="improvement.rollback",
            resource_type="improvement_proposal",
            resource_id=prop.id,
        )
        db.flush()
        return prop
