"""Explicit selection, activation and rollback for Mission 27.

Rules enforced here:
- only independently verified / approved tools are eligible for activation;
- activation requires admin or operator privileges and is always explicit;
- high-risk verification evidence requires explicit admin approval
  (``approve_high_risk=True``);
- activating an implementation for a canonical capability deprecates competing
  active implementations for the same ``canonical_id`` WITHOUT deleting or
  revoking them (all versions remain recoverable);
- rollback is explicit and restores the previous tool/version, recorded in
  ``RollbackHistory`` / ``ActivationHistory`` / ``ToolLifecycleEvent``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.errors import (
    ApprovalRequiredError,
    AuthorizationError,
    NotFoundError,
    SecurityViolationError,
    ValidationFailureError,
)
from core.types import Principal, TrustStatus, UserRole, utc_now
from engines.tool_intelligence.common import iso
from engines.tool_intelligence.events import event_bus
from engines.tool_intelligence.lifecycle import record_lifecycle_event
from engines.tool_storage.engine import UniversalToolStorageEngine
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from storage.models import (
    ActivationHistory,
    BenchmarkRun,
    RollbackHistory,
    SelectionDecision,
    ToolRegistryRecord,
    ToolVersion,
    VerificationRun,
)

_ALLOWED_SECURITY_STATUSES = {"verified", "reviewed", "tested", "analyzed", "passed"}


def serialize_decision(decision: SelectionDecision) -> dict[str, Any]:
    return {
        "id": decision.id,
        "canonical_id": decision.canonical_id,
        "benchmark_run_id": decision.benchmark_run_id,
        "outcome": decision.outcome,
        "selected_tool_id": decision.selected_tool_id,
        "selected_version": decision.selected_version,
        "previous_tool_id": decision.previous_tool_id,
        "previous_version": decision.previous_version,
        "explanation": decision.explanation,
        "evidence": decision.evidence or {},
        "manual_override": decision.manual_override,
        "decided_by": decision.decided_by,
        "created_at": iso(decision.created_at),
    }


def serialize_activation(history: ActivationHistory) -> dict[str, Any]:
    return {
        "id": history.id,
        "tool_id": history.tool_id,
        "canonical_id": history.canonical_id,
        "version": history.version,
        "action": history.action,
        "status": history.status,
        "previous_tool_id": history.previous_tool_id,
        "previous_version": history.previous_version,
        "reason": history.reason,
        "active_sessions": history.active_sessions,
        "details": history.details or {},
        "activated_by": history.activated_by,
        "created_at": iso(history.created_at),
    }


def serialize_rollback(history: RollbackHistory) -> dict[str, Any]:
    return {
        "id": history.id,
        "tool_id": history.tool_id,
        "from_version": history.from_version,
        "to_version": history.to_version,
        "restored_tool_id": history.restored_tool_id,
        "reason": history.reason,
        "status": history.status,
        "details": history.details or {},
        "rolled_back_by": history.rolled_back_by,
        "created_at": iso(history.created_at),
    }


class SelectionEngine:
    def __init__(self) -> None:
        self.storage = UniversalToolStorageEngine()

    @staticmethod
    def _active_version(db: Session, tool: ToolRegistryRecord) -> ToolVersion | None:
        version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        if version is None:
            version = db.scalar(
                select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()).limit(1)
            )
        return version

    def _latest_benchmark(self, db: Session, *, tenant_id: str, canonical_id: str) -> BenchmarkRun | None:
        return db.scalar(
            select(BenchmarkRun)
            .where(
                BenchmarkRun.tenant_id == tenant_id,
                BenchmarkRun.canonical_id == canonical_id,
                BenchmarkRun.status.in_(["completed", "completed_no_eligible_candidate"]),
            )
            .order_by(BenchmarkRun.created_at.desc())
            .limit(1)
        )

    def _eligibility(
        self,
        db: Session,
        *,
        tool: ToolRegistryRecord,
        target_version: ToolVersion,
    ) -> dict[str, Any]:
        reasons: list[str] = []
        verification_run: VerificationRun | None = None
        if tool.is_revoked or tool.trust_status in {TrustStatus.REVOKED.value, TrustStatus.QUARANTINED.value}:
            reasons.append("Revoked or quarantined tools cannot be activated.")
        if tool.lifecycle_status == "archived":
            reasons.append("Archived tools must be explicitly restored before activation.")
        manifest = target_version.manifest or {}
        switching_version = target_version.version != tool.version
        if switching_version:
            if not manifest.get("verification_passed"):
                reasons.append("Target version is not independently verified.")
            run_id = manifest.get("verification_run_id")
            verification_run = db.get(VerificationRun, run_id) if run_id else None
            if verification_run is None:
                verification_run = db.scalar(
                    select(VerificationRun)
                    .where(
                        VerificationRun.tenant_id == tool.tenant_id,
                        VerificationRun.passed.is_(True),
                        VerificationRun.subject_id == f"{tool.id}:{target_version.version}",
                    )
                    .order_by(VerificationRun.finished_at.desc())
                    .limit(1)
                )
            if verification_run is None or not verification_run.passed:
                reasons.append("Target version has no passed independent verification run.")
        else:
            if tool.trust_status not in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value}:
                reasons.append(f"Tool trust status '{tool.trust_status}' is not VERIFIED or APPROVED.")
            if tool.test_status not in {"passed", "approved"}:
                reasons.append(f"Tool test status '{tool.test_status}' has not passed.")
            if tool.security_status in {"pending", "failed", "quarantined"} or tool.security_status not in _ALLOWED_SECURITY_STATUSES:
                reasons.append(f"Tool security status '{tool.security_status}' is not eligible.")
            verification_run = db.scalar(
                select(VerificationRun)
                .where(
                    VerificationRun.tenant_id == tool.tenant_id,
                    VerificationRun.tool_id == tool.id,
                    VerificationRun.passed.is_(True),
                )
                .order_by(VerificationRun.finished_at.desc())
                .limit(1)
            )
            if verification_run is None:
                # Staged version runs are stamped with tool_id too; match the active version manifest if present.
                run_id = manifest.get("verification_run_id")
                if run_id:
                    candidate_run = db.get(VerificationRun, run_id)
                    if candidate_run is not None and candidate_run.passed and candidate_run.tool_id in {None, tool.id}:
                        verification_run = candidate_run
        approval_required = bool(
            (verification_run.approval_required if verification_run else False)
            or manifest.get("approval_required")
            or ((verification_run.risk_level if verification_run else "") == "high")
        )
        return {
            "eligible": not reasons,
            "reasons": reasons,
            "verification_run": verification_run,
            "approval_required": approval_required,
            "switching_version": switching_version,
        }

    def recommend(self, db: Session, *, principal: Principal, canonical_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        canonical_id = (canonical_id or "").strip()
        if not canonical_id:
            raise ValidationFailureError("canonical_id is required.")
        benchmark = self._latest_benchmark(db, tenant_id=principal.tenant_id, canonical_id=canonical_id)
        tools = list(
            db.scalars(
                select(ToolRegistryRecord)
                .where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                    ToolRegistryRecord.canonical_id == canonical_id,
                )
                .order_by(ToolRegistryRecord.created_at.asc())
            )
        )
        candidates: list[dict[str, Any]] = []
        current_active: dict[str, Any] | None = None
        for tool in tools:
            active_version = self._active_version(db, tool)
            eligibility = self._eligibility(db, tool=tool, target_version=active_version) if active_version else {"eligible": False, "reasons": ["No versions available."], "approval_required": False}
            item = {
                "tool_id": tool.id,
                "name": f"{tool.namespace}.{tool.name}",
                "version": tool.version,
                "trust_status": tool.trust_status,
                "execution_status": tool.execution_status,
                "lifecycle_status": tool.lifecycle_status,
                "eligible": bool(eligibility["eligible"]),
                "reasons": eligibility["reasons"],
                "approval_required": bool(eligibility["approval_required"]),
            }
            candidates.append(item)
            if tool.execution_status == "enabled" and tool.lifecycle_status == "active" and not tool.is_revoked:
                current_active = item
        if benchmark is not None:
            recommendation = dict(benchmark.recommendation or {})
            recommendation["benchmark_run_id"] = benchmark.id
            return {
                "canonical_id": canonical_id,
                "benchmark_run_id": benchmark.id,
                "recommendation": recommendation,
                "recommended_tool_id": benchmark.winner_tool_id,
                "current_active_tool": current_active,
                "candidates": candidates,
                "auto_activated": False,
                "requires_explicit_activation": True,
                "manual_override_available": True,
            }
        verified_candidates = [c for c in candidates if c["eligible"]]
        recommendation = {
            "canonical_id": canonical_id,
            "outcome": "run_benchmark" if len(verified_candidates) >= 1 else "no_verified_candidate",
            "recommended_tool_id": None,
            "reason": (
                "No benchmark has been run yet; benchmark all verified implementations before selecting."
                if verified_candidates
                else "No verified eligible implementation exists for this canonical capability."
            ),
            "auto_activated": False,
            "requires_explicit_activation": True,
        }
        return {
            "canonical_id": canonical_id,
            "benchmark_run_id": None,
            "recommendation": recommendation,
            "recommended_tool_id": None,
            "current_active_tool": current_active,
            "candidates": candidates,
            "auto_activated": False,
            "requires_explicit_activation": True,
            "manual_override_available": True,
        }

    def activate(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        version: str | None = None,
        reason: str = "",
        approve_high_risk: bool = False,
        benchmark_run_id: str | None = None,
        manual_override: bool = False,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:manage")
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        if tool.is_benchmark:
            raise ValidationFailureError("Benchmark metadata records cannot be activated.")
        canonical = tool.canonical_id or f"{tool.namespace}.{tool.name}"
        if version:
            target = db.scalar(select(ToolVersion).where(ToolVersion.tool_id == tool.id, ToolVersion.version == version))
            if target is None:
                raise NotFoundError(f"Version '{version}' not found for tool '{tool.name}'.")
        else:
            target = self._active_version(db, tool)
            if target is None:
                raise NotFoundError(f"Tool '{tool.name}' has no versions to activate.")

        eligibility = self._eligibility(db, tool=tool, target_version=target)
        if not eligibility["eligible"]:
            raise ValidationFailureError(
                "Tool is not eligible for activation.",
                details={"reasons": eligibility["reasons"], "required": "independently verified/approved tool"},
            )
        if eligibility["approval_required"]:
            if principal.role != UserRole.ADMIN:
                raise AuthorizationError(
                    "High-risk verification evidence requires explicit admin approval for activation.",
                    details={"approval_required": True, "admin_required": True},
                )
            if not approve_high_risk:
                raise ApprovalRequiredError(
                    "High-risk tool activation requires approve_high_risk=True from an administrator.",
                    details={"approval_required": True, "tool_id": tool.id, "version": target.version},
                )

        # Resolve optional benchmark evidence and detect manual overrides.
        benchmark: BenchmarkRun | None = None
        if benchmark_run_id:
            benchmark = db.get(BenchmarkRun, benchmark_run_id)
            if benchmark is None:
                raise NotFoundError(f"Benchmark run '{benchmark_run_id}' not found.")
            require_tenant_match(principal, benchmark.tenant_id)
            if benchmark.canonical_id and benchmark.canonical_id != canonical:
                raise ValidationFailureError("Benchmark run canonical_id does not match the activated tool canonical_id.")
        else:
            benchmark = self._latest_benchmark(db, tenant_id=principal.tenant_id, canonical_id=canonical)
        benchmark_winner_differs = bool(benchmark and benchmark.winner_tool_id and benchmark.winner_tool_id != tool.id)
        override_used = bool(manual_override or benchmark_winner_differs)

        # Snapshot existing state for recoverability and rollback.
        old_tool_version = tool.version
        old_trust = tool.trust_status
        old_lifecycle = tool.lifecycle_status
        old_security = tool.security_status
        old_test = tool.test_status
        old_execution = tool.execution_status
        old_active_version_ids = [
            v.id for v in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True)))
        ]
        switching_version = target.version != tool.version

        # Deprecate competing active implementations for the same canonical capability.
        competitors = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.canonical_id == canonical,
                    ToolRegistryRecord.is_benchmark.is_(False),
                    ToolRegistryRecord.id != tool.id,
                    ToolRegistryRecord.lifecycle_status == "active",
                    ToolRegistryRecord.is_revoked.is_(False),
                )
            )
        )
        trust_priority = {
            TrustStatus.APPROVED.value: 4,
            TrustStatus.VERIFIED.value: 3,
            TrustStatus.TESTED.value: 2,
            TrustStatus.ANALYZED.value: 1,
            TrustStatus.UNTRUSTED.value: 0,
        }
        competitors.sort(
            key=lambda c: (
                1 if c.execution_status == "enabled" else 0,
                trust_priority.get(c.trust_status, -1),
                c.usage_count or 0,
            ),
            reverse=True,
        )
        deprecated_records: list[dict[str, Any]] = []
        now = utc_now()
        for competitor in competitors:
            prev_state = {
                "id": competitor.id,
                "name": f"{competitor.namespace}.{competitor.name}",
                "version": competitor.version,
                "trust_status": competitor.trust_status,
                "security_status": competitor.security_status,
                "test_status": competitor.test_status,
                "execution_status": competitor.execution_status,
                "lifecycle_status": competitor.lifecycle_status,
            }
            competitor.lifecycle_status = "deprecated"
            competitor.execution_status = "disabled"
            competitor.deprecated_at = now
            record_lifecycle_event(
                db,
                tenant_id=principal.tenant_id,
                tool=competitor,
                version=competitor.version,
                from_state=prev_state["lifecycle_status"],
                to_state="deprecated",
                reason=reason or f"Superseded by explicitly activated tool {tool.namespace}.{tool.name} ({tool.id}).",
                actor_id=principal.actor_id,
                details={"canonical_id": canonical, "superseded_by_tool_id": tool.id, "superseded_by_version": target.version, "recoverable": True},
            )
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.implementation_deprecated",
                resource_type="tool",
                resource_id=competitor.id,
                details={"canonical_id": canonical, "superseded_by_tool_id": tool.id, "kept_recoverable": True},
            )
            deprecated_records.append(prev_state)

        # Switch target version if requested / staged.
        if switching_version:
            for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id)):
                row.is_active = row.id == target.id
            tool.version = target.version
            tool.input_schema = target.input_schema or tool.input_schema
            tool.output_schema = target.output_schema or tool.output_schema
            manifest = dict(target.manifest or {})
            manifest.update({"staged": False, "pending_activation": False, "activated_at": iso(now), "verification_passed": True})
            target.manifest = manifest
        else:
            for vid in old_active_version_ids:
                row = db.get(ToolVersion, vid)
                if row is not None:
                    row.is_active = row.id == target.id
            target.is_active = True

        # Activate the selected verified implementation.
        tool.trust_status = TrustStatus.APPROVED.value
        tool.execution_status = "enabled"
        tool.lifecycle_status = "active"
        tool.deprecated_at = None
        tool.security_status = "verified"
        tool.test_status = "passed"
        db.flush()

        previous_competitor = deprecated_records[0] if deprecated_records else None
        previous_tool_id = previous_competitor["id"] if previous_competitor else (tool.id if switching_version else None)
        previous_version = (
            previous_competitor["version"] if previous_competitor else (old_tool_version if switching_version else None)
        )

        latest_run = benchmark if benchmark is not None else (eligibility["verification_run"] if eligibility.get("verification_run") else None)
        explanation_parts = [
            f"Explicit activation of {tool.namespace}.{tool.name} ({tool.id}) version {target.version}.",
        ]
        if reason:
            explanation_parts.append(f"Reason: {reason}")
        if deprecated_records:
            explanation_parts.append(
                "Deprecated previous active implementation(s): "
                + ", ".join(f"{item['name']} ({item['id']})" for item in deprecated_records)
                + " (retained and recoverable; not deleted or revoked)."
            )
        if benchmark is not None:
            if benchmark.winner_tool_id:
                explanation_parts.append(
                    f"Latest benchmark {benchmark.id} recommended tool {benchmark.winner_tool_id}"
                    + ("; explicit manual override recorded." if benchmark_winner_differs else "; selection matches recommendation.")
                )
            else:
                explanation_parts.append(f"Latest benchmark {benchmark.id} had no eligible winner; explicit manual decision recorded.")
        if eligibility["approval_required"]:
            explanation_parts.append("High-risk evidence approved explicitly by administrator (approve_high_risk=True).")
        explanation = " ".join(explanation_parts)

        verification_run = eligibility.get("verification_run")
        evidence = {
            "verification_run_id": verification_run.id if verification_run else None,
            "risk_level": verification_run.risk_level if verification_run else (target.manifest or {}).get("risk_level"),
            "approval_required": bool(eligibility["approval_required"]),
            "approved_high_risk": bool(eligibility["approval_required"] and approve_high_risk),
            "benchmark_run_id": benchmark.id if benchmark else None,
            "benchmark_winner_tool_id": benchmark.winner_tool_id if benchmark else None,
            "benchmark_winner_differs": benchmark_winner_differs,
            "benchmark_recommendation": benchmark.recommendation if benchmark else None,
            "manual_override": override_used,
            "deprecated_implementations": deprecated_records,
            "version_switched": switching_version,
            "from_version": old_tool_version,
            "to_version": target.version,
            "active_sessions": 0,
            "previous_state": {
                "trust_status": old_trust,
                "security_status": old_security,
                "test_status": old_test,
                "execution_status": old_execution,
                "lifecycle_status": old_lifecycle,
                "version": old_tool_version,
            },
            "canonical_policy": "one capability -> one canonical identity; explicit activation only",
            "auto_activated": False,
        }
        decision = SelectionDecision(
            tenant_id=principal.tenant_id,
            canonical_id=canonical,
            benchmark_run_id=benchmark.id if benchmark else None,
            outcome="activated",
            selected_tool_id=tool.id,
            selected_version=target.version,
            previous_tool_id=previous_tool_id,
            previous_version=previous_version,
            explanation=explanation,
            evidence=evidence,
            manual_override=override_used,
            decided_by=principal.actor_id,
        )
        db.add(decision)
        db.flush()

        activation = ActivationHistory(
            tenant_id=principal.tenant_id,
            tool_id=tool.id,
            canonical_id=canonical,
            version=target.version,
            action="activate",
            status="completed",
            previous_tool_id=previous_tool_id,
            previous_version=previous_version,
            reason=reason[:2000],
            active_sessions=0,
            details={
                "decision_id": decision.id,
                "canonical_id": canonical,
                "deprecated_tools": deprecated_records,
                "version_switched": switching_version,
                "from_version": old_tool_version,
                "to_version": target.version,
                "previous_state": evidence["previous_state"],
                "verification_run_id": evidence["verification_run_id"],
                "benchmark_run_id": benchmark.id if benchmark else None,
                "approval_required": bool(eligibility["approval_required"]),
                "approved_high_risk": bool(eligibility["approval_required"] and approve_high_risk),
                "auto_activated": False,
            },
            activated_by=principal.actor_id,
        )
        db.add(activation)
        db.flush()

        record_lifecycle_event(
            db,
            tenant_id=principal.tenant_id,
            tool=tool,
            version=target.version,
            from_state=old_trust,
            to_state=TrustStatus.APPROVED.value,
            reason=reason or "Explicit activation by authorized principal.",
            actor_id=principal.actor_id,
            details={
                "activation_history_id": activation.id,
                "decision_id": decision.id,
                "from_lifecycle": old_lifecycle,
                "desired_implementation": canonical,
                "manual_override": override_used,
                "approval_required": bool(eligibility["approval_required"]),
                "approved_high_risk": bool(eligibility["approval_required"] and approve_high_risk),
            },
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.tool_activated",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "canonical_id": canonical,
                "version": target.version,
                "previous_tool_id": previous_tool_id,
                "previous_version": previous_version,
                "deprecated_tool_ids": [item["id"] for item in deprecated_records],
                "decision_id": decision.id,
                "activation_id": activation.id,
                "manual_override": override_used,
                "approval_required": bool(eligibility["approval_required"]),
                "approved_high_risk": bool(eligibility["approval_required"] and approve_high_risk),
                "auto_activated": False,
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="tool.activated",
            aggregate_type="tool",
            aggregate_id=tool.id,
            idempotency_key=f"activation:{activation.id}",
            payload={
                "tool_id": tool.id,
                "canonical_id": canonical,
                "version": target.version,
                "decision_id": decision.id,
                "previous_tool_id": previous_tool_id,
                "previous_version": previous_version,
                "deprecated_tool_ids": [item["id"] for item in deprecated_records],
                "manual_override": override_used,
            },
        )
        db.flush()
        refreshed = db.get(ToolRegistryRecord, tool.id)
        return {
            "tool": self.storage.serialize_tool(db, refreshed, detail=True),
            "decision": serialize_decision(decision),
            "activation": serialize_activation(activation),
            "deprecated_tools": deprecated_records,
            "approval_required": bool(eligibility["approval_required"]),
            "approved_high_risk": bool(eligibility["approval_required"] and approve_high_risk),
            "manual_override": override_used,
            "rollback_available": bool(previous_tool_id or previous_version),
            "rollback_target": {"tool_id": previous_tool_id, "version": previous_version},
            "auto_activated": False,
        }

    def rollback(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str | None = None,
        canonical_id: str | None = None,
        to_version: str | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:manage")
        current_tool: ToolRegistryRecord | None = None
        latest_activation: ActivationHistory | None = None
        if tool_id:
            current_tool = db.get(ToolRegistryRecord, tool_id)
            if current_tool is None:
                raise NotFoundError(f"Tool '{tool_id}' not found.")
            require_tenant_match(principal, current_tool.tenant_id)
            canonical = current_tool.canonical_id or f"{current_tool.namespace}.{current_tool.name}"
            latest_activation = db.scalar(
                select(ActivationHistory)
                .where(
                    ActivationHistory.tenant_id == principal.tenant_id,
                    ActivationHistory.canonical_id == canonical,
                    ActivationHistory.action == "activate",
                    ActivationHistory.status == "completed",
                )
                .order_by(ActivationHistory.created_at.desc())
                .limit(1)
            )
        elif canonical_id or to_version:
            if canonical_id:
                canonical = canonical_id
                latest_activation = db.scalar(
                    select(ActivationHistory)
                    .where(
                        ActivationHistory.tenant_id == principal.tenant_id,
                        ActivationHistory.canonical_id == canonical,
                        ActivationHistory.action == "activate",
                        ActivationHistory.status == "completed",
                    )
                    .order_by(ActivationHistory.created_at.desc())
                    .limit(1)
                )
            else:
                candidate_versions = list(
                    db.scalars(
                        select(ToolVersion).where(ToolVersion.tenant_id == principal.tenant_id, ToolVersion.version == to_version)
                    )
                )
                matched = [v for v in candidate_versions if db.get(ToolRegistryRecord, v.tool_id) is not None and db.get(ToolRegistryRecord, v.tool_id).tenant_id == principal.tenant_id]
                if len(matched) != 1:
                    raise ValidationFailureError("Specify tool_id or canonical_id when rolling back by version.")
                current_tool = db.get(ToolRegistryRecord, matched[0].tool_id)
                canonical = current_tool.canonical_id or f"{current_tool.namespace}.{current_tool.name}"
                latest_activation = db.scalar(
                    select(ActivationHistory)
                    .where(
                        ActivationHistory.tenant_id == principal.tenant_id,
                        ActivationHistory.canonical_id == canonical,
                        ActivationHistory.action == "activate",
                        ActivationHistory.status == "completed",
                    )
                    .order_by(ActivationHistory.created_at.desc())
                    .limit(1)
                )
            if current_tool is None and latest_activation is not None:
                current_tool = db.get(ToolRegistryRecord, latest_activation.tool_id)
                if current_tool is None or current_tool.tenant_id != principal.tenant_id:
                    current_tool = None
        else:
            raise ValidationFailureError("tool_id or canonical_id is required for rollback.")
        if current_tool is None:
            if latest_activation is not None:
                current_tool = db.get(ToolRegistryRecord, latest_activation.tool_id)
            if current_tool is None:
                raise NotFoundError("No tool found to roll back.")
        if current_tool.tenant_id != principal.tenant_id:
            raise NotFoundError("No tool found to roll back.")
        canonical = canonical or current_tool.canonical_id or f"{current_tool.namespace}.{current_tool.name}"
        if latest_activation is None:
            latest_activation = db.scalar(
                select(ActivationHistory)
                .where(
                    ActivationHistory.tenant_id == principal.tenant_id,
                    ActivationHistory.canonical_id == canonical,
                    ActivationHistory.action == "activate",
                    ActivationHistory.status == "completed",
                )
                .order_by(ActivationHistory.created_at.desc())
                .limit(1)
            )

        current_from_version = current_tool.version
        restored_tool = current_tool
        target_version = to_version or (latest_activation.previous_version if latest_activation else None)
        previous_tool_id = latest_activation.previous_tool_id if latest_activation else None
        if (
            not to_version
            and previous_tool_id
            and previous_tool_id != current_tool.id
        ):
            candidate = db.get(ToolRegistryRecord, previous_tool_id)
            if candidate is None:
                raise NotFoundError("Previous tool recorded in activation history no longer exists.")
            require_tenant_match(principal, candidate.tenant_id)
            if candidate.is_revoked or candidate.trust_status in {TrustStatus.REVOKED.value, TrustStatus.QUARANTINED.value}:
                raise SecurityViolationError("Previous tool is revoked or quarantined and cannot be restored automatically.")
            if candidate.lifecycle_status == "archived":
                raise ValidationFailureError("Previous tool was archived and must be restored explicitly first.")
            candidate_verified = candidate.trust_status in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value} or bool(
                db.scalar(
                    select(VerificationRun.id).where(
                        VerificationRun.tenant_id == principal.tenant_id,
                        VerificationRun.tool_id == candidate.id,
                        VerificationRun.passed.is_(True),
                    )
                )
            )
            if not candidate_verified:
                raise SecurityViolationError(
                    "Previous implementation was never independently verified and cannot be restored automatically."
                )
            restored_tool = candidate
            switch_tool = True
        else:
            switch_tool = False
            if not target_version:
                raise ValidationFailureError("No previous tool or version is recorded for rollback; specify to_version explicitly.")
            if restored_tool.is_revoked:
                raise SecurityViolationError("Revoked tools cannot be rolled back.")

        if target_version:
            version_row = db.scalar(
                select(ToolVersion).where(ToolVersion.tool_id == restored_tool.id, ToolVersion.version == target_version)
            )
            if version_row is None:
                raise NotFoundError(f"Version '{target_version}' not found for tool '{restored_tool.namespace}.{restored_tool.name}'.")
        else:
            version_row = self._active_version(db, restored_tool)
            if version_row is None:
                raise NotFoundError("Restored tool has no version to restore.")
            target_version = version_row.version

        snapshot_previous_state = (
            (latest_activation.details or {}).get("previous_state") if latest_activation else None
        ) or {}
        restored_from_version = restored_tool.version
        now = utc_now()

        if switch_tool:
            # Deprecate (never delete/revoke) the implementation being rolled back.
            current_prev_lifecycle = current_tool.lifecycle_status
            current_tool.lifecycle_status = "deprecated"
            current_tool.execution_status = "disabled"
            current_tool.deprecated_at = now
            record_lifecycle_event(
                db,
                tenant_id=principal.tenant_id,
                tool=current_tool,
                version=current_from_version,
                from_state=current_prev_lifecycle,
                to_state="deprecated",
                reason=reason or f"Rolled back to previous implementation {restored_tool.namespace}.{restored_tool.name}.",
                actor_id=principal.actor_id,
                details={"canonical_id": canonical, "rollback_restored_tool_id": restored_tool.id, "kept_recoverable": True},
            )
        else:
            for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == restored_tool.id)):
                row.is_active = row.id == version_row.id
            version_row.is_active = True

        # Restore the previous tool/version to an active, verified, executable state.
        restore_trust = snapshot_previous_state.get("trust_status") if (not switch_tool and snapshot_previous_state.get("version") == target_version) else None
        if restore_trust not in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value}:
            if restored_tool.trust_status in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value}:
                restore_trust = restored_tool.trust_status
            elif (version_row.manifest or {}).get("verification_passed"):
                restore_trust = TrustStatus.VERIFIED.value
            else:
                restore_trust = TrustStatus.APPROVED.value
        restored_tool.version = version_row.version
        restored_tool.input_schema = version_row.input_schema or restored_tool.input_schema
        restored_tool.output_schema = version_row.output_schema or restored_tool.output_schema
        restored_tool.trust_status = restore_trust
        restored_tool.execution_status = "enabled"
        restored_tool.lifecycle_status = "active"
        restored_tool.deprecated_at = None
        restored_tool.security_status = "verified"
        if restored_tool.test_status not in {"passed", "approved"}:
            restored_tool.test_status = "passed"
        db.flush()

        rollback = RollbackHistory(
            tenant_id=principal.tenant_id,
            tool_id=current_tool.id,
            from_version=current_from_version,
            to_version=target_version,
            restored_tool_id=restored_tool.id,
            reason=reason[:2000],
            status="completed",
            details={
                "canonical_id": canonical,
                "activation_history_id": latest_activation.id if latest_activation else None,
                "switched_tool": switch_tool,
                "deprecated_current_tool": switch_tool,
                "current_tool_lifecycle": current_tool.lifecycle_status,
                "restored_tool_version": target_version,
                "restored_tool_previous_version": restored_from_version,
                "recoverable": True,
                "auto_deleted": False,
            },
            rolled_back_by=principal.actor_id,
        )
        db.add(rollback)
        db.flush()

        decision = SelectionDecision(
            tenant_id=principal.tenant_id,
            canonical_id=canonical,
            benchmark_run_id=None,
            outcome="rollback",
            selected_tool_id=restored_tool.id,
            selected_version=target_version,
            previous_tool_id=current_tool.id,
            previous_version=current_from_version,
            explanation=(
                f"Explicit rollback from {current_tool.namespace}.{current_tool.name} version {current_from_version} "
                f"to {restored_tool.namespace}.{restored_tool.name} version {target_version}."
                + (f" Reason: {reason}" if reason else "")
                + " Previous implementation retained as deprecated and recoverable."
            ),
            evidence={
                "rollback_history_id": rollback.id,
                "previous_activation_id": latest_activation.id if latest_activation else None,
                "switched_tool": switch_tool,
                "from_version": current_from_version,
                "to_version": target_version,
                "manual_override": True,
                "auto_deleted": False,
            },
            manual_override=True,
            decided_by=principal.actor_id,
        )
        db.add(decision)
        db.flush()

        activation = ActivationHistory(
            tenant_id=principal.tenant_id,
            tool_id=restored_tool.id,
            canonical_id=canonical,
            version=target_version,
            action="rollback",
            status="completed",
            previous_tool_id=current_tool.id,
            previous_version=current_from_version,
            reason=reason[:2000],
            active_sessions=0,
            details={
                "rollback_history_id": rollback.id,
                "decision_id": decision.id,
                "switched_tool": switch_tool,
                "restored_from_version": restored_from_version,
            },
            activated_by=principal.actor_id,
        )
        db.add(activation)
        db.flush()

        record_lifecycle_event(
            db,
            tenant_id=principal.tenant_id,
            tool=restored_tool,
            version=target_version,
            from_state=str((latest_activation.details or {}).get("previous_state", {}).get("trust_status", restored_tool.trust_status)) if not switch_tool else restored_tool.trust_status,
            to_state=f"rollback_restored:{restore_trust}",
            reason=reason or "Explicit rollback to previous verified implementation.",
            actor_id=principal.actor_id,
            details={
                "rollback_history_id": rollback.id,
                "decision_id": decision.id,
                "from_tool_id": current_tool.id,
                "from_version": current_from_version,
                "to_version": target_version,
                "recoverable": True,
            },
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.tool_rollback",
            resource_type="tool",
            resource_id=current_tool.id,
            details={
                "canonical_id": canonical,
                "from_version": current_from_version,
                "to_version": target_version,
                "restored_tool_id": restored_tool.id,
                "switched_tool": switch_tool,
                "rollback_history_id": rollback.id,
                "decision_id": decision.id,
                "deprecated_current_tool": switch_tool,
                "recoverable": True,
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="tool.rollback.completed",
            aggregate_type="tool",
            aggregate_id=restored_tool.id,
            idempotency_key=f"rollback:{rollback.id}",
            payload={
                "rollback_history_id": rollback.id,
                "canonical_id": canonical,
                "from_tool_id": current_tool.id,
                "from_version": current_from_version,
                "restored_tool_id": restored_tool.id,
                "to_version": target_version,
                "switched_tool": switch_tool,
            },
        )
        db.flush()
        restored_refreshed = db.get(ToolRegistryRecord, restored_tool.id)
        current_refreshed = db.get(ToolRegistryRecord, current_tool.id)
        return {
            "tool": self.storage.serialize_tool(db, restored_refreshed, detail=True),
            "rollback": serialize_rollback(rollback),
            "decision": serialize_decision(decision),
            "activation": serialize_activation(activation),
            "deprecated_current_tool": self.storage.serialize_tool(db, current_refreshed) if switch_tool else None,
            "recoverable": True,
            "restored_tool_id": restored_tool.id,
            "restored_version": target_version,
        }

    def history(
        self,
        db: Session,
        *,
        principal: Principal,
        canonical_id: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        decision_stmt = select(SelectionDecision).where(SelectionDecision.tenant_id == principal.tenant_id)
        activation_stmt = select(ActivationHistory).where(ActivationHistory.tenant_id == principal.tenant_id)
        rollback_stmt = select(RollbackHistory).where(RollbackHistory.tenant_id == principal.tenant_id)
        if canonical_id:
            decision_stmt = decision_stmt.where(SelectionDecision.canonical_id == canonical_id)
            activation_stmt = activation_stmt.where(ActivationHistory.canonical_id == canonical_id)
            rollback_stmt = rollback_stmt.where(
                RollbackHistory.tool_id.in_(
                    select(ToolRegistryRecord.id).where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.canonical_id == canonical_id,
                    )
                )
            )
        lim = max(1, min(limit, 500))
        decisions = list(db.scalars(decision_stmt.order_by(SelectionDecision.created_at.desc()).limit(lim)))
        activations = list(db.scalars(activation_stmt.order_by(ActivationHistory.created_at.desc()).limit(lim)))
        rollbacks = list(db.scalars(rollback_stmt.order_by(RollbackHistory.created_at.desc()).limit(lim)))
        return {
            "decisions": [serialize_decision(d) for d in decisions],
            "activations": [serialize_activation(a) for a in activations],
            "rollbacks": [serialize_rollback(r) for r in rollbacks],
        }
