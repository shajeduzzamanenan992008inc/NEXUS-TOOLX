"""Explicit tool lifecycle events and safe hot-load staging for Mission 27.

Versions are independently verified BEFORE being staged. Staging a version
never activates it: the new ``ToolVersion`` row is stored inactive alongside
the previously active version, and an admin/operator must explicitly activate
it through the selection engine. Rollback is likewise explicit and recorded.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, SecurityViolationError, ValidationFailureError
from core.types import Principal
from engines.tool_intelligence.common import iso
from engines.tool_intelligence.events import event_bus
from engines.tool_intelligence.verification import CandidateVerifier, serialize_verification
from engines.tool_storage.engine import UniversalToolStorageEngine
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from registry.service import ToolRegistryService
from storage.models import (
    SecurityFinding,
    ToolLifecycleEvent,
    ToolRegistryRecord,
    ToolVersion,
    VerificationRun,
)

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?$")


def serialize_lifecycle_event(event: ToolLifecycleEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "tool_id": event.tool_id,
        "version": event.version,
        "from_state": event.from_state,
        "to_state": event.to_state,
        "reason": event.reason,
        "actor_id": event.actor_id,
        "details": event.details or {},
        "created_at": iso(event.created_at),
    }


def record_lifecycle_event(
    db: Session,
    *,
    tenant_id: str,
    tool: ToolRegistryRecord | None = None,
    tool_id: str | None = None,
    version: str = "",
    from_state: str = "",
    to_state: str = "",
    reason: str = "",
    actor_id: str = "",
    details: dict[str, Any] | None = None,
) -> ToolLifecycleEvent:
    event = ToolLifecycleEvent(
        tenant_id=tenant_id,
        tool_id=tool.id if tool is not None else str(tool_id),
        version=(version or (tool.version if tool is not None else ""))[:48],
        from_state=str(from_state)[:48],
        to_state=str(to_state)[:48],
        reason=str(reason)[:2000],
        actor_id=str(actor_id)[:160],
        details=details or {},
    )
    db.add(event)
    db.flush()
    return event


class ToolLifecycleService:
    def __init__(self) -> None:
        self.registry = ToolRegistryService()
        self.verifier = CandidateVerifier()
        self.storage = UniversalToolStorageEngine()

    @staticmethod
    def _active_version(db: Session, tool_id: str) -> ToolVersion | None:
        version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool_id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        if version is None:
            version = db.scalar(
                select(ToolVersion).where(ToolVersion.tool_id == tool_id).order_by(ToolVersion.created_at.desc()).limit(1)
            )
        return version

    def stage_version(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        version: str,
        source_code: str,
        test_cases: list[dict[str, Any]],
        changelog: str = "",
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        dependencies: list[dict[str, Any]] | None = None,
        permissions: list[dict[str, Any]] | None = None,
        source_revision: str = "",
        manifest: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:create")
        require_scope(principal, "tools:test")
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        if tool.is_revoked:
            raise SecurityViolationError("Revoked tools cannot hot-load new versions.")
        if tool.lifecycle_status == "archived":
            raise SecurityViolationError("Archived tools must be explicitly restored before hot-loading versions.")
        version = str(version or "").strip()
        if not _SEMVER_RE.fullmatch(version):
            raise ValidationFailureError("version must be a semantic version such as 1.2.0.")
        existing = db.scalar(select(ToolVersion).where(ToolVersion.tool_id == tool.id, ToolVersion.version == version))
        if existing is not None:
            raise ConflictError(f"Version '{version}' already exists for tool '{tool.namespace}.{tool.name}'.")
        if not isinstance(source_code, str) or not source_code.strip():
            raise ValidationFailureError("source_code is required to stage a new version.")

        old_version = self._active_version(db, tool.id)
        old_active_ids = [
            v.id for v in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True)))
        ]
        snapshot = {
            "version": tool.version,
            "input_schema": dict(tool.input_schema or {}),
            "output_schema": dict(tool.output_schema or {}),
            "trust_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "runtime_requirements": dict(tool.runtime_requirements or {}),
            "compatibility": dict(tool.compatibility or {}),
        }
        base_manifest = dict(manifest or {})
        license_spdx = str(base_manifest.get("license_spdx") or (old_version.manifest or {}).get("license_spdx") if old_version else "UNLICENSED")
        if not license_spdx:
            license_spdx = "UNLICENSED"
        candidate = {
            "namespace": tool.namespace,
            "name": tool.name,
            "description": str(base_manifest.get("description") or tool.description),
            "category": tool.category,
            "version": version,
            "source_type": str(base_manifest.get("source_type") or tool.source or "imported"),
            "source_code": source_code,
            "input_schema": input_schema or snapshot["input_schema"],
            "output_schema": output_schema or snapshot["output_schema"],
            "dependencies": dependencies or [],
            "permissions": permissions
            or [
                {
                    "permission": "compute:pure",
                    "risk_level": "low",
                    "required_autonomy": "L2",
                    "justification": "Hot-loaded version verified in isolated sandbox.",
                }
            ],
            "tags": list(tool.tags or []),
            "license_spdx": license_spdx,
            "canonical_id": tool.canonical_id or f"{tool.namespace}.{tool.name}",
            "origin_ref": f"hot_load:{tool.id}:{version}",
            "source_revision": source_revision,
        }
        verification: VerificationRun = self.verifier.verify_candidate(
            db,
            principal=principal,
            candidate=candidate,
            test_cases=test_cases,
            subject_type="hot_load_version",
            subject_id=f"{tool.id}:{version}",
            suite_name=f"hot_load_{tool.name}_{version}",
            register=False,
        )
        if not verification.passed:
            reasons = list((verification.report or {}).get("failure_reasons", [])[:5])
            record_lifecycle_event(
                db,
                tenant_id=principal.tenant_id,
                tool=tool,
                version=version,
                from_state=tool.trust_status,
                to_state="hot_load_rejected",
                reason="; ".join(reasons) or "Verification failed; version was not staged.",
                actor_id=principal.actor_id,
                details={
                    "verification_run_id": verification.id,
                    "active_version": tool.version,
                    "staged": False,
                },
            )
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.hot_load_rejected",
                resource_type="tool",
                resource_id=tool.id,
                outcome="rejected",
                details={
                    "attempted_version": version,
                    "verification_run_id": verification.id,
                    "risk_level": verification.risk_level,
                    "reasons": reasons,
                },
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="tool.version.staging_rejected",
                aggregate_type="tool",
                aggregate_id=tool.id,
                idempotency_key=f"hot-load-rejected:{verification.id}",
                payload={"tool_id": tool.id, "version": version, "verification_run_id": verification.id},
            )
            db.flush()
            raise ValidationFailureError(
                "New version failed independent verification and was not staged.",
                details={"verification_run_id": verification.id, "failure_reasons": reasons},
            )

        new_version = self.registry.add_version(
            db,
            principal=principal,
            tool_id=tool.id,
            version=version,
            changelog=changelog or f"Hot-loaded version {version} (pending explicit activation).",
            source_code=source_code,
            input_schema=candidate["input_schema"],
            output_schema=candidate["output_schema"],
            source_revision=source_revision,
            manifest={
                **base_manifest,
                "verification_run_id": verification.id,
                "verification_passed": True,
                "verification_score": verification.score,
                "risk_level": verification.risk_level,
                "approval_required": verification.approval_required,
                "source_type": candidate["source_type"],
                "license_spdx": license_spdx,
                "staged": True,
                "pending_activation": True,
            },
            dependencies=dependencies or [],
            compatibility={"staged_from_version": snapshot["version"]},
        )
        # Staging is NOT activation: keep the previous active version live and restore metadata.
        new_version.is_active = False
        for old_id in old_active_ids:
            row = db.get(ToolVersion, old_id)
            if row is not None:
                row.is_active = True
        tool.version = snapshot["version"]
        tool.input_schema = snapshot["input_schema"]
        tool.output_schema = snapshot["output_schema"]
        tool.trust_status = snapshot["trust_status"]
        tool.security_status = snapshot["security_status"]
        tool.test_status = snapshot["test_status"]
        tool.execution_status = snapshot["execution_status"]
        tool.lifecycle_status = snapshot["lifecycle_status"]
        tool.runtime_requirements = snapshot["runtime_requirements"]
        tool.compatibility = snapshot["compatibility"]
        db.flush()

        verification.tool_id = tool.id
        for finding in db.scalars(select(SecurityFinding).where(SecurityFinding.verification_run_id == verification.id)):
            finding.tool_id = tool.id

        record_lifecycle_event(
            db,
            tenant_id=principal.tenant_id,
            tool=tool,
            version=version,
            from_state=snapshot["trust_status"],
            to_state="staged_verified_pending_activation",
            reason="New version independently verified and staged; prior active version preserved until explicit activation.",
            actor_id=principal.actor_id,
            details={
                "verification_run_id": verification.id,
                "scoring": verification.score,
                "risk_level": verification.risk_level,
                "approval_required": verification.approval_required,
                "active_version": tool.version,
                "auto_activated": False,
            },
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.hot_load_staged",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "staged_version": version,
                "active_version": tool.version,
                "verification_run_id": verification.id,
                "auto_activated": False,
                "approval_required": verification.approval_required,
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="tool.version.staged",
            aggregate_type="tool",
            aggregate_id=tool.id,
            idempotency_key=f"version-staged:{verification.id}",
            payload={
                "tool_id": tool.id,
                "version": version,
                "active_version": tool.version,
                "verification_run_id": verification.id,
                "activation_required": True,
                "approval_required": verification.approval_required,
            },
        )
        db.flush()
        return {
            "tool": self.storage.serialize_tool(db, tool, detail=True),
            "staged_version": {
                "id": new_version.id,
                "version": new_version.version,
                "is_active": new_version.is_active,
                "code_hash": new_version.code_hash,
                "changelog": new_version.changelog,
                "manifest": new_version.manifest or {},
            },
            "verification": serialize_verification(verification),
            "activation_required": True,
            "auto_activated": False,
            "approval_required": verification.approval_required,
            "active_version": tool.version,
        }

    def list_events(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(ToolLifecycleEvent).where(ToolLifecycleEvent.tenant_id == principal.tenant_id)
        if tool_id:
            stmt = stmt.where(ToolLifecycleEvent.tool_id == tool_id)
        rows = db.scalars(stmt.order_by(ToolLifecycleEvent.created_at.desc()).limit(max(1, min(limit, 500))))
        return [serialize_lifecycle_event(row) for row in rows]
