"""Collaborative Quarantine Registry remediation and re-verification workflow.

Quarantine is operationally separated from Global and Temporary. Quarantined
tools are never executable or publicly visible. Collaborators can discuss a
case, propose a replacement source version, and an independent authenticated
human admin/operator must approve the proposal before it is applied. Applying
an approved patch releases the tool to the Temporary Registry for full
server-authoritative re-verification (static analysis + isolated sandbox tests).
Verification success never auto-publishes to Global; a separate explicit
publication approval is required.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import (
    Principal,
    RegistryScope,
    TemporaryRegistryStatus,
    TrustStatus,
    UserRole,
    utc_now,
)
from engines.mission30.common import iso
from engines.mission30.state_machine import RegistryStateMachineService
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from registry.service import ToolRegistryService
from storage.models import (
    Mission30QuarantineCollaboration,
    Mission30QuarantineMessage,
    TemporaryRegistry,
    ToolRegistryRecord,
    ToolVersion,
)

_COMMITTEE_ROLES = {UserRole.ADMIN, UserRole.OPERATOR}
_OPEN_STATUSES = ("open", "in_review", "patch_proposed", "approved")
_CLOSED_STATUSES = {"verified", "rejected"}
_SEVERITIES = {"low", "medium", "high", "critical"}
_PROPOSAL_STATUSES = {"open", "in_review", "patch_proposed", "failed"}
_TEST_CASE_STRIP_KEYS = {"passed", "status", "verification_run_id", "verified", "self_reported"}


def _clean_test_cases(test_cases: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if test_cases is None:
        return []
    if not isinstance(test_cases, list) or len(test_cases) > 50:
        raise ValidationFailureError("test_cases must be a list of at most 50 cases.")
    cleaned: list[dict[str, Any]] = []
    for idx, raw in enumerate(test_cases, start=1):
        if not isinstance(raw, dict):
            raise ValidationFailureError(f"Test case {idx} must be an object.")
        if "input" in raw and not isinstance(raw["input"], dict):
            raise ValidationFailureError(f"Test case {idx} input must be an object.")
        cleaned.append({k: v for k, v in raw.items() if k not in _TEST_CASE_STRIP_KEYS})
    return cleaned


def serialize_message(msg: Mission30QuarantineMessage) -> dict[str, Any]:
    return {
        "id": msg.id,
        "tenant_id": msg.tenant_id,
        "collaboration_id": msg.collaboration_id,
        "author_id": msg.author_id,
        "author_type": msg.author_type,
        "message": msg.message,
        "evidence": msg.evidence or {},
        "created_at": iso(msg.created_at),
    }


def serialize_collaboration(
    collab: Mission30QuarantineCollaboration,
    *,
    messages: list[Mission30QuarantineMessage] | None = None,
    tool: ToolRegistryRecord | None = None,
) -> dict[str, Any]:
    source = collab.proposed_source_code
    data: dict[str, Any] = {
        "id": collab.id,
        "tenant_id": collab.tenant_id,
        "tool_id": collab.tool_id,
        "tool_name": f"{tool.namespace}.{tool.name}" if tool is not None else "",
        "submission_id": collab.submission_id,
        "title": collab.title,
        "description": collab.description,
        "severity": collab.severity,
        "status": collab.status,
        "has_proposed_patch": bool(source),
        "proposed_source_hash": hashlib.sha256(source.encode("utf-8")).hexdigest() if source else "",
        "proposed_source_bytes": len(source.encode("utf-8")) if source else 0,
        "proposed_version": collab.proposed_version,
        "proposed_manifest": collab.proposed_manifest or {},
        "proposed_by": collab.proposed_by,
        "proposed_by_type": collab.proposed_by_type,
        "approved_by": collab.approved_by,
        "approval_note": collab.approval_note,
        "independent_approval_required": True,
        "test_case_count": len(collab.test_cases or []),
        "verification_run_id": collab.verification_run_id,
        "created_by": collab.created_by,
        "created_at": iso(collab.created_at),
        "updated_at": iso(collab.updated_at),
        "resolved_at": iso(collab.resolved_at),
    }
    if messages is not None:
        data["messages"] = [serialize_message(m) for m in messages]
    return data


class QuarantineCollaborationService:
    def __init__(
        self,
        *,
        state_machine: RegistryStateMachineService | None = None,
        registry_service: ToolRegistryService | None = None,
    ) -> None:
        self.state_machine = state_machine or RegistryStateMachineService()
        self.registry_service = registry_service or ToolRegistryService()

    # -------------------------------------------------------------- helpers
    def _get_collab(self, db: Session, principal: Principal, collab_id: str) -> Mission30QuarantineCollaboration:
        collab = db.get(Mission30QuarantineCollaboration, collab_id)
        if collab is None:
            raise NotFoundError(f"Quarantine collaboration '{collab_id}' not found.")
        require_tenant_match(principal, collab.tenant_id)
        return collab

    def _get_tool(self, db: Session, principal: Principal, tool_id: str) -> ToolRegistryRecord:
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        return tool

    def _get_quarantined_tool(self, db: Session, principal: Principal, tool_id: str) -> ToolRegistryRecord:
        tool = self._get_tool(db, principal, tool_id)
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            raise ConflictError("Revoked tools are permanently blocked and cannot re-enter Quarantine collaboration.")
        if tool.registry_scope != RegistryScope.QUARANTINE.value and tool.trust_status != TrustStatus.QUARANTINED.value:
            raise ValidationFailureError(
                "Quarantine collaboration only applies to tools in the Quarantine Registry."
            )
        return tool

    def _messages(self, db: Session, collab: Mission30QuarantineCollaboration) -> list[Mission30QuarantineMessage]:
        return list(
            db.scalars(
                select(Mission30QuarantineMessage)
                .where(
                    Mission30QuarantineMessage.tenant_id == collab.tenant_id,
                    Mission30QuarantineMessage.collaboration_id == collab.id,
                )
                .order_by(Mission30QuarantineMessage.created_at.asc())
            )
        )

    @staticmethod
    def _add_system_message(
        db: Session,
        collab: Mission30QuarantineCollaboration,
        message: str,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        db.add(
            Mission30QuarantineMessage(
                tenant_id=collab.tenant_id,
                collaboration_id=collab.id,
                author_id="mission30.quarantine_orchestrator",
                author_type="system",
                message=message[:4000],
                evidence=evidence or {},
            )
        )

    @staticmethod
    def _active_version(db: Session, tool: ToolRegistryRecord) -> ToolVersion | None:
        return db.scalar(
            select(ToolVersion)
            .where(
                ToolVersion.tenant_id == tool.tenant_id,
                ToolVersion.tool_id == tool.id,
                ToolVersion.is_active.is_(True),
            )
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )

    def _next_patch_version(self, db: Session, tool: ToolRegistryRecord) -> str:
        existing = {
            row.version for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id))
        }
        base = (tool.version or "1.0.0").split(".q", 1)[0][:40]
        for idx in range(1, 100):
            candidate = f"{base}.q{idx}"
            if candidate not in existing:
                return candidate
        raise ConflictError("Unable to allocate a unique quarantine patch version.")

    # --------------------------------------------------------------- reads
    def list_collaborations(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(Mission30QuarantineCollaboration).where(
            Mission30QuarantineCollaboration.tenant_id == principal.tenant_id
        )
        if tool_id:
            stmt = stmt.where(Mission30QuarantineCollaboration.tool_id == tool_id)
        if status:
            stmt = stmt.where(Mission30QuarantineCollaboration.status == status)
        rows = list(
            db.scalars(
                stmt.order_by(Mission30QuarantineCollaboration.created_at.desc()).limit(max(1, min(limit, 500)))
            )
        )
        tool_ids = {r.tool_id for r in rows}
        tools = {
            t.id: t
            for t in db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.id.in_(list(tool_ids) if tool_ids else [""]),
                )
            )
        }
        return [serialize_collaboration(row, tool=tools.get(row.tool_id)) for row in rows]

    def get_collaboration(self, db: Session, *, principal: Principal, collab_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        collab = self._get_collab(db, principal, collab_id)
        tool = db.get(ToolRegistryRecord, collab.tool_id)
        return serialize_collaboration(collab, messages=self._messages(db, collab), tool=tool)

    def list_messages(self, db: Session, *, principal: Principal, collab_id: str) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        collab = self._get_collab(db, principal, collab_id)
        return [serialize_message(m) for m in self._messages(db, collab)]

    # ------------------------------------------------------------ mutations
    def create_collaboration(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        title: str = "",
        description: str = "",
        severity: str = "medium",
        test_cases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "tools:test")
        tool = self._get_quarantined_tool(db, principal, tool_id)
        severity_norm = str(severity or "medium").strip().lower()
        if severity_norm not in _SEVERITIES:
            raise ValidationFailureError("severity must be one of: low, medium, high, critical.")
        cleaned_tests = _clean_test_cases(test_cases)
        existing = db.scalar(
            select(Mission30QuarantineCollaboration).where(
                Mission30QuarantineCollaboration.tenant_id == principal.tenant_id,
                Mission30QuarantineCollaboration.tool_id == tool.id,
                Mission30QuarantineCollaboration.status.in_(list(_OPEN_STATUSES)),
            )
        )
        if existing is not None:
            return {**serialize_collaboration(existing, tool=tool), "reused_open_collaboration": True}
        latest = self.state_machine.latest_submission(db, tool)
        collab = Mission30QuarantineCollaboration(
            tenant_id=principal.tenant_id,
            tool_id=tool.id,
            submission_id=latest.id if latest is not None else None,
            title=(title.strip() or f"Quarantine review: {tool.namespace}.{tool.name}")[:240],
            description=(description.strip() or (latest.failure_reason if latest is not None else "") or "")[:4000],
            severity=severity_norm,
            status="open",
            test_cases=cleaned_tests,
            created_by=principal.actor_id,
        )
        db.add(collab)
        db.flush()
        self._add_system_message(
            db,
            collab,
            "Quarantine collaboration opened. Tool remains isolated and non-executable.",
            {
                "tool_id": tool.id,
                "prior_status": latest.status if latest is not None else None,
                "quarantine_category": ((latest.checkpoint_data or {}) if latest is not None else {}).get(
                    "quarantine_category"
                ),
            },
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.quarantine_collaboration_created",
            resource_type="mission30_quarantine_collaboration",
            resource_id=collab.id,
            details={"tool_id": tool.id, "severity": severity_norm, "test_case_count": len(cleaned_tests)},
        )
        db.flush()
        return {**serialize_collaboration(collab, messages=self._messages(db, collab), tool=tool), "reused_open_collaboration": False}

    def add_message(
        self,
        db: Session,
        *,
        principal: Principal,
        collab_id: str,
        message: str,
        evidence: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "tools:read")
        collab = self._get_collab(db, principal, collab_id)
        if collab.status in _CLOSED_STATUSES:
            raise ConflictError(f"Collaboration in status '{collab.status}' no longer accepts new messages.")
        text = str(message or "").strip()
        if not text:
            raise ValidationFailureError("message must not be empty.")
        if len(text) > 8000:
            raise ValidationFailureError("message is limited to 8000 characters.")
        evidence_payload = dict(evidence or {})
        if not isinstance(evidence_payload, dict) or len(json.dumps(evidence_payload, default=str)) > 20_000:
            raise ValidationFailureError("evidence must be a small JSON object.")
        msg = Mission30QuarantineMessage(
            tenant_id=principal.tenant_id,
            collaboration_id=collab.id,
            author_id=principal.actor_id,
            author_type=principal.actor_type,
            message=text,
            evidence=evidence_payload,
        )
        db.add(msg)
        if collab.status == "open":
            collab.status = "in_review"
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.quarantine_message_added",
            resource_type="mission30_quarantine_collaboration",
            resource_id=collab.id,
            details={"message_id": msg.id},
        )
        return serialize_message(msg)

    def propose_patch(
        self,
        db: Session,
        *,
        principal: Principal,
        collab_id: str,
        source_code: str | None = None,
        version: str | None = None,
        manifest: dict[str, Any] | None = None,
        test_cases: list[dict[str, Any]] | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "tools:test")
        collab = self._get_collab(db, principal, collab_id)
        if collab.status in _CLOSED_STATUSES:
            raise ConflictError(f"Collaboration in status '{collab.status}' cannot accept a new patch proposal.")
        if collab.status == "approved":
            raise ConflictError(
                "An independent approval is already recorded; verify the approved proposal or reject the case first."
            )
        if collab.status not in _PROPOSAL_STATUSES:
            raise ConflictError(f"Collaboration in status '{collab.status}' cannot accept a patch proposal.")
        tool = self._get_quarantined_tool(db, principal, collab.tool_id)
        source: str | None = None
        if source_code is not None:
            if not isinstance(source_code, str) or not source_code.strip():
                raise ValidationFailureError("source_code must be a non-empty string when provided.")
            if len(source_code.encode("utf-8")) > 300_000:
                raise ValidationFailureError("source_code exceeds the 300KB quarantine patch limit.")
            source = source_code
        tests = _clean_test_cases(test_cases) if test_cases is not None else list(collab.test_cases or [])
        if not tests:
            raise ValidationFailureError("Attach at least one independent test case to the proposal.")
        manifest_payload = dict(manifest or {})
        if not isinstance(manifest_payload, dict) or len(json.dumps(manifest_payload, default=str)) > 40_000:
            raise ValidationFailureError("manifest must be a small JSON object.")
        existing_versions = {
            row.version for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id))
        }
        if source is None:
            proposed_version = str(version or tool.version).strip()
        else:
            proposed_version = str(version or self._next_patch_version(db, tool)).strip()
        if not proposed_version or len(proposed_version) > 48:
            raise ValidationFailureError("version must be non-empty and at most 48 characters.")
        if source is not None and proposed_version in existing_versions:
            raise ConflictError(f"Version '{proposed_version}' already exists for this tool.")
        collab.proposed_source_code = source
        collab.proposed_version = proposed_version
        collab.proposed_manifest = manifest_payload
        collab.proposed_by = principal.actor_id
        collab.proposed_by_type = principal.actor_type
        collab.approved_by = None
        collab.approval_note = ""
        collab.test_cases = tests
        collab.verification_run_id = None
        collab.status = "patch_proposed"
        collab.resolved_at = None
        self._add_system_message(
            db,
            collab,
            note.strip() or (
                "Replacement source version proposed for independent approval."
                if source is not None
                else "No source change proposed; current source requested for re-verification."
            ),
            {
                "action": "patch_proposed",
                "proposed_version": proposed_version,
                "has_source": source is not None,
                "proposed_by": principal.actor_id,
                "author_type": principal.actor_type,
            },
        )
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.quarantine_patch_proposed",
            resource_type="mission30_quarantine_collaboration",
            resource_id=collab.id,
            details={
                "tool_id": tool.id,
                "proposed_version": proposed_version,
                "has_source": source is not None,
                "test_case_count": len(tests),
            },
        )
        return serialize_collaboration(collab, messages=self._messages(db, collab), tool=tool)

    def approve_proposal(
        self,
        db: Session,
        *,
        principal: Principal,
        collab_id: str,
        note: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "tools:test")
        if principal.actor_type != "user":
            raise ConflictError("Only an authenticated human admin/operator may approve a Quarantine patch.")
        collab = self._get_collab(db, principal, collab_id)
        if collab.status != "patch_proposed":
            raise ConflictError(
                f"Collaboration in status '{collab.status}' is not awaiting independent approval."
            )
        if not collab.proposed_by or not collab.proposed_version:
            raise ConflictError("No complete patch proposal is recorded for approval.")
        if collab.proposed_by == principal.actor_id:
            raise ConflictError("Patch authors cannot approve their own security patch.")
        if collab.approved_by and collab.approved_by == collab.proposed_by:
            raise ConflictError("Invalid prior self-approval recorded.")
        tool = self._get_quarantined_tool(db, principal, collab.tool_id)
        collab.approved_by = principal.actor_id
        collab.approval_note = (note or "Approved for application and independent re-verification.")[:2000]
        collab.status = "approved"
        self._add_system_message(
            db,
            collab,
            f"Proposal independently approved by {principal.actor_id}. Re-verification required.",
            {
                "action": "patch_approved",
                "approved_by": principal.actor_id,
                "proposed_by": collab.proposed_by,
                "approved_version": collab.proposed_version,
                "auto_publish": False,
            },
        )
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.quarantine_patch_approved",
            resource_type="mission30_quarantine_collaboration",
            resource_id=collab.id,
            details={
                "tool_id": tool.id,
                "proposed_by": collab.proposed_by,
                "proposed_version": collab.proposed_version,
                "note": collab.approval_note,
            },
        )
        return serialize_collaboration(collab, messages=self._messages(db, collab), tool=tool)

    def reject_collaboration(
        self,
        db: Session,
        *,
        principal: Principal,
        collab_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "tools:test")
        collab = self._get_collab(db, principal, collab_id)
        if collab.status in _CLOSED_STATUSES:
            raise ConflictError(f"Collaboration in status '{collab.status}' is already closed.")
        collab.status = "rejected"
        collab.approval_note = (reason or "Proposal rejected during review.")[:2000]
        collab.resolved_at = utc_now()
        self._add_system_message(
            db,
            collab,
            f"Collaboration closed without patch application: {collab.approval_note}",
            {"action": "rejected", "by": principal.actor_id},
        )
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.quarantine_collaboration_rejected",
            resource_type="mission30_quarantine_collaboration",
            resource_id=collab.id,
            details={"reason": collab.approval_note, "tool_id": collab.tool_id},
        )
        return serialize_collaboration(collab, messages=self._messages(db, collab), tool=db.get(ToolRegistryRecord, collab.tool_id))

    def reverify(
        self,
        db: Session,
        *,
        principal: Principal,
        collab_id: str,
        test_cases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "tools:test")
        collab = self._get_collab(db, principal, collab_id)
        if collab.status != "approved":
            raise ConflictError(
                f"Collaboration in status '{collab.status}' requires independent approval before re-verification."
            )
        if not collab.approved_by:
            raise ConflictError("Independent approval evidence is missing.")
        if collab.proposed_by and collab.approved_by == collab.proposed_by:
            raise ConflictError("Patch authors cannot approve their own security patch.")
        tool = self._get_quarantined_tool(db, principal, collab.tool_id)
        tests = _clean_test_cases(test_cases) if test_cases is not None else list(collab.test_cases or [])
        if not tests:
            raise ValidationFailureError("At least one independent test case is required for re-verification.")
        collab.test_cases = tests
        active = self._active_version(db, tool)
        previous_version = active.version if active is not None else tool.version
        source_to_apply = collab.proposed_source_code
        proposed_version = str(collab.proposed_version or tool.version)
        applied_new_version = False
        if source_to_apply is not None:
            if not isinstance(source_to_apply, str) or not source_to_apply.strip():
                raise ValidationFailureError("Proposed source code is empty or invalid.")
            if active is not None and active.source_code == source_to_apply:
                applied_new_version = False
            else:
                existing_versions = {
                    row.version for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id))
                }
                if proposed_version in existing_versions:
                    raise ConflictError(
                        f"Proposed version '{proposed_version}' already exists; propose a new version explicitly."
                    )
                self.registry_service.add_version(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    version=proposed_version,
                    changelog=f"Mission 30 quarantine collaboration {collab.id}: approved replacement source.",
                    source_code=source_to_apply,
                    input_schema=active.input_schema if active is not None else tool.input_schema,
                    output_schema=active.output_schema if active is not None else tool.output_schema,
                    source_revision=active.source_revision if active is not None else "",
                    manifest={
                        **dict(active.manifest or {} if active is not None else {}),
                        **dict(collab.proposed_manifest or {}),
                        "mission30_quarantine_collaboration_id": collab.id,
                        "previous_version": previous_version,
                    },
                    dependencies=list(active.dependencies or []) if active is not None else [],
                    compatibility=dict(active.compatibility or {}) if active is not None else {},
                )
                applied_new_version = True

        # Release to Temporary for authoritative re-verification. A tool that was
        # originally private is explicitly routed into Temporary after release.
        self.state_machine.release_quarantine(
            db,
            principal=principal,
            tool_id=tool.id,
            note=f"Quarantine collaboration {collab.id}: approved re-verification.",
        )
        db.refresh(tool)
        if tool.registry_scope != RegistryScope.TEMPORARY.value:
            self.state_machine.submit_to_temporary(
                db,
                principal=principal,
                tool_id=tool.id,
                status=TemporaryRegistryStatus.PENDING_VERIFICATION.value,
                reason=f"Quarantine collaboration {collab.id}: route released tool to Temporary verification.",
                checkpoint_data={"mission30_quarantine_collaboration_id": collab.id},
            )
            db.refresh(tool)
        submission = self.state_machine.latest_submission(db, tool)
        if submission is None:
            raise ConflictError("Released tool has no Temporary Registry submission for re-verification.")
        if submission.status in {
            TemporaryRegistryStatus.AI_LIMIT_PAUSED.value,
            TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value,
            TemporaryRegistryStatus.VERIFICATION_BLOCKED.value,
        }:
            self.state_machine.resume_submission(
                db,
                principal=principal,
                submission_id=submission.id,
                reason="Quarantine re-verification resumed.",
            )
            submission = db.get(TemporaryRegistry, submission.id) or submission
        if submission.status != TemporaryRegistryStatus.TESTING_IN_PROGRESS.value:
            try:
                self.state_machine.mark_testing(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    submission_id=submission.id,
                )
            except ConflictError:
                pass
        result = self.state_machine.record_verification(
            db,
            principal=principal,
            submission_id=submission.id,
            test_cases=tests,
            suite_name=f"mission30_quarantine_{collab.id[:8]}",
        )
        last = (result.get("checkpoint_data") or {}).get("last_verification") or {}
        verification_run_id = last.get("verification_run_id")
        passed = (
            result.get("registry") == RegistryScope.TEMPORARY.value
            and result.get("status") == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value
        )
        collab.verification_run_id = verification_run_id
        collab.status = "verified" if passed else "failed"
        collab.resolved_at = utc_now() if passed else None
        evidence = {
            "action": "reverified",
            "passed": passed,
            "verification_run_id": verification_run_id,
            "outcome": last.get("outcome") or result.get("status"),
            "registry": result.get("registry"),
            "status": result.get("status"),
            "version": tool.version,
            "applied_new_version": applied_new_version,
            "auto_published": False,
        }
        self._add_system_message(
            db,
            collab,
            (
                "Independent re-verification passed. Tool is now READY_FOR_PUBLICATION in Temporary; "
                "explicit human publication approval is still required."
                if passed
                else f"Independent re-verification failed: {result.get('failure_reason') or last.get('outcome') or 'unknown'}"
            ),
            evidence,
        )
        if applied_new_version:
            self._add_system_message(
                db,
                collab,
                f"Approved replacement source applied as version {tool.version}.",
                {"action": "version_applied", "version": tool.version, "approved_by": collab.approved_by},
            )
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.quarantine_reverified",
            resource_type="mission30_quarantine_collaboration",
            resource_id=collab.id,
            outcome="success" if passed else "failed",
            details={
                "tool_id": tool.id,
                "passed": passed,
                "verification_run_id": verification_run_id,
                "version": tool.version,
                "auto_published": False,
            },
        )
        return {
            **serialize_collaboration(collab, messages=self._messages(db, collab), tool=tool),
            "verification_result": result,
            "auto_published": False,
        }
