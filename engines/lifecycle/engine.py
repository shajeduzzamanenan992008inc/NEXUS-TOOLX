"""Engine #28 — Tool Lifecycle Engine.

Strictly enforces the trust lifecycle state machine:
UNTRUSTED -> ANALYZED -> TESTED -> VERIFIED -> APPROVED
with lateral transitions to QUARANTINED or REVOKED.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.errors import NotFoundError, ValidationFailureError
from core.types import Principal, TrustStatus, UserRole
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_tenant_match
from storage.models import ToolRegistryRecord

ALLOWED_TRANSITIONS: dict[TrustStatus, set[TrustStatus]] = {
    TrustStatus.UNTRUSTED: {TrustStatus.ANALYZED, TrustStatus.QUARANTINED, TrustStatus.REVOKED},
    TrustStatus.ANALYZED: {TrustStatus.TESTED, TrustStatus.QUARANTINED, TrustStatus.REVOKED},
    TrustStatus.TESTED: {TrustStatus.VERIFIED, TrustStatus.QUARANTINED, TrustStatus.REVOKED},
    TrustStatus.VERIFIED: {TrustStatus.APPROVED, TrustStatus.QUARANTINED, TrustStatus.REVOKED},
    TrustStatus.APPROVED: {TrustStatus.QUARANTINED, TrustStatus.REVOKED},
    TrustStatus.QUARANTINED: {TrustStatus.ANALYZED, TrustStatus.REVOKED},
    TrustStatus.REVOKED: set(),
}


class ToolLifecycleEngine:
    """Enforces audited trust state transitions for all tools."""

    def transition(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        target_status: TrustStatus,
        note: str = "",
    ) -> ToolRegistryRecord:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)

        current = TrustStatus(tool.trust_status)
        if target_status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ValidationFailureError(
                f"Invalid trust lifecycle transition: {current.value} -> {target_status.value}."
            )
        if target_status == TrustStatus.APPROVED and tool.test_status != "passed":
            raise ValidationFailureError("Tool cannot transition to APPROVED without passing tests.")

        tool.trust_status = target_status.value
        if target_status == TrustStatus.REVOKED:
            tool.is_revoked = True
        if target_status == TrustStatus.APPROVED:
            tool.security_status = "verified"
        elif target_status == TrustStatus.QUARANTINED:
            tool.security_status = "quarantined"

        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.lifecycle_transition",
            resource_type="tool",
            resource_id=tool.id,
            details={"from": current.value, "to": target_status.value, "note": note},
        )
        db.flush()
        return tool
