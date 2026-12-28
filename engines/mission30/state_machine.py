"""Backend-enforced registry state machine and append-only transition ledger.

All Mission 30 movement between Global, Temporary, Quarantine and private scope
goes through this service, which validates the current persisted state before
delegating the actual mutation to ``RegistryStructureService`` and records the
transition with actor/evidence. No client-supplied state override is accepted.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import Principal, TemporaryRegistryStatus, TrustStatus, UserRole
from engines.mission30.common import iso
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from registry.registries import (
    PAUSED_STATUSES,
    PRIVATE_SCOPES,
    PUBLIC_SCOPE,
    QUARANTINE_SCOPE,
    TEMPORARY_SCOPE,
    TEMPORARY_STATUS_GROUP,
    RegistryStructureService,
    registry_of,
)
from storage.models import Mission30RegistryTransition, TemporaryRegistry, ToolRegistryRecord

# Explicit sets keep mutation guards readable and deterministic.
SUBMIT_TO_TEMPORARY_STATES = {("private", "UNREGISTERED")} | {
    ("temporary", s) for s in TEMPORARY_STATUS_GROUP
}
START_VERIFICATION_STATES = {
    ("temporary", s)
    for s in (
        TemporaryRegistryStatus.PENDING_VERIFICATION.value,
        TemporaryRegistryStatus.AI_LIMIT_PAUSED.value,
        TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value,
        TemporaryRegistryStatus.TESTING_IN_PROGRESS.value,
        TemporaryRegistryStatus.VERIFICATION_BLOCKED.value,
    )
}
RECORD_VERIFICATION_STATES = {("temporary", s) for s in TEMPORARY_STATUS_GROUP}
PAUSE_STATES = {("temporary", s) for s in TEMPORARY_STATUS_GROUP}
RESUME_STATES = {("temporary", s) for s in PAUSED_STATUSES}
PUBLISH_STATES = {("temporary", TemporaryRegistryStatus.READY_FOR_PUBLICATION.value)}
REJECT_STATES = {("temporary", s) for s in TEMPORARY_STATUS_GROUP}
QUARANTINE_STATES = (
    {("private", "UNREGISTERED"), ("private", "")}
    | {("temporary", s) for s in TEMPORARY_STATUS_GROUP}
    | {("global", s) for s in ("APPROVED", "PUBLISHED", "")}
)
RELEASE_STATES = {("quarantine", s) for s in (
    TemporaryRegistryStatus.SECURITY_FAILED.value,
    TemporaryRegistryStatus.VERIFICATION_FAILED.value,
    TemporaryRegistryStatus.REJECTED.value,
)}

ALLOWED_ACTIONS = {
    "submit_to_temporary": SUBMIT_TO_TEMPORARY_STATES,
    "start_verification": START_VERIFICATION_STATES,
    "record_verification": RECORD_VERIFICATION_STATES,
    "pause_submission": PAUSE_STATES,
    "resume_submission": RESUME_STATES,
    "publish_submission": PUBLISH_STATES,
    "reject_submission": REJECT_STATES,
    "quarantine": QUARANTINE_STATES,
    "release_quarantine": RELEASE_STATES,
}


class RegistryStateMachineService:
    def __init__(self, registry: RegistryStructureService | None = None) -> None:
        self.registry = registry or RegistryStructureService()

    # ----------------------------------------------------------------- state
    @staticmethod
    def latest_submission(db: Session, tool: ToolRegistryRecord) -> TemporaryRegistry | None:
        return db.scalar(
            select(TemporaryRegistry)
            .where(
                TemporaryRegistry.tenant_id == tool.tenant_id,
                TemporaryRegistry.subject_type == "tool",
                TemporaryRegistry.subject_id == tool.id,
            )
            .order_by(TemporaryRegistry.created_at.desc())
            .limit(1)
        )

    @classmethod
    def snapshot(cls, db: Session, tool: ToolRegistryRecord) -> dict[str, str]:
        registry = registry_of(tool)
        row = cls.latest_submission(db, tool)
        if registry == "private":
            # Private tools are outside the three registries even if an earlier
            # TemporaryRegistry row exists (e.g. after Quarantine release).
            status = "UNREGISTERED"
        elif row is not None:
            status = row.status
        elif registry == PUBLIC_SCOPE:
            status = TemporaryRegistryStatus.APPROVED.value
        elif registry == QUARANTINE_SCOPE:
            status = TemporaryRegistryStatus.REJECTED.value
        else:
            status = TemporaryRegistryStatus.PENDING_VERIFICATION.value
        return {"registry": registry, "scope": tool.registry_scope, "status": status}

    @classmethod
    def assert_transition(cls, db: Session, tool: ToolRegistryRecord, action: str) -> None:
        if action not in ALLOWED_ACTIONS:
            raise ValidationFailureError(f"Unknown registry state machine action '{action}'.")
        state = cls.snapshot(db, tool)
        key = (state["registry"], state["status"])
        if key not in ALLOWED_ACTIONS[action]:
            raise ConflictError(
                f"Registry transition '{action}' is not allowed from "
                f"registry={state['registry']} status={state['status']}."
            )

    def _record(
        self,
        db: Session,
        *,
        tool: ToolRegistryRecord,
        action: str,
        before: dict[str, str],
        principal: Principal,
        reason: str = "",
        evidence: dict[str, Any] | None = None,
        job_id: str | None = None,
    ) -> Mission30RegistryTransition:
        after = self.snapshot(db, tool)
        row = Mission30RegistryTransition(
            tenant_id=tool.tenant_id,
            tool_id=tool.id,
            job_id=job_id,
            action=action,
            from_scope=before["scope"],
            to_scope=after["scope"],
            from_status=before["status"],
            to_status=after["status"],
            actor_id=principal.actor_id,
            reason=reason or "",
            evidence={
                "from_registry": before["registry"],
                "to_registry": after["registry"],
                **(evidence or {}),
            },
        )
        db.add(row)
        db.flush()
        return row

    def _get_tool(self, db: Session, principal: Principal, tool_id: str) -> ToolRegistryRecord:
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        return tool

    # -------------------------------------------------------------- mutations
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
        job_id: str | None = None,
    ) -> dict[str, Any]:
        tool = self._get_tool(db, principal, tool_id)
        self.assert_transition(db, tool, "submit_to_temporary")
        before = self.snapshot(db, tool)
        result = self.registry.submit_to_temporary(
            db,
            principal=principal,
            tool_id=tool_id,
            status=status,
            reason=reason,
            ai_provider_checkpoint=ai_provider_checkpoint,
            checkpoint_data=checkpoint_data,
        )
        self._record(
            db,
            tool=tool,
            action="submit_to_temporary",
            before=before,
            principal=principal,
            reason=reason,
            evidence={"status": result.get("status"), "submission_id": result.get("submission_id")},
            job_id=job_id,
        )
        return result

    def mark_testing(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        submission_id: str,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:test")
        tool = self._get_tool(db, principal, tool_id)
        self.assert_transition(db, tool, "start_verification")
        before = self.snapshot(db, tool)
        row = self.registry._upsert_submission(
            db,
            tool,
            status=TemporaryRegistryStatus.TESTING_IN_PROGRESS.value,
            failure_reason=None,
            resolved_at=None,
        )
        self._record(
            db,
            tool=tool,
            action="start_verification",
            before=before,
            principal=principal,
            reason="Independent verification started.",
            evidence={"submission_id": submission_id, "verification_status": row.status},
            job_id=job_id,
        )
        return self.registry._serialize_submission(row, tool)

    def record_verification(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        test_cases: list[dict[str, Any]],
        suite_name: str = "independent_verification",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        row = db.get(TemporaryRegistry, submission_id)
        if row is None or not row.tool_id or row.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Registry submission '{submission_id}' not found.")
        tool = self._get_tool(db, principal, row.tool_id)
        self.assert_transition(db, tool, "record_verification")
        before = self.snapshot(db, tool)
        result = self.registry.record_verification(
            db,
            principal=principal,
            submission_id=submission_id,
            test_cases=test_cases,
            suite_name=suite_name,
        )
        self._record(
            db,
            tool=tool,
            action="record_verification",
            before=before,
            principal=principal,
            reason=result.get("failure_reason") or "Independent verification outcome recorded.",
            evidence={
                "status": result.get("status"),
                "verification_run_id": (result.get("checkpoint_data") or {})
                .get("last_verification", {})
                .get("verification_run_id"),
                "outcome": (result.get("checkpoint_data") or {}).get("last_verification", {}).get("outcome"),
            },
            job_id=job_id,
        )
        return result

    def pause_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        reason: str = "AI provider limit reached",
        provider_checkpoint: str | None = None,
        provider_unavailable: bool = False,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        row = db.get(TemporaryRegistry, submission_id)
        if row is None or not row.tool_id or row.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Registry submission '{submission_id}' not found.")
        tool = self._get_tool(db, principal, row.tool_id)
        self.assert_transition(db, tool, "pause_submission")
        before = self.snapshot(db, tool)
        result = self.registry.pause_submission(
            db,
            principal=principal,
            submission_id=submission_id,
            reason=reason,
            provider_checkpoint=provider_checkpoint,
            provider_unavailable=provider_unavailable,
        )
        self._record(
            db, tool=tool, action="pause_submission", before=before, principal=principal,
            reason=reason, evidence={"status": result.get("status")}, job_id=job_id,
        )
        return result

    def resume_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        reason: str = "",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        row = db.get(TemporaryRegistry, submission_id)
        if row is None or not row.tool_id or row.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Registry submission '{submission_id}' not found.")
        tool = self._get_tool(db, principal, row.tool_id)
        self.assert_transition(db, tool, "resume_submission")
        before = self.snapshot(db, tool)
        result = self.registry.resume_submission(db, principal=principal, submission_id=submission_id)
        self._record(
            db, tool=tool, action="resume_submission", before=before, principal=principal,
            reason=reason or "Verification resumed.", evidence={"status": result.get("status")}, job_id=job_id,
        )
        return result

    def publish_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        note: str = "",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        row = db.get(TemporaryRegistry, submission_id)
        if row is None or not row.tool_id or row.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Registry submission '{submission_id}' not found.")
        tool = self._get_tool(db, principal, row.tool_id)
        self.assert_transition(db, tool, "publish_submission")
        before = self.snapshot(db, tool)
        result = self.registry.publish_submission(
            db, principal=principal, submission_id=submission_id, note=note
        )
        self._record(
            db, tool=tool, action="publish_submission", before=before, principal=principal,
            reason=note or "Independently approved Global publication.", evidence={"status": result.get("status")},
            job_id=job_id,
        )
        return result

    def reject_submission(
        self,
        db: Session,
        *,
        principal: Principal,
        submission_id: str,
        reason: str = "Rejected during review.",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        row = db.get(TemporaryRegistry, submission_id)
        if row is None or not row.tool_id or row.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Registry submission '{submission_id}' not found.")
        tool = self._get_tool(db, principal, row.tool_id)
        self.assert_transition(db, tool, "reject_submission")
        before = self.snapshot(db, tool)
        result = self.registry.reject_submission(
            db, principal=principal, submission_id=submission_id, reason=reason
        )
        self._record(
            db, tool=tool, action="reject_submission", before=before, principal=principal,
            reason=reason, evidence={"status": result.get("status")}, job_id=job_id,
        )
        return result

    def quarantine(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        category: str = "failed",
        reason: str = "",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        tool = self._get_tool(db, principal, tool_id)
        self.assert_transition(db, tool, "quarantine")
        before = self.snapshot(db, tool)
        result = self.registry.quarantine(
            db, principal=principal, tool_id=tool_id, category=category, reason=reason
        )
        self._record(
            db, tool=tool, action="quarantine", before=before, principal=principal,
            reason=reason, evidence={"category": category, "status": result.get("status")}, job_id=job_id,
        )
        return result

    def release_quarantine(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        note: str = "",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        tool = self._get_tool(db, principal, tool_id)
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            from core.errors import SecurityViolationError

            raise SecurityViolationError("Revoked tools cannot be released from quarantine.")
        self.assert_transition(db, tool, "release_quarantine")
        before = self.snapshot(db, tool)
        result = self.registry.release(db, principal=principal, tool_id=tool_id, note=note)
        self._record(
            db, tool=tool, action="release_quarantine", before=before, principal=principal,
            reason=note or "Released to Temporary for full re-verification.",
            evidence={"status": result.get("status")}, job_id=job_id,
        )
        return result

    def state(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        tool = self._get_tool(db, principal, tool_id)
        snap = self.snapshot(db, tool)
        key = (snap["registry"], snap["status"])
        allowed = sorted(action for action, states in ALLOWED_ACTIONS.items() if key in states)
        row = self.latest_submission(db, tool)
        return {
            "tool_id": tool.id,
            "tenant_id": tool.tenant_id,
            "namespace": tool.namespace,
            "name": tool.name,
            "full_name": f"{tool.namespace}.{tool.name}",
            "version": tool.version,
            "registry": snap["registry"],
            "registry_scope": snap["scope"],
            "status": snap["status"],
            "trust_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "is_revoked": tool.is_revoked,
            "submission_id": row.id if row is not None else None,
            "failure_reason": row.failure_reason if row is not None else None,
            "checkpoint_data": dict(row.checkpoint_data or {}) if row is not None else {},
            "allowed_actions": allowed,
        }

    def history(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(Mission30RegistryTransition).where(
            Mission30RegistryTransition.tenant_id == principal.tenant_id
        )
        if tool_id:
            stmt = stmt.where(Mission30RegistryTransition.tool_id == tool_id)
        rows = list(
            db.scalars(
                stmt.order_by(Mission30RegistryTransition.created_at.desc()).limit(max(1, min(limit, 500)))
            )
        )
        return [serialize_transition(row) for row in rows]


def serialize_transition(row: Mission30RegistryTransition) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "tool_id": row.tool_id,
        "job_id": row.job_id,
        "action": row.action,
        "from_scope": row.from_scope,
        "to_scope": row.to_scope,
        "from_status": row.from_status,
        "to_status": row.to_status,
        "from_registry": (row.evidence or {}).get("from_registry"),
        "to_registry": (row.evidence or {}).get("to_registry"),
        "actor_id": row.actor_id,
        "reason": row.reason,
        "evidence": row.evidence or {},
        "created_at": iso(row.created_at),
    }
