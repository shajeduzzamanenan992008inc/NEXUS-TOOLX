"""Mission 27 facade: Tool Intelligence coordinator, summary and event outbox API.

The individual capabilities live in focused modules (capability, generator,
delegation, verification, harvester, dedup, benchmark, lifecycle, selection).
This module only composes them behind one coordinator and exposes the
tenant-scoped dashboard summary/outbox read models.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.types import Principal, TrustStatus
from engines.tool_intelligence.benchmark import ToolBenchmarkEngine
from engines.tool_intelligence.capability import CapabilityDetector
from engines.tool_intelligence.dedup import SemanticDeduplicator
from engines.tool_intelligence.delegation import AgentDelegationService
from engines.tool_intelligence.events import event_bus, serialize_event
from engines.tool_intelligence.common import iso
from core.types import utc_now
from engines.tool_intelligence.generator import ToolGenerator
from engines.tool_intelligence.harvester import ToolHarvester
from engines.tool_intelligence.lifecycle import ToolLifecycleService
from engines.tool_intelligence.selection import SelectionEngine
from engines.tool_intelligence.verification import CandidateVerifier
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope
from storage.models import (
    AgentDelegation,
    BenchmarkRun,
    DuplicateRelationship,
    GenerationTask,
    HarvestEvent,
    PlatformEvent,
    SelectionDecision,
    SecurityFinding,
    ToolRegistryRecord,
    ToolTest,
    VerificationRun,
)


def _count(db: Session, model: Any, *conditions: Any) -> int:
    stmt = select(func.count(model.id))
    if conditions:
        stmt = stmt.where(*conditions)
    return int(db.scalar(stmt) or 0)


class ToolIntelligenceEngine:
    """Single entry point used by the API router and dashboard."""

    def __init__(self) -> None:
        self.capability = CapabilityDetector()
        self.generator = ToolGenerator()
        self.delegation = AgentDelegationService()
        self.verifier = CandidateVerifier()
        self.harvester = ToolHarvester()
        self.dedup = SemanticDeduplicator()
        self.benchmark = ToolBenchmarkEngine()
        self.lifecycle = ToolLifecycleService()
        self.selection = SelectionEngine()
        self.events = event_bus

    # ------------------------------------------------------------------ reads
    def summary(self, db: Session, *, principal: Principal) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        settings = get_settings()
        tenant = principal.tenant_id
        tool_filters = (
            ToolRegistryRecord.tenant_id == tenant,
            ToolRegistryRecord.is_benchmark.is_(False),
        )
        active_enabled = _count(
            db,
            ToolRegistryRecord,
            *tool_filters,
            ToolRegistryRecord.lifecycle_status == "active",
            ToolRegistryRecord.execution_status == "enabled",
            ToolRegistryRecord.is_revoked.is_(False),
        )
        verified = _count(
            db,
            ToolRegistryRecord,
            *tool_filters,
            ToolRegistryRecord.trust_status.in_([TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value]),
            ToolRegistryRecord.is_revoked.is_(False),
        )
        unverified = _count(
            db,
            ToolRegistryRecord,
            *tool_filters,
            ToolRegistryRecord.trust_status == TrustStatus.UNTRUSTED.value,
        )
        harvest_policies = [
            (event.capture_policy or {})
            for event in db.scalars(select(HarvestEvent).where(HarvestEvent.tenant_id == tenant))
        ]
        return {
            "tenant_id": tenant,
            "generated_at": iso(utc_now()),
            "policies": {
                "auto_activate": False,
                "explicit_activation_required": True,
                "explicit_rollback_required": True,
                "auto_register_harvested": False,
                "harvest_is_trust": False,
                "security_hard_gate": True,
                "best_is_not_merely_fastest": True,
                "one_capability_one_canonical_identity": True,
                "versions_recoverable_never_deleted": True,
                "configured_auto_activate": bool(settings.tool_generation_auto_activate),
                "verification_sandbox_mode": "isolated_subprocess_ast_sandbox",
                "provider_keys_configured": bool(
                    settings.openai_api_key or settings.anthropic_api_key or settings.gemini_api_key
                ),
            },
            "tools": {
                "total": _count(db, ToolRegistryRecord, *tool_filters),
                "active_enabled": active_enabled,
                "verified_or_approved": verified,
                "unverified": unverified,
                "deprecated_recoverable": _count(
                    db,
                    ToolRegistryRecord,
                    *tool_filters,
                    ToolRegistryRecord.lifecycle_status == "deprecated",
                ),
            },
            "generation": {
                "tasks_total": _count(db, GenerationTask, GenerationTask.tenant_id == tenant),
                "completed": _count(
                    db, GenerationTask, GenerationTask.tenant_id == tenant, GenerationTask.status == "completed"
                ),
                "delegated": _count(
                    db, GenerationTask, GenerationTask.tenant_id == tenant, GenerationTask.status == "delegated"
                ),
                "failed": _count(
                    db, GenerationTask, GenerationTask.tenant_id == tenant, GenerationTask.status == "failed"
                ),
            },
            "delegation": {
                "total": _count(db, AgentDelegation, AgentDelegation.tenant_id == tenant),
                "pending": _count(
                    db, AgentDelegation, AgentDelegation.tenant_id == tenant, AgentDelegation.status == "pending"
                ),
                "verified": _count(
                    db, AgentDelegation, AgentDelegation.tenant_id == tenant, AgentDelegation.status == "verified"
                ),
                "rejected": _count(
                    db, AgentDelegation, AgentDelegation.tenant_id == tenant, AgentDelegation.status == "rejected"
                ),
                "protocol": "NEXUS_TOOL_DELEGATION_V1",
                "auto_activated": False,
            },
            "verification": {
                "runs_total": _count(db, VerificationRun, VerificationRun.tenant_id == tenant),
                "passed": _count(
                    db, VerificationRun, VerificationRun.tenant_id == tenant, VerificationRun.passed.is_(True)
                ),
                "failed": _count(
                    db, VerificationRun, VerificationRun.tenant_id == tenant, VerificationRun.passed.is_(False)
                ),
                "blocking_findings": _count(
                    db,
                    SecurityFinding,
                    SecurityFinding.tenant_id == tenant,
                    SecurityFinding.blocking.is_(True),
                ),
                "tool_tests": _count(db, ToolTest, ToolTest.tenant_id == tenant),
            },
            "harvesting": {
                "events_total": _count(db, HarvestEvent, HarvestEvent.tenant_id == tenant),
                "mcp": _count(
                    db, HarvestEvent, HarvestEvent.tenant_id == tenant, HarvestEvent.source_type == "mcp"
                ),
                "project": _count(
                    db, HarvestEvent, HarvestEvent.tenant_id == tenant, HarvestEvent.source_type == "project"
                ),
                "agent": _count(
                    db, HarvestEvent, HarvestEvent.tenant_id == tenant, HarvestEvent.source_type == "agent"
                ),
                "rejected": sum(1 for policy in harvest_policies if policy.get("secret_policy") == "rejected"),
            },
            "deduplication": {
                "relationships_total": _count(db, DuplicateRelationship, DuplicateRelationship.tenant_id == tenant),
                "exact": _count(
                    db,
                    DuplicateRelationship,
                    DuplicateRelationship.tenant_id == tenant,
                    DuplicateRelationship.classification == "exact",
                ),
                "equivalent": _count(
                    db,
                    DuplicateRelationship,
                    DuplicateRelationship.tenant_id == tenant,
                    DuplicateRelationship.classification == "equivalent",
                ),
                "similar": _count(
                    db,
                    DuplicateRelationship,
                    DuplicateRelationship.tenant_id == tenant,
                    DuplicateRelationship.classification == "similar",
                ),
                "related": _count(
                    db,
                    DuplicateRelationship,
                    DuplicateRelationship.tenant_id == tenant,
                    DuplicateRelationship.classification == "related",
                ),
                "thresholds": {
                    "exact": settings.tool_dedup_exact_threshold,
                    "equivalent": settings.tool_dedup_equivalent_threshold,
                    "similar": settings.tool_dedup_similar_threshold,
                    "related": settings.tool_dedup_related_threshold,
                },
            },
            "benchmarking": {
                "runs_total": _count(db, BenchmarkRun, BenchmarkRun.tenant_id == tenant),
                "with_eligible_winner": _count(
                    db,
                    BenchmarkRun,
                    BenchmarkRun.tenant_id == tenant,
                    BenchmarkRun.winner_tool_id.is_not(None),
                ),
                "weights": settings.tool_benchmark_weights,
                "min_reliability": settings.tool_benchmark_min_reliability,
                "security_hard_gate": True,
            },
            "selection": {
                "decisions_total": _count(db, SelectionDecision, SelectionDecision.tenant_id == tenant),
                "activated": _count(
                    db,
                    SelectionDecision,
                    SelectionDecision.tenant_id == tenant,
                    SelectionDecision.outcome == "activated",
                ),
                "rollbacks": _count(
                    db,
                    SelectionDecision,
                    SelectionDecision.tenant_id == tenant,
                    SelectionDecision.outcome == "rollback",
                ),
            },
            "events": {
                "pending": _count(
                    db, PlatformEvent, PlatformEvent.tenant_id == tenant, PlatformEvent.status == "pending"
                ),
                "processed": _count(
                    db, PlatformEvent, PlatformEvent.tenant_id == tenant, PlatformEvent.status == "processed"
                ),
                "dead_letter": _count(
                    db, PlatformEvent, PlatformEvent.tenant_id == tenant, PlatformEvent.status == "dead_letter"
                ),
            },
        }

    def list_events(
        self,
        db: Session,
        *,
        principal: Principal,
        event_type: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(PlatformEvent).where(PlatformEvent.tenant_id == principal.tenant_id)
        if event_type:
            stmt = stmt.where(PlatformEvent.event_type == event_type)
        if status:
            stmt = stmt.where(PlatformEvent.status == status)
        rows = db.scalars(stmt.order_by(PlatformEvent.created_at.desc()).limit(max(1, min(limit, 500))))
        return [serialize_event(row) for row in rows]

    def process_events(
        self,
        db: Session,
        *,
        principal: Principal,
        limit: int = 100,
        ignore_backoff: bool = False,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:manage")
        result = event_bus.process_pending(
            db,
            tenant_id=principal.tenant_id,
            limit=limit,
            ignore_backoff=ignore_backoff,
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.process_events",
            resource_type="tenant",
            resource_id=principal.tenant_id,
            details=result,
        )
        return result
