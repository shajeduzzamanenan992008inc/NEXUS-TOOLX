"""Final three-registry structure: Global, Temporary, and Quarantine registries.

- Global Registry (Verified • Approved • Publicly Available): only tools that passed all
  mandatory tests, hold APPROVED trust, have a clean security status, are active, and
  have execution enabled.
- Temporary Registry (Pending • AI Limit Paused • Unverified): safe holding area for
  incomplete Global Tool submissions. No tool here is public or executable.
- Quarantine Registry (Failed • Suspicious • Blocked): tools held for security or
  critical verification failures, rejection, or revocation. No tool here is public or
  executable.

Registry membership is stored in ``ToolRegistryRecord.registry_scope`` (``global``,
``temporary``, ``quarantine``, or a private ``personal``/``project`` scope) and the
submission lifecycle/checkpoint is stored in ``TemporaryRegistry``.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import (
    ConflictError,
    NotFoundError,
    SecurityViolationError,
    ValidationFailureError,
)
from core.types import (
    Principal,
    RegistryScope,
    TemporaryRegistryStatus,
    ToolSource,
    TrustStatus,
    UserRole,
    utc_now,
)
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from storage.models import (
    EvaluationRun,
    SecurityFinding,
    TemporaryRegistry,
    ToolDependency,
    ToolPermission,
    ToolProvenance,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
    VerificationRun,
)

PUBLIC_SCOPE = RegistryScope.GLOBAL.value
TEMPORARY_SCOPE = RegistryScope.TEMPORARY.value
QUARANTINE_SCOPE = RegistryScope.QUARANTINE.value
PRIVATE_SCOPES: tuple[str, ...] = (RegistryScope.PERSONAL.value, RegistryScope.PROJECT.value)

GLOBAL_TEST_STATUSES: tuple[str, ...] = ("passed", "approved")
GLOBAL_TRUST_STATUSES: tuple[str, ...] = (TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value)
GLOBAL_BLOCKED_SECURITY_STATUSES: tuple[str, ...] = (
    "failed",
    "quarantined",
    "suspicious",
    "blocked",
    "rejected",
)
_APPROVER_ROLES = {UserRole.ADMIN, UserRole.OPERATOR}
REQUIRED_VERIFICATION_STAGES: tuple[str, ...] = (
    "manifest",
    "static_security",
    "sandbox_execution",
    "risk_policy",
    "final_verdict",
)

# Status values shown in (and allowed for) the Temporary Registry.
TEMPORARY_STATUS_GROUP: tuple[str, ...] = (
    TemporaryRegistryStatus.PENDING_VERIFICATION.value,
    TemporaryRegistryStatus.AI_LIMIT_PAUSED.value,
    TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value,
    TemporaryRegistryStatus.TESTING_IN_PROGRESS.value,
    TemporaryRegistryStatus.VERIFICATION_BLOCKED.value,
    TemporaryRegistryStatus.READY_FOR_PUBLICATION.value,
)
# Status values shown in (and allowed for) the Quarantine Registry.
QUARANTINE_STATUS_GROUP: tuple[str, ...] = (
    TemporaryRegistryStatus.SECURITY_FAILED.value,
    TemporaryRegistryStatus.VERIFICATION_FAILED.value,
    TemporaryRegistryStatus.REJECTED.value,
)
QUARANTINE_CATEGORIES: tuple[str, ...] = ("failed", "suspicious", "blocked")
PAUSED_STATUSES: tuple[str, ...] = (
    TemporaryRegistryStatus.AI_LIMIT_PAUSED.value,
    TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value,
    TemporaryRegistryStatus.VERIFICATION_BLOCKED.value,
)

STATUS_LABELS: dict[str, str] = {
    TemporaryRegistryStatus.PENDING_VERIFICATION.value: "Pending",
    TemporaryRegistryStatus.AI_LIMIT_PAUSED.value: "AI Limit Paused",
    TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value: "AI Limit Paused",
    TemporaryRegistryStatus.TESTING_IN_PROGRESS.value: "Unverified",
    TemporaryRegistryStatus.VERIFICATION_BLOCKED.value: "Unverified",
    TemporaryRegistryStatus.READY_FOR_PUBLICATION.value: "Ready for Approval",
    TemporaryRegistryStatus.SECURITY_FAILED.value: "Suspicious",
    TemporaryRegistryStatus.VERIFICATION_FAILED.value: "Failed",
    TemporaryRegistryStatus.REJECTED.value: "Blocked",
    TemporaryRegistryStatus.APPROVED.value: "Approved",
}


def global_eligibility_clause() -> Any:
    """SQL clause matching tools that may appear in the public Global Registry."""
    return and_(
        ToolRegistryRecord.registry_scope == PUBLIC_SCOPE,
        ToolRegistryRecord.trust_status == TrustStatus.APPROVED.value,
        ToolRegistryRecord.test_status.in_(GLOBAL_TEST_STATUSES),
        ToolRegistryRecord.security_status.notin_(GLOBAL_BLOCKED_SECURITY_STATUSES),
        ToolRegistryRecord.is_revoked.is_(False),
        ToolRegistryRecord.is_benchmark.is_(False),
        ToolRegistryRecord.execution_status == "enabled",
        ToolRegistryRecord.lifecycle_status == "active",
    )


def is_global_eligible(tool: ToolRegistryRecord) -> bool:
    """Python mirror of :func:`global_eligibility_clause` for one tool record."""
    return (
        tool.registry_scope == PUBLIC_SCOPE
        and tool.trust_status == TrustStatus.APPROVED.value
        and tool.test_status in GLOBAL_TEST_STATUSES
        and tool.security_status not in GLOBAL_BLOCKED_SECURITY_STATUSES
        and not tool.is_revoked
        and not tool.is_benchmark
        and tool.execution_status == "enabled"
        and tool.lifecycle_status == "active"
    )


def registry_of(tool: ToolRegistryRecord) -> str:
    """Return which of the three registries (or private) a tool currently belongs to."""
    if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
        return QUARANTINE_SCOPE
    if tool.registry_scope == QUARANTINE_SCOPE or tool.trust_status == TrustStatus.QUARANTINED.value:
        return QUARANTINE_SCOPE
    if is_global_eligible(tool):
        return PUBLIC_SCOPE
    if tool.registry_scope in (PUBLIC_SCOPE, TEMPORARY_SCOPE):
        return TEMPORARY_SCOPE
    return "private"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class RegistryStructureService:
    """Single authority for moving tools between the three registries and private scope."""

    # ------------------------------------------------------------------ helpers
    def _get_tool(self, db: Session, principal: Principal, tool_id: str) -> ToolRegistryRecord:
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        return tool

    @staticmethod
    def _latest_submission(db: Session, tenant_id: str, tool_id: str) -> TemporaryRegistry | None:
        return db.scalar(
            select(TemporaryRegistry)
            .where(
                TemporaryRegistry.tenant_id == tenant_id,
                TemporaryRegistry.subject_type == "tool",
                TemporaryRegistry.subject_id == tool_id,
            )
            .order_by(TemporaryRegistry.created_at.desc())
            .limit(1)
        )

    @staticmethod
    def _relocate(db: Session, tool: ToolRegistryRecord, new_scope: str) -> None:
        """Move a tool into another registry slot, respecting the per-tenant scope uniqueness."""
        if tool.registry_scope == new_scope:
            return
        conflict = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == tool.tenant_id,
                ToolRegistryRecord.registry_scope == new_scope,
                ToolRegistryRecord.namespace == tool.namespace,
                ToolRegistryRecord.name == tool.name,
                ToolRegistryRecord.id != tool.id,
            )
        )
        if conflict is not None:
            raise ConflictError(
                f"Another tool '{tool.namespace}.{tool.name}' already occupies the "
                f"'{new_scope}' registry slot for this tenant."
            )
        tool.registry_scope = new_scope

    def _upsert_submission(
        self,
        db: Session,
        tool: ToolRegistryRecord,
        *,
        status: str,
        checkpoint: dict[str, Any] | None = None,
        failure_reason: str | None = None,
        ai_provider_checkpoint: str | None = None,
        score: float | None = None,
        stages_completed: int | None = None,
        stages_total: int | None = None,
        resolved_at: datetime | None = None,
        resolution_note: str | None = None,
    ) -> TemporaryRegistry:
        row = self._latest_submission(db, tool.tenant_id, tool.id)
        if row is None:
            row = TemporaryRegistry(
                tenant_id=tool.tenant_id,
                subject_type="tool",
                subject_id=tool.id,
                tool_id=tool.id,
                stages_total=22,
            )
            db.add(row)
        if stages_total is not None:
            row.stages_total = max(1, int(stages_total))
        row.status = status
        row.tool_id = tool.id
        if checkpoint is not None:
            merged = dict(row.checkpoint_data or {})
            merged.update(checkpoint)
            row.checkpoint_data = merged
        row.failure_reason = failure_reason
        if ai_provider_checkpoint is not None:
            row.ai_provider_checkpoint = ai_provider_checkpoint
        if score is not None:
            row.score = round(float(score), 4)
        if stages_completed is not None:
            row.stages_completed = max(0, min(int(stages_completed), int(row.stages_total or 22)))
        row.resolved_at = resolved_at
        row.resolution_note = resolution_note
        db.flush()
        return row

    @staticmethod
    def _quarantine_category(row: TemporaryRegistry | None, tool: ToolRegistryRecord) -> str:
        cp = (row.checkpoint_data if row is not None else None) or {}
        category = cp.get("quarantine_category")
        if category in QUARANTINE_CATEGORIES:
            return str(category)
        if row is not None:
            if row.status == TemporaryRegistryStatus.REJECTED.value:
                return "blocked"
            if row.status == TemporaryRegistryStatus.SECURITY_FAILED.value:
                return "suspicious"
        if tool.is_revoked or tool.trust_status in {TrustStatus.REVOKED.value, TrustStatus.QUARANTINED.value}:
            return "blocked"
        return "failed"

    def _serialize_submission(
        self, row: TemporaryRegistry | None, tool: ToolRegistryRecord
    ) -> dict[str, Any]:
        registry = registry_of(tool)
        cp = dict((row.checkpoint_data if row is not None else None) or {})
        status = row.status if row is not None else TemporaryRegistryStatus.PENDING_VERIFICATION.value
        category = self._quarantine_category(row, tool) if registry == QUARANTINE_SCOPE else None
        if registry == QUARANTINE_SCOPE and category is not None:
            label = category.capitalize()
        else:
            label = STATUS_LABELS.get(status, status.replace("_", " ").title())
        return {
            "submission_id": row.id if row is not None else None,
            "registry": registry,
            "tool_id": tool.id,
            "tenant_id": tool.tenant_id,
            "namespace": tool.namespace,
            "name": tool.name,
            "full_name": f"{tool.namespace}.{tool.name}",
            "description": tool.description,
            "category": tool.category,
            "version": tool.version,
            "source": tool.source,
            "registry_scope": tool.registry_scope,
            "trust_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "is_revoked": tool.is_revoked,
            "status": status,
            "status_label": label,
            "quarantine_category": category,
            "failure_reason": row.failure_reason if row is not None else None,
            "risk_level": row.risk_level if row is not None else "low",
            "score": row.score if row is not None else 0.0,
            "stages_completed": row.stages_completed if row is not None else 0,
            "stages_total": row.stages_total if row is not None else 22,
            "ai_provider_checkpoint": row.ai_provider_checkpoint if row is not None else None,
            "checkpoint_data": cp,
            "resolved_at": _iso(row.resolved_at) if row is not None else None,
            "resolution_note": row.resolution_note if row is not None else None,
            "created_at": _iso(row.created_at) if row is not None else _iso(tool.created_at),
            "updated_at": _iso(row.updated_at) if row is not None else _iso(tool.updated_at),
        }

    @staticmethod
    def _serialize_global(tool: ToolRegistryRecord) -> dict[str, Any]:
        return {
            "id": tool.id,
            "tool_id": tool.id,
            "registry": PUBLIC_SCOPE,
            "visibility": "public",
            "tenant_id": tool.tenant_id,
            "project_id": tool.project_id,
            "registry_scope": tool.registry_scope,
            "namespace": tool.namespace,
            "name": tool.name,
            "full_name": f"{tool.namespace}.{tool.name}",
            "description": tool.description,
            "category": tool.category,
            "source": tool.source,
            "version": tool.version,
            "trust_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "tags": tool.tags or [],
            "usage_count": tool.usage_count,
            "canonical_id": tool.canonical_id,
            "created_at": _iso(tool.created_at),
            "updated_at": _iso(tool.updated_at),
        }

    def _quarantine(
        self,
        db: Session,
        principal: Principal,
        tool: ToolRegistryRecord,
        *,
        category: str,
        reason: str,
        status: str | None = None,
        score: float | None = None,
        stages_completed: int | None = None,
        stages_total: int | None = None,
        checkpoint: dict[str, Any] | None = None,
        audit_actor: str | None = None,
        audit_actor_type: str | None = None,
    ) -> dict[str, Any]:
        if category not in QUARANTINE_CATEGORIES:
            raise ValidationFailureError(
                f"Unknown quarantine category '{category}'. Must be one of: {', '.join(QUARANTINE_CATEGORIES)}."
            )
        row = self._latest_submission(db, tool.tenant_id, tool.id)
        cp = dict((row.checkpoint_data if row is not None else None) or {})
        if checkpoint:
            cp.update(checkpoint)
        if tool.registry_scope in PRIVATE_SCOPES:
            cp["previous_registry_scope"] = tool.registry_scope
        elif tool.registry_scope == PUBLIC_SCOPE:
            cp["previous_registry_scope"] = PUBLIC_SCOPE
        else:
            # A Temporary submission that fails stays in Temporary after release for re-verification.
            cp["previous_registry_scope"] = TEMPORARY_SCOPE
        cp["quarantine_category"] = category
        if status is None:
            status = (
                TemporaryRegistryStatus.VERIFICATION_FAILED.value
                if category == "failed"
                else TemporaryRegistryStatus.SECURITY_FAILED.value
            )
        self._relocate(db, tool, QUARANTINE_SCOPE)
        tool.trust_status = TrustStatus.QUARANTINED.value
        tool.security_status = "quarantined"
        tool.execution_status = "disabled"
        if category in {"failed", "suspicious"}:
            tool.test_status = "failed"
        row = self._upsert_submission(
            db,
            tool,
            status=status,
            checkpoint=cp,
            failure_reason=reason or f"Quarantined ({category}).",
            score=score,
            stages_completed=stages_completed,
            stages_total=stages_total,
            resolved_at=None,
            resolution_note=None,
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=audit_actor or principal.actor_id,
            actor_type=audit_actor_type or principal.actor_type,
            action="registry.quarantine",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "category": category,
                "status": row.status,
                "reason": reason,
                "tool": f"{tool.namespace}.{tool.name}",
            },
        )
        record_security_event(
            db,
            tenant_id=tool.tenant_id,
            severity="high" if category in {"suspicious", "blocked"} else "medium",
            event_type="tool_quarantined",
            actor_id=audit_actor or principal.actor_id,
            target=f"{tool.namespace}.{tool.name}",
            message=f"Tool moved to Quarantine Registry ({category}): {reason or 'verification failure'}",
        )
        db.flush()
        return self._serialize_submission(row, tool)

    def _release_tool(
        self,
        db: Session,
        principal: Principal,
        tool: ToolRegistryRecord,
        *,
        note: str = "",
    ) -> dict[str, Any]:
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            raise SecurityViolationError("Revoked tools cannot be released from quarantine.")
        if tool.registry_scope != QUARANTINE_SCOPE and tool.trust_status != TrustStatus.QUARANTINED.value:
            raise ValidationFailureError("Tool is not in the Quarantine Registry.")
        row = self._latest_submission(db, tool.tenant_id, tool.id)
        cp = dict((row.checkpoint_data if row is not None else None) or {})
        previous = cp.get("previous_registry_scope")
        target_scope = previous if previous in PRIVATE_SCOPES else TEMPORARY_SCOPE
        cp.pop("quarantine_category", None)
        cp["previous_registry_scope"] = target_scope
        self._relocate(db, tool, target_scope)
        tool.trust_status = TrustStatus.ANALYZED.value
        tool.security_status = "analyzed"
        tool.test_status = "pending"
        tool.execution_status = "not_verified"
        row = self._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.PENDING_VERIFICATION.value,
            checkpoint=cp,
            failure_reason=None,
            resolved_at=None,
            resolution_note=note or "Released from Quarantine Registry; full re-verification required.",
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="registry.quarantine_release",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "target_registry": registry_of(tool),
                "target_scope": target_scope,
                "note": note,
                "tool": f"{tool.namespace}.{tool.name}",
            },
        )
        db.flush()
        return self._serialize_submission(row, tool)

    # ------------------------------------------------------------------ reads
    def summary(self, db: Session, *, principal: Principal) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        global_rows = list(db.scalars(select(ToolRegistryRecord).where(global_eligibility_clause())))
        public_unique: dict[tuple[str, str], ToolRegistryRecord] = {}
        for tool in sorted(global_rows, key=lambda t: (t.created_at, t.id)):
            key = (tool.namespace, tool.name)
            current = public_unique.get(key)
            if current is None or (current.tenant_id != principal.tenant_id and tool.tenant_id == principal.tenant_id):
                public_unique[key] = tool
        own_contributions = sum(1 for t in public_unique.values() if t.tenant_id == principal.tenant_id)
        private_total = int(
            db.scalar(
                select(func.count(ToolRegistryRecord.id)).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.registry_scope.in_(PRIVATE_SCOPES),
                    ToolRegistryRecord.is_revoked.is_(False),
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
            or 0
        )
        result: dict[str, Any] = {
            "global": {
                "label": "Global Registry",
                "criteria": ["Verified", "Approved", "Publicly Available"],
                "total": len(public_unique),
                "own_contributions": own_contributions,
                "visibility": "public",
            },
            "private": {"total": private_total},
        }
        if principal.role not in _APPROVER_ROLES:
            result["temporary"] = {
                "label": "Temporary Registry",
                "criteria": ["Pending", "AI Limit Paused", "Unverified"],
                "total": 0,
                "restricted": True,
                "statuses": {},
            }
            result["quarantine"] = {
                "label": "Quarantine Registry",
                "criteria": ["Failed", "Suspicious", "Blocked"],
                "total": 0,
                "restricted": True,
                "categories": {},
            }
            return result

        temp_tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.registry_scope == TEMPORARY_SCOPE,
                    ToolRegistryRecord.is_revoked.is_(False),
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        temp_statuses: dict[str, int] = {status: 0 for status in TEMPORARY_STATUS_GROUP}
        temp_total = 0
        for tool in temp_tools:
            if tool.trust_status in {TrustStatus.QUARANTINED.value, TrustStatus.REVOKED.value}:
                continue
            row = self._latest_submission(db, tool.tenant_id, tool.id)
            status = row.status if row is not None else TemporaryRegistryStatus.PENDING_VERIFICATION.value
            if status not in TEMPORARY_STATUS_GROUP:
                status = TemporaryRegistryStatus.PENDING_VERIFICATION.value
            temp_statuses[status] = temp_statuses.get(status, 0) + 1
            temp_total += 1

        quarantine_tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    or_(
                        ToolRegistryRecord.registry_scope == QUARANTINE_SCOPE,
                        ToolRegistryRecord.trust_status.in_(
                            [TrustStatus.QUARANTINED.value, TrustStatus.REVOKED.value]
                        ),
                    ),
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        categories: dict[str, int] = {category: 0 for category in QUARANTINE_CATEGORIES}
        for tool in quarantine_tools:
            row = self._latest_submission(db, tool.tenant_id, tool.id)
            category = self._quarantine_category(row, tool)
            categories[category] = categories.get(category, 0) + 1
        result["temporary"] = {
            "label": "Temporary Registry",
            "criteria": ["Pending", "AI Limit Paused", "Unverified"],
            "total": temp_total,
            "statuses": temp_statuses,
        }
        result["quarantine"] = {
            "label": "Quarantine Registry",
            "criteria": ["Failed", "Suspicious", "Blocked"],
            "total": len(quarantine_tools),
            "categories": categories,
        }
        return result

    def list_global(
        self,
        db: Session,
        *,
        principal: Principal,
        q: str = "",
        category: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)
        filters = [global_eligibility_clause()]
        if category:
            filters.append(ToolRegistryRecord.category == category)
        if q.strip():
            like = f"%{q.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(ToolRegistryRecord.name).like(like),
                    func.lower(ToolRegistryRecord.namespace).like(like),
                    func.lower(ToolRegistryRecord.description).like(like),
                )
            )
        rows = list(
            db.scalars(
                select(ToolRegistryRecord)
                .where(*filters)
                .order_by(ToolRegistryRecord.usage_count.desc(), ToolRegistryRecord.updated_at.desc())
            )
        )
        # Each tenant keeps its own copy of seeded native tools; show one public entry per name.
        deduped: dict[tuple[str, str], ToolRegistryRecord] = {}
        for tool in rows:
            key = (tool.namespace, tool.name)
            current = deduped.get(key)
            if current is None or (current.tenant_id != principal.tenant_id and tool.tenant_id == principal.tenant_id):
                deduped[key] = tool
        unique = list(deduped.values())
        start = (page - 1) * page_size
        return {
            "registry": PUBLIC_SCOPE,
            "label": "Global Registry",
            "criteria": ["Verified", "Approved", "Publicly Available"],
            "total": len(unique),
            "page": page,
            "page_size": page_size,
            "items": [self._serialize_global(t) for t in unique[start : start + page_size]],
        }

    def list_temporary(
        self,
        db: Session,
        *,
        principal: Principal,
        status: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        require_scope(principal, "tools:read")
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)
        status_filter: str | None = None
        if status:
            status_filter = status.strip().upper()
            if status_filter not in TEMPORARY_STATUS_GROUP:
                raise ValidationFailureError(
                    f"Status '{status}' is not a Temporary Registry status. "
                    f"Allowed: {', '.join(TEMPORARY_STATUS_GROUP)}."
                )
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.registry_scope == TEMPORARY_SCOPE,
                    ToolRegistryRecord.is_revoked.is_(False),
                    ToolRegistryRecord.is_benchmark.is_(False),
                    ToolRegistryRecord.trust_status.notin_(
                        [TrustStatus.QUARANTINED.value, TrustStatus.REVOKED.value]
                    ),
                )
            )
        )
        entries: list[tuple[datetime, dict[str, Any]]] = []
        for tool in tools:
            row = self._latest_submission(db, tool.tenant_id, tool.id)
            effective = row.status if row is not None else TemporaryRegistryStatus.PENDING_VERIFICATION.value
            if effective not in TEMPORARY_STATUS_GROUP:
                effective = TemporaryRegistryStatus.PENDING_VERIFICATION.value
            if status_filter and effective != status_filter:
                continue
            item = self._serialize_submission(row, tool)
            item["status"] = effective
            item["status_label"] = STATUS_LABELS.get(effective, effective)
            stamp = (row.updated_at if row is not None else None) or tool.updated_at or tool.created_at
            entries.append((stamp, item))
        entries.sort(key=lambda pair: pair[0], reverse=True)
        start = (page - 1) * page_size
        return {
            "registry": TEMPORARY_SCOPE,
            "label": "Temporary Registry",
            "criteria": ["Pending", "AI Limit Paused", "Unverified"],
            "total": len(entries),
            "page": page,
            "page_size": page_size,
            "statuses": list(TEMPORARY_STATUS_GROUP),
            "items": [item for _, item in entries[start : start + page_size]],
        }

    def list_quarantine(
        self,
        db: Session,
        *,
        principal: Principal,
        category: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        require_scope(principal, "tools:read")
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)
        category_filter = category.strip().lower() if category else None
        if category_filter and category_filter not in QUARANTINE_CATEGORIES:
            raise ValidationFailureError(
                f"Unknown quarantine category '{category}'. Allowed: {', '.join(QUARANTINE_CATEGORIES)}."
            )
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    or_(
                        ToolRegistryRecord.registry_scope == QUARANTINE_SCOPE,
                        ToolRegistryRecord.trust_status.in_(
                            [TrustStatus.QUARANTINED.value, TrustStatus.REVOKED.value]
                        ),
                    ),
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        entries: list[tuple[datetime, dict[str, Any]]] = []
        for tool in tools:
            row = self._latest_submission(db, tool.tenant_id, tool.id)
            entry_category = self._quarantine_category(row, tool)
            if category_filter and entry_category != category_filter:
                continue
            item = self._serialize_submission(row, tool)
            item["registry"] = QUARANTINE_SCOPE
            item["quarantine_category"] = entry_category
            item["status_label"] = entry_category.capitalize()
            stamp = (row.updated_at if row is not None else None) or tool.updated_at or tool.created_at
            entries.append((stamp, item))
        entries.sort(key=lambda pair: pair[0], reverse=True)
        start = (page - 1) * page_size
        return {
            "registry": QUARANTINE_SCOPE,
            "label": "Quarantine Registry",
            "criteria": ["Failed", "Suspicious", "Blocked"],
            "total": len(entries),
            "page": page,
            "page_size": page_size,
            "categories": list(QUARANTINE_CATEGORIES),
            "items": [item for _, item in entries[start : start + page_size]],
        }

    # ------------------------------------------------------------------ temporary flow
    def submit_to_temporary(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        status: str | None = None,
        reason: str = "",
        ai_provider_checkpoint: str | None = None,
        checkpoint_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:manage")
        tool = self._get_tool(db, principal, tool_id)
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            raise SecurityViolationError("Revoked tools cannot be submitted to the Temporary Registry.")
        if tool.source == ToolSource.BENCHMARK_METADATA.value or tool.is_benchmark:
            raise ValidationFailureError("Benchmark metadata records cannot be submitted to the registry.")
        if tool.lifecycle_status != "active":
            raise ValidationFailureError("Archived tools cannot be submitted to the registry.")
        if tool.registry_scope == PUBLIC_SCOPE and is_global_eligible(tool):
            raise ValidationFailureError("Tool is already published in the Global Registry.")

        status_value = status.strip().upper() if status and status.strip() else None
        security_failed = (
            tool.trust_status == TrustStatus.QUARANTINED.value
            or tool.security_status in GLOBAL_BLOCKED_SECURITY_STATUSES
        )
        if status_value is not None and status_value not in TEMPORARY_STATUS_GROUP and status_value not in QUARANTINE_STATUS_GROUP:
            raise ValidationFailureError(
                f"Unknown submission status '{status}'. Allowed temporary statuses: "
                f"{', '.join(TEMPORARY_STATUS_GROUP)}; quarantine statuses are routed to Quarantine."
            )
        if security_failed or (status_value is not None and status_value in QUARANTINE_STATUS_GROUP):
            category = "suspicious" if tool.security_status == "suspicious" else "failed"
            quarantine_status = (
                status_value if status_value in QUARANTINE_STATUS_GROUP else None
            )
            return self._quarantine(
                db,
                principal,
                tool,
                category=category,
                reason=reason or "Security failure detected during registry submission.",
                status=quarantine_status,
            )

        verified_ready = (
            tool.trust_status in GLOBAL_TRUST_STATUSES
            and tool.test_status in GLOBAL_TEST_STATUSES
            and tool.security_status not in GLOBAL_BLOCKED_SECURITY_STATUSES
        )
        if status_value is None:
            status_value = (
                TemporaryRegistryStatus.READY_FOR_PUBLICATION.value
                if verified_ready
                else TemporaryRegistryStatus.PENDING_VERIFICATION.value
            )
        if status_value == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value and not verified_ready:
            raise ValidationFailureError(
                "READY_FOR_PUBLICATION requires passed tests, VERIFIED/APPROVED trust, and a clean security status."
            )

        cp = dict(checkpoint_data or {})
        cp["previous_registry_scope"] = (
            tool.registry_scope if tool.registry_scope in PRIVATE_SCOPES else TEMPORARY_SCOPE
        )
        self._relocate(db, tool, TEMPORARY_SCOPE)
        tool.execution_status = "not_verified"
        row = self._upsert_submission(
            db,
            tool,
            status=status_value,
            checkpoint=cp,
            failure_reason=reason or None,
            ai_provider_checkpoint=ai_provider_checkpoint,
            resolved_at=None,
            resolution_note=None,
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="registry.temporary_submit",
            resource_type="tool",
            resource_id=tool.id,
            details={"status": status_value, "tool": f"{tool.namespace}.{tool.name}"},
        )
        db.flush()
        return self._serialize_submission(row, tool)

    def pause_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        reason: str = "AI provider limit reached",
        provider_checkpoint: str | None = None,
        provider_unavailable: bool = False,
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        row, tool = self._get_submission(db, principal, submission_id)
        if row.status not in TEMPORARY_STATUS_GROUP:
            raise ConflictError(f"Submission in status '{row.status}' cannot be paused.")
        if tool.registry_scope != TEMPORARY_SCOPE:
            self._relocate(db, tool, TEMPORARY_SCOPE)
        new_status = (
            TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value
            if provider_unavailable
            else TemporaryRegistryStatus.AI_LIMIT_PAUSED.value
        )
        row = self._upsert_submission(
            db,
            tool,
            status=new_status,
            failure_reason=reason or "AI provider limit reached",
            ai_provider_checkpoint=provider_checkpoint,
            resolved_at=None,
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="registry.submission_paused",
            resource_type="tool",
            resource_id=tool.id,
            details={"status": new_status, "reason": reason, "provider": provider_checkpoint},
        )
        db.flush()
        return self._serialize_submission(row, tool)

    def resume_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        row, tool = self._get_submission(db, principal, submission_id)
        if row.status not in PAUSED_STATUSES:
            raise ValidationFailureError(f"Submission in status '{row.status}' is not paused.")
        if tool.registry_scope != TEMPORARY_SCOPE:
            raise ValidationFailureError("Only tools in the Temporary Registry can resume verification.")
        row = self._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.PENDING_VERIFICATION.value,
            failure_reason=None,
            resolved_at=None,
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="registry.submission_resumed",
            resource_type="tool",
            resource_id=tool.id,
            details={"status": row.status, "tool": f"{tool.namespace}.{tool.name}"},
        )
        db.flush()
        return self._serialize_submission(row, tool)

    # ---------------------------------------------------- verification authority
    @staticmethod
    def _active_version_for_verification(db: Session, tool: ToolRegistryRecord) -> ToolVersion | None:
        return db.scalar(
            select(ToolVersion)
            .where(
                ToolVersion.tenant_id == tool.tenant_id,
                ToolVersion.tool_id == tool.id,
                ToolVersion.version == tool.version,
                ToolVersion.is_active.is_(True),
            )
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )

    @staticmethod
    def _canonical_json_hash(payload: Any) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _verification_policy_snapshot() -> dict[str, Any]:
        settings = get_settings()
        return {
            "policy": "registry-verification-v1",
            "required_stages": list(REQUIRED_VERIFICATION_STAGES),
            "allow_external_dependencies": bool(settings.tool_allow_external_dependencies),
            "max_dependencies": int(settings.tool_verification_max_dependencies),
            "require_approval_for_high_risk": bool(settings.tool_require_approval_for_high_risk),
        }

    def _verification_evidence_binding(
        self,
        db: Session,
        tool: ToolRegistryRecord,
        version: ToolVersion,
        source_code: str,
    ) -> dict[str, Any]:
        candidate = self._build_verification_candidate(db, tool, version, source_code)
        dependencies = list(candidate.get("dependencies") or [])
        policy = self._verification_policy_snapshot()
        settings = get_settings()
        try:
            from execution.sandbox.runner import resolve_sandbox_backend

            backend = resolve_sandbox_backend(settings)
            sandbox = {
                "backend": backend.name,
                "hardened": bool(backend.hardened),
                "isolation_class": backend.isolation_class,
            }
        except Exception:  # noqa: BLE001 - fail closed metadata when no backend is resolved
            sandbox = {
                "backend": (settings.sandbox_backend or "").strip().lower(),
                "hardened": False,
                "isolation_class": "unavailable",
            }
        return {
            "version": version.version,
            "source_code_hash": hashlib.sha256(source_code.encode("utf-8")).hexdigest(),
            "dependencies": dependencies,
            "dependencies_hash": self._canonical_json_hash(dependencies),
            "policy": policy,
            "policy_hash": self._canonical_json_hash(policy),
            "required_stages": list(REQUIRED_VERIFICATION_STAGES),
            "sandbox": sandbox,
        }

    @staticmethod
    def _manifest_integrity_hash(tool: ToolRegistryRecord, version: ToolVersion, source_code: str) -> str:
        """Recompute the manifest integrity hash used by portable tool storage imports."""
        from engines.tool_storage.common import content_hash, manifest_summary

        stored = dict(version.manifest or {})
        manifest = {
            "canonical_id": stored.get("canonical_id") or tool.canonical_id or f"{tool.namespace}.{tool.name}",
            "version": version.version,
            "namespace": stored.get("namespace") or tool.namespace,
            "name": stored.get("name") or tool.name,
            "description": stored.get("description") or tool.description,
            "category": stored.get("category") or tool.category,
            "input_schema": version.input_schema or tool.input_schema or {},
            "output_schema": version.output_schema or tool.output_schema or {},
            "dependencies": (
                version.dependencies if version.dependencies is not None else (stored.get("dependencies") or [])
            ),
            "source_code": source_code,
            "license_spdx": stored.get("license_spdx"),
            "source_repository": stored.get("source_repository") or tool.source_repository or "",
            "original_tool_id": stored.get("original_tool_id") or tool.original_tool_id or "",
        }
        return content_hash(manifest_summary(manifest))

    def _check_source_integrity(
        self, db: Session, tool: ToolRegistryRecord, version: ToolVersion | None
    ) -> tuple[bool, list[str], str, str]:
        errors: list[str] = []
        if version is None:
            return (
                False,
                [f"No active ToolVersion matches tool '{tool.id}' version '{tool.version}'."],
                "",
                "",
            )
        source_code = version.source_code if isinstance(version.source_code, str) else ""
        if not source_code.strip():
            return False, ["Active tool version has no source code to verify."], "", ""
        actual_hash = hashlib.sha256(source_code.encode("utf-8")).hexdigest()
        stored_code_hash = str(version.code_hash or "").strip().lower()
        stored_integrity_hash = str(version.integrity_hash or "").strip().lower()
        if not stored_code_hash:
            errors.append("Active tool version is missing its code hash.")
        elif stored_code_hash != actual_hash:
            errors.append("Active tool version source does not match its recorded code hash.")
        if not stored_integrity_hash:
            errors.append("Active tool version is missing its integrity hash.")
        else:
            manifest_hash_value = self._manifest_integrity_hash(tool, version, source_code)
            if stored_integrity_hash not in {actual_hash, manifest_hash_value}:
                errors.append("Active tool version source does not match its recorded integrity hash.")
        return not errors, errors, source_code, actual_hash

    @staticmethod
    def _build_verification_candidate(
        db: Session,
        tool: ToolRegistryRecord,
        version: ToolVersion,
        source_code: str,
    ) -> dict[str, Any]:
        stored = dict(version.manifest or {})
        provenance = db.scalar(
            select(ToolProvenance)
            .where(ToolProvenance.tool_id == tool.id)
            .order_by(ToolProvenance.created_at.desc())
            .limit(1)
        )
        dependencies: list[dict[str, Any]] = []
        seen_deps: set[tuple[str, str, str]] = set()

        def add_dependency(name: Any, spec: Any = "", dep_type: Any = "runtime") -> None:
            package_name = str(name or "").strip()
            if not package_name:
                return
            kind = str(dep_type or "runtime").strip().lower() or "runtime"
            if kind == "stdlib":
                # Factory records Python stdlib imports with dep_type='stdlib'; these are
                # local runtime builtins and must never trigger the external dependency policy.
                return
            key = (package_name, str(spec or ""), kind)
            if key in seen_deps:
                return
            seen_deps.add(key)
            dependencies.append(
                {"package_name": package_name, "version_spec": str(spec or "")[:80], "dep_type": kind}
            )

        for dep in db.scalars(select(ToolDependency).where(ToolDependency.tool_id == tool.id)):
            add_dependency(dep.package_name, dep.version_spec, dep.dep_type)
        for raw in list(version.dependencies or []) + list(stored.get("dependencies") or []):
            if isinstance(raw, str):
                add_dependency(raw)
            elif isinstance(raw, dict):
                add_dependency(
                    raw.get("package_name") or raw.get("name"),
                    raw.get("version_spec") or raw.get("version") or "",
                    raw.get("dep_type") or "runtime",
                )

        permissions = [
            {
                "permission": row.permission,
                "risk_level": row.risk_level,
                "required_autonomy": row.required_autonomy,
                "justification": row.justification,
            }
            for row in db.scalars(select(ToolPermission).where(ToolPermission.tool_id == tool.id))
        ] or list(stored.get("permissions") or [])

        license_spdx = (
            (provenance.license_spdx if provenance is not None else "")
            or stored.get("license_spdx")
            or "UNLICENSED"
        )
        compatibility = dict(tool.compatibility or {})
        return {
            "namespace": tool.namespace,
            "name": tool.name,
            "description": tool.description,
            "category": tool.category,
            "version": version.version,
            "source_code": source_code,
            "source_type": stored.get("source_type") or tool.source or "imported",
            "input_schema": version.input_schema or tool.input_schema or {"type": "object", "properties": {}},
            "output_schema": version.output_schema or tool.output_schema or {"type": "object"},
            "dependencies": dependencies,
            "permissions": permissions,
            "license_spdx": license_spdx,
            "canonical_id": tool.canonical_id or f"{tool.namespace}.{tool.name}",
            "tags": list(tool.tags or []),
            "source_repository": tool.source_repository or stored.get("source_repository") or "",
            "source_mcp_server": tool.source_mcp_server or stored.get("source_mcp_server") or "",
            "original_tool_id": tool.original_tool_id or stored.get("original_tool_id") or "",
            "runtime_requirements": tool.runtime_requirements or stored.get("runtime_requirements") or {},
            "origin_ref": compatibility.get("origin_ref") or "",
            "source_revision": version.source_revision or stored.get("source_revision") or "",
        }

    @staticmethod
    def _classify_verification(run: VerificationRun) -> str:
        """Map an independent verification run to a registry outcome category."""
        security = run.security_summary or {}
        markers = list(security.get("suspicious_markers") or [])
        blocking = int(security.get("blocking_findings") or 0)
        secret = bool(security.get("secret_detected"))
        static_ok = bool(security.get("static_analysis_passed"))
        dependency_ok = bool(security.get("dependency_policy_ok"))
        static_findings: list[Any] = []
        for stage in run.stages or []:
            if stage.get("stage") == "static_security":
                analysis = (stage.get("details") or {}).get("static_analysis") or {}
                static_findings = list(analysis.get("findings") or [])
                break
        if secret or blocking > 0 or not static_ok or not dependency_ok:
            return "blocked"
        if markers or static_findings:
            return "suspicious"
        if run.passed:
            return "passed"
        return "failed"

    @staticmethod
    def _persist_verification_evidence(
        db: Session,
        *,
        principal: Principal,
        tool: ToolRegistryRecord,
        run: VerificationRun,
        suite_name: str,
        extra_details: dict[str, Any] | None = None,
    ) -> ToolTest:
        """Attach a VerificationRun's evidence to the stored tool (tests + evaluation)."""
        report = run.report or {}
        case_results = list(report.get("case_results") or [])
        passed_cases = sum(1 for case in case_results if case.get("ok"))
        failed_cases = sum(1 for case in case_results if not case.get("ok"))
        run.tool_id = tool.id
        for finding in db.scalars(select(SecurityFinding).where(SecurityFinding.verification_run_id == run.id)):
            finding.tool_id = tool.id
        suite = (suite_name or "independent_verification")[:120]
        test_row = ToolTest(
            tenant_id=tool.tenant_id,
            tool_id=tool.id,
            version=tool.version,
            test_suite=suite,
            status="passed" if run.passed else "failed",
            passed_count=passed_cases,
            failed_count=failed_cases,
            duration_ms=float((run.latency or {}).get("avg_ms", 0.0) or 0.0),
            details={
                "verification_run_id": run.id,
                "independent": True,
                "reported_tests_ignored": True,
                "cases": case_results,
                "failure_reasons": list(report.get("failure_reasons") or []),
                "risk_level": run.risk_level,
                **(extra_details or {}),
            },
        )
        db.add(test_row)
        db.add(
            EvaluationRun(
                tenant_id=tool.tenant_id,
                target_type="tool",
                target_id=tool.id,
                suite_name=suite,
                status="passed" if run.passed else "failed",
                score=float(run.score or 0.0),
                metrics={
                    "verification_score": run.score,
                    "passed_cases": passed_cases,
                    "failed_cases": failed_cases,
                    **{
                        key: value
                        for key, value in (run.latency or {}).items()
                        if key in {"p50_ms", "p95_ms", "peak_memory_mb"}
                    },
                },
                comparison={"verification_run_id": run.id, "risk_level": run.risk_level},
            )
        )
        db.flush()
        return test_row

    def _persist_integrity_failure(
        self,
        db: Session,
        *,
        principal: Principal,
        tool: ToolRegistryRecord,
        version: ToolVersion | None,
        submission_id: str,
        source_hash: str,
        errors: list[str],
        suite_name: str,
    ) -> VerificationRun:
        now = utc_now()
        message = "; ".join(errors) or "Tool source integrity validation failed."
        run = VerificationRun(
            tenant_id=tool.tenant_id,
            subject_type="tool_registry",
            subject_id=submission_id[:80],
            tool_id=tool.id,
            status="failed",
            passed=False,
            eligible_for_registration=False,
            approval_required=False,
            risk_level="high",
            score=0.0,
            stages=[
                {
                    "stage": "source_integrity",
                    "status": "failed",
                    "duration_ms": 0.0,
                    "details": {
                        "errors": list(errors),
                        "tool_version": version.version if version is not None else None,
                    },
                }
            ],
            security_summary={
                "passed": False,
                "blocking_findings": 1,
                "findings_total": 1,
                "findings_by_severity": {"critical": 1, "high": 0, "medium": 0, "low": 0},
                "static_analysis_passed": False,
                "secret_detected": False,
                "suspicious_markers": [],
                "dependency_policy_ok": True,
                "sandbox_mode": "not_executed",
                "risk_level": "high",
                "approval_required": False,
            },
            latency={},
            candidate_manifest={
                "namespace": tool.namespace,
                "name": tool.name,
                "version": tool.version,
                "source_type": tool.source,
                "has_source": bool(source_hash),
            },
            source_code_hash=source_hash,
            report={
                "manifest_validation": {"errors": list(errors), "warnings": [], "test_errors": []},
                "cases_spec": [],
                "case_results": [],
                "probe_outputs": [],
                "failure_reasons": list(errors),
                "sandbox_executed": False,
                "decisions": {
                    "passed": False,
                    "eligible_for_registration": False,
                    "approval_required": False,
                    "risk_level": "high",
                },
            },
            created_by=principal.actor_id,
            started_at=now,
            finished_at=now,
        )
        db.add(run)
        db.flush()
        db.add(
            SecurityFinding(
                tenant_id=tool.tenant_id,
                verification_run_id=run.id,
                tool_id=tool.id,
                severity="critical",
                category="integrity",
                rule="source_integrity_failed",
                message=message[:2000],
                blocking=True,
                details={
                    "errors": list(errors),
                    "tool_version": version.version if version is not None else None,
                },
            )
        )
        db.flush()
        self._persist_verification_evidence(
            db,
            principal=principal,
            tool=tool,
            run=run,
            suite_name=suite_name,
            extra_details={"integrity_failed": True, "registry_outcome": "blocked"},
        )
        return run

    def record_verification(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        test_cases: list[dict[str, Any]],
        suite_name: str = "independent_verification",
    ) -> dict[str, Any]:
        """Run server-authoritative independent verification for a Temporary submission.

        Client-supplied pass/fail/suspicion claims are never accepted. The server loads
        the active stored ToolVersion, verifies source integrity hashes, runs the
        independent manifest/static/secret/dependency/sandbox pipeline with the
        supplied test cases, persists evidence rows, and applies the outcome.
        """
        require_scope(principal, "tools:test")
        row, tool = self._get_submission(db, principal, submission_id)
        if tool.is_revoked:
            raise SecurityViolationError("Revoked tools cannot be verified.")
        if tool.registry_scope == QUARANTINE_SCOPE or tool.trust_status == TrustStatus.QUARANTINED.value:
            raise ValidationFailureError(
                "Quarantined tools must be released to the Temporary Registry before re-verification."
            )
        if tool.registry_scope != TEMPORARY_SCOPE:
            raise ValidationFailureError("Verification outcomes apply only to Temporary Registry submissions.")
        if row.status not in TEMPORARY_STATUS_GROUP:
            raise ConflictError(f"Submission in status '{row.status}' cannot receive a verification outcome.")

        active_version = self._active_version_for_verification(db, tool)
        integrity_ok, integrity_errors, source_code, source_hash = self._check_source_integrity(
            db, tool, active_version
        )
        if not integrity_ok:
            self._persist_integrity_failure(
                db,
                principal=principal,
                tool=tool,
                version=active_version,
                submission_id=submission_id,
                source_hash=source_hash,
                errors=integrity_errors,
                suite_name=suite_name,
            )
            reason = "; ".join(integrity_errors) or "Tool source integrity validation failed."
            return self._quarantine(
                db,
                principal,
                tool,
                category="blocked",
                reason=reason,
                status=TemporaryRegistryStatus.SECURITY_FAILED.value,
                score=0.0,
                stages_completed=0,
                stages_total=1,
                checkpoint={
                    "last_verification": {
                        "passed": False,
                        "outcome": "blocked",
                        "reason": reason,
                        "integrity_errors": list(integrity_errors),
                    }
                },
            )

        assert active_version is not None  # narrowed by integrity check
        candidate = self._build_verification_candidate(db, tool, active_version, source_code)
        evidence_binding = self._verification_evidence_binding(db, tool, active_version, source_code)

        # Local import avoids a module import cycle with registry.service.
        from engines.tool_intelligence.verification import CandidateVerifier

        verifier = CandidateVerifier()
        run = verifier.verify_candidate(
            db,
            principal=principal,
            candidate=candidate,
            test_cases=test_cases,
            subject_type="tool_registry",
            subject_id=submission_id,
            suite_name=suite_name,
            register=False,
            persist=True,
        )

        outcome = self._classify_verification(run)
        run.report = {**(run.report or {}), "evidence_binding": evidence_binding}
        run.candidate_manifest = {**(run.candidate_manifest or {}), "evidence_binding": evidence_binding}
        stages = list(run.stages or [])
        stages_total = max(1, len(stages))
        stages_completed = sum(1 for stage in stages if stage.get("status") == "passed")
        report = run.report or {}
        failure_reasons = list(report.get("failure_reasons") or [])
        last_verification = {
            "verification_run_id": run.id,
            "passed": outcome == "passed",
            "outcome": outcome,
            "score": run.score,
            "risk_level": run.risk_level,
            "failure_reasons": failure_reasons,
            "sandbox_mode": (run.security_summary or {}).get("sandbox_mode"),
            "suite_name": suite_name,
        }
        self._persist_verification_evidence(
            db,
            principal=principal,
            tool=tool,
            run=run,
            suite_name=suite_name,
            extra_details={"registry_outcome": outcome, "evidence_binding": evidence_binding},
        )

        if outcome == "passed":
            if tool.security_status in GLOBAL_BLOCKED_SECURITY_STATUSES:
                raise ValidationFailureError(
                    "A tool with a failed or quarantined security status cannot pass registry verification."
                )
            if tool.test_status != "passed":
                tool.test_status = "passed"
            if tool.trust_status not in GLOBAL_TRUST_STATUSES:
                tool.trust_status = TrustStatus.VERIFIED.value
            tool.security_status = "verified"
            row = self._upsert_submission(
                db,
                tool,
                status=TemporaryRegistryStatus.READY_FOR_PUBLICATION.value,
                checkpoint={"last_verification": last_verification},
                failure_reason=None,
                score=run.score,
                stages_completed=stages_completed,
                stages_total=stages_total,
                resolved_at=None,
            )
            record_audit(
                db,
                tenant_id=tool.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="registry.verification_passed",
                resource_type="tool",
                resource_id=tool.id,
                details={
                    "status": row.status,
                    "verification_run_id": run.id,
                    "score": run.score,
                    "risk_level": run.risk_level,
                    "suite_name": suite_name,
                    "tool": f"{tool.namespace}.{tool.name}",
                },
            )
            db.flush()
            return self._serialize_submission(row, tool)

        tool.test_status = "failed"
        reason = "; ".join(failure_reasons[:5]) or "Independent verification failed."
        if outcome == "blocked":
            category = "blocked"
            status = TemporaryRegistryStatus.SECURITY_FAILED.value
        elif outcome == "suspicious":
            category = "suspicious"
            status = TemporaryRegistryStatus.SECURITY_FAILED.value
        else:
            category = "failed"
            status = TemporaryRegistryStatus.VERIFICATION_FAILED.value
        return self._quarantine(
            db,
            principal,
            tool,
            category=category,
            reason=reason,
            status=status,
            score=run.score,
            stages_completed=stages_completed,
            stages_total=stages_total,
            checkpoint={"last_verification": last_verification},
        )

    def _assert_verification_evidence(self, db: Session, tool: ToolRegistryRecord) -> None:
        """Require fresh server-generated verification evidence bound to the active tool state."""
        active_version = self._active_version_for_verification(db, tool)
        integrity_ok, integrity_errors, source_code, source_hash = self._check_source_integrity(
            db, tool, active_version
        )
        if not integrity_ok or active_version is None:
            detail = "; ".join(integrity_errors) or "active tool version is not verifiable"
            raise ValidationFailureError(
                "Global publication blocked: active tool source no longer matches the verified source. "
                + detail
            )

        current_binding = self._verification_evidence_binding(db, tool, active_version, source_code)
        tests = list(
            db.scalars(
                select(ToolTest)
                .where(
                    ToolTest.tenant_id == tool.tenant_id,
                    ToolTest.tool_id == tool.id,
                    ToolTest.version == tool.version,
                    ToolTest.status == "passed",
                )
                .order_by(ToolTest.created_at.desc())
            )
        )
        if not tests:
            raise ValidationFailureError(
                "Global publication blocked: no passed server-generated verification evidence exists "
                "for the active tool version."
            )

        def _blocked(reason: str) -> ValidationFailureError:
            return ValidationFailureError(
                "Global publication blocked: genuine, current server verification evidence is required ("
                + reason
                + ")."
            )

        for test_row in tests:
            details = dict(test_row.details or {})
            run_id = details.get("verification_run_id")
            binding = details.get("evidence_binding")
            if not run_id or not isinstance(binding, dict):
                # Factory smoke-test rows are not server verification evidence.
                continue
            run = db.get(VerificationRun, str(run_id))
            if run is None or run.tool_id != tool.id or run.tenant_id != tool.tenant_id:
                raise _blocked("verification run is missing or belongs to another tool")
            if not run.passed or run.status != "passed" or not run.eligible_for_registration:
                raise _blocked("verification run did not pass")
            if run.source_code_hash != source_hash:
                raise _blocked("verification evidence source hash is stale")
            if binding.get("version") != tool.version or binding.get("source_code_hash") != source_hash:
                raise _blocked("verification evidence binding does not match the active version/source")
            if binding.get("dependencies_hash") != current_binding["dependencies_hash"]:
                raise _blocked("tool dependencies changed after verification")
            if binding.get("policy_hash") != current_binding["policy_hash"]:
                raise _blocked("verification policy changed after verification")
            stages = {
                str(stage.get("stage")): stage.get("status")
                for stage in (run.stages or [])
                if isinstance(stage, dict)
            }
            missing_stages = [
                stage for stage in REQUIRED_VERIFICATION_STAGES if stages.get(stage) != "passed"
            ]
            if missing_stages:
                raise _blocked("required verification stages not passed: " + ", ".join(missing_stages))
            security = run.security_summary or {}
            if (
                int(security.get("blocking_findings") or 0) > 0
                or bool(security.get("secret_detected"))
                or bool(security.get("suspicious_markers"))
                or not bool(security.get("static_analysis_passed"))
                or not bool(security.get("dependency_policy_ok"))
            ):
                raise _blocked("verification security summary is not clean")
            blocking_findings = list(
                db.scalars(
                    select(SecurityFinding).where(
                        SecurityFinding.verification_run_id == run.id,
                        SecurityFinding.blocking.is_(True),
                    )
                )
            )
            if blocking_findings:
                raise _blocked("blocking security findings exist for the verification run")
            settings = get_settings()
            if settings.is_production:
                sandbox = binding.get("sandbox") if isinstance(binding.get("sandbox"), dict) else {}
                try:
                    from execution.sandbox.runner import resolve_sandbox_backend

                    backend = resolve_sandbox_backend(settings)
                except SecurityViolationError as exc:
                    raise ValidationFailureError(
                        "Global publication blocked in production: " + exc.message
                    ) from exc
                if not backend.hardened or not sandbox.get("hardened") or sandbox.get("backend") != backend.name:
                    raise _blocked("production publication requires hardened sandbox verification evidence")
            return

        raise _blocked("verification evidence is missing its server binding")

    def publish_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        note: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        row, tool = self._get_submission(db, principal, submission_id)
        if tool.registry_scope == PUBLIC_SCOPE and is_global_eligible(tool):
            raise ConflictError("Tool is already published in the Global Registry.")
        if row.status == TemporaryRegistryStatus.APPROVED.value:
            raise ConflictError("Submission is already approved and published.")
        if row.status != TemporaryRegistryStatus.READY_FOR_PUBLICATION.value:
            raise ValidationFailureError(
                "Only submissions with status READY_FOR_PUBLICATION can be published to the Global Registry. "
                "Complete and pass registry verification first."
            )
        if tool.registry_scope != TEMPORARY_SCOPE:
            raise ValidationFailureError("Tool is not in the Temporary Registry.")
        self._assert_global_gates(tool)
        return self._publish(db, principal, tool, row, note=note)

    def reject_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        reason: str = "Rejected during review.",
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        row, tool = self._get_submission(db, principal, submission_id)
        if row.status not in TEMPORARY_STATUS_GROUP:
            raise ConflictError(f"Submission in status '{row.status}' cannot be rejected.")
        return self._quarantine(
            db,
            principal,
            tool,
            category="blocked",
            reason=reason or "Rejected during review.",
            status=TemporaryRegistryStatus.REJECTED.value,
        )

    def _assert_global_gates(self, tool: ToolRegistryRecord) -> None:
        failures: list[str] = []
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            failures.append("tool is revoked")
        if tool.registry_scope == QUARANTINE_SCOPE or tool.trust_status == TrustStatus.QUARANTINED.value:
            failures.append("tool is quarantined")
        if tool.lifecycle_status != "active":
            failures.append("tool is not active")
        if tool.is_benchmark or tool.source == ToolSource.BENCHMARK_METADATA.value:
            failures.append("benchmark metadata is not publishable")
        if tool.trust_status not in GLOBAL_TRUST_STATUSES:
            failures.append(f"trust status is {tool.trust_status} (requires VERIFIED or APPROVED)")
        if tool.test_status not in GLOBAL_TEST_STATUSES:
            failures.append(f"test status is {tool.test_status} (requires passed or approved)")
        if tool.security_status in GLOBAL_BLOCKED_SECURITY_STATUSES:
            failures.append(f"security status is {tool.security_status}")
        if failures:
            raise ValidationFailureError(
                "Tool does not meet the Global Registry requirements (Verified • Approved • Publicly Available): "
                + "; ".join(failures)
                + "."
            )

    def _publish(
        self,
        db: Session,
        principal: Principal,
        tool: ToolRegistryRecord,
        row: TemporaryRegistry,
        *,
        note: str = "",
    ) -> dict[str, Any]:
        self._assert_verification_evidence(db, tool)
        self._relocate(db, tool, PUBLIC_SCOPE)
        tool.trust_status = TrustStatus.APPROVED.value
        if tool.security_status not in {"verified", "reviewed"}:
            tool.security_status = "verified"
        tool.execution_status = "enabled"
        row = self._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.APPROVED.value,
            checkpoint={
                "published_version": tool.version,
                "published_at": utc_now().isoformat(),
            },
            failure_reason=None,
            resolved_at=utc_now(),
            resolution_note=note or "Published to the Global Registry after verification and approval.",
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="registry.publish_global",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "tool": f"{tool.namespace}.{tool.name}",
                "version": tool.version,
                "note": note,
            },
        )
        db.flush()
        return self._serialize_submission(row, tool)

    # ------------------------------------------------------------------ quarantine flow
    def quarantine(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        category: str = "failed",
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        tool = self._get_tool(db, principal, tool_id)
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            raise SecurityViolationError("Revoked tools are already blocked and cannot be quarantined again.")
        if tool.registry_scope == QUARANTINE_SCOPE and tool.trust_status == TrustStatus.QUARANTINED.value:
            raise ConflictError("Tool is already in the Quarantine Registry.")
        return self._quarantine(
            db,
            principal,
            tool,
            category=category.strip().lower(),
            reason=reason or "Manual quarantine by administrator.",
        )

    def release(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        note: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _APPROVER_ROLES)
        tool = self._get_tool(db, principal, tool_id)
        return self._release_tool(db, principal, tool, note=note)

    # ------------------------------------------------------------------ flow integrations
    def prepare_promotion(
        self, db: Session, *, principal: Principal, tool: ToolRegistryRecord
    ) -> TemporaryRegistry:
        """Move a verified, fully tested tool into Temporary as READY_FOR_PUBLICATION."""
        if tool.trust_status not in GLOBAL_TRUST_STATUSES:
            raise ValidationFailureError("Only VERIFIED or APPROVED tools can be submitted for global publication.")
        if tool.test_status not in GLOBAL_TEST_STATUSES:
            raise ValidationFailureError("Only tools with passed tests can be submitted for global publication.")
        if tool.security_status in GLOBAL_BLOCKED_SECURITY_STATUSES:
            raise ValidationFailureError("Tools with a failed security status cannot be submitted for global publication.")
        if tool.is_revoked or tool.lifecycle_status != "active":
            raise ValidationFailureError("Revoked or inactive tools cannot be submitted for global publication.")
        if tool.registry_scope == PUBLIC_SCOPE and is_global_eligible(tool):
            raise ValidationFailureError("Tool is already published in the Global Registry.")
        cp = {"previous_registry_scope": tool.registry_scope if tool.registry_scope in PRIVATE_SCOPES else TEMPORARY_SCOPE}
        self._relocate(db, tool, TEMPORARY_SCOPE)
        tool.execution_status = "not_verified"
        row = self._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.READY_FOR_PUBLICATION.value,
            checkpoint=cp,
            failure_reason=None,
            resolved_at=None,
            resolution_note=None,
        )
        record_audit(
            db,
            tenant_id=tool.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="registry.temporary_submit",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "status": row.status,
                "tool": f"{tool.namespace}.{tool.name}",
                "source": "global_promotion_request",
            },
        )
        db.flush()
        return row

    def publish_after_approval(
        self,
        db: Session,
        *,
        principal: Principal,
        tool: ToolRegistryRecord,
        note: str = "",
    ) -> dict[str, Any]:
        """Publish a Temporary submission after an approval decision; hard gates still apply."""
        if tool.registry_scope == PUBLIC_SCOPE and is_global_eligible(tool):
            row = self._latest_submission(db, tool.tenant_id, tool.id)
            if row is not None:
                return self._serialize_submission(row, tool)
            return self._serialize_global(tool)
        if tool.registry_scope != TEMPORARY_SCOPE:
            raise ValidationFailureError("Tool is not in the Temporary Registry and cannot be published.")
        row = self._latest_submission(db, tool.tenant_id, tool.id)
        if row is None or row.status != TemporaryRegistryStatus.READY_FOR_PUBLICATION.value:
            raise ValidationFailureError(
                "Tool must be READY_FOR_PUBLICATION in the Temporary Registry (verified with passed tests) "
                "before it can be approved for the Global Registry."
            )
        self._assert_global_gates(tool)
        if tool.test_status != "passed":
            raise ValidationFailureError("Tool must pass all mandatory tests before global publication.")
        return self._publish(db, principal, tool, row, note=note)

    def reject_after_approval(
        self,
        db: Session,
        *,
        principal: Principal,
        tool: ToolRegistryRecord,
        note: str = "",
    ) -> dict[str, Any] | None:
        """Route a rejected Global promotion request to the Quarantine Registry as Blocked."""
        if tool.registry_scope != TEMPORARY_SCOPE:
            return None
        row = self._latest_submission(db, tool.tenant_id, tool.id)
        if row is None or row.status not in TEMPORARY_STATUS_GROUP:
            return None
        return self._quarantine(
            db,
            principal,
            tool,
            category="blocked",
            reason=note or "Global promotion request rejected.",
            status=TemporaryRegistryStatus.REJECTED.value,
        )

    def on_new_version(self, db: Session, tool: ToolRegistryRecord) -> TemporaryRegistry:
        """A new version of a published tool must be re-verified in the Temporary Registry."""
        cp = {"previous_registry_scope": TEMPORARY_SCOPE, "new_version": tool.version}
        self._relocate(db, tool, TEMPORARY_SCOPE)
        tool.execution_status = "not_verified"
        return self._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.PENDING_VERIFICATION.value,
            checkpoint=cp,
            failure_reason="New version requires full verification before Global publication.",
            resolved_at=None,
            resolution_note=None,
        )

    def quarantine_after_lifecycle(
        self,
        db: Session,
        *,
        principal: Principal,
        tool: ToolRegistryRecord,
        note: str = "",
    ) -> None:
        self._quarantine(
            db,
            principal,
            tool,
            category="failed",
            reason=note or "Quarantined via trust lifecycle transition.",
        )

    def sync_revoked(
        self,
        db: Session,
        *,
        tool: ToolRegistryRecord,
        reason: str = "",
    ) -> None:
        """Revoked tools leave the Global/Temporary registries and appear as Blocked in Quarantine."""
        row = self._latest_submission(db, tool.tenant_id, tool.id)
        cp = dict((row.checkpoint_data if row is not None else None) or {})
        if tool.registry_scope in PRIVATE_SCOPES or tool.registry_scope == PUBLIC_SCOPE:
            cp["previous_registry_scope"] = tool.registry_scope
        elif "previous_registry_scope" not in cp:
            cp["previous_registry_scope"] = TEMPORARY_SCOPE
        cp["quarantine_category"] = "blocked"
        self._relocate(db, tool, QUARANTINE_SCOPE)
        tool.security_status = "quarantined"
        tool.execution_status = "disabled"
        self._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.REJECTED.value,
            checkpoint=cp,
            failure_reason=reason or "Tool revoked.",
            resolved_at=None,
            resolution_note=None,
        )
        db.flush()

    def release_after_lifecycle(
        self,
        db: Session,
        *,
        principal: Principal,
        tool: ToolRegistryRecord,
        note: str = "",
    ) -> dict[str, Any]:
        return self._release_tool(db, principal, tool, note=note)

    # ------------------------------------------------------------------ internal lookup
    def _get_submission(
        self, db: Session, principal: Principal, submission_id: str
    ) -> tuple[TemporaryRegistry, ToolRegistryRecord]:
        row = db.get(TemporaryRegistry, submission_id)
        if row is None or row.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Registry submission '{submission_id}' not found.")
        if row.subject_type != "tool" or not row.tool_id:
            raise ValidationFailureError("Registry submission is not a tool submission.")
        tool = db.get(ToolRegistryRecord, row.tool_id)
        if tool is None:
            raise NotFoundError(f"Tool for registry submission '{submission_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        return row, tool
