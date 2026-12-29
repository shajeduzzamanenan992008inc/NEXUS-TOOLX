"""Offline-first autonomous remediation for Temporary Registry submissions.

The remediation engine never requires a live AI provider. It diagnoses failures
using static analysis and persisted registry evidence, proposes deterministic
patches or re-verification plans, and requires an independent human administrator
or operator to approve any patch before a new ToolVersion is created. The
approver can never be the patch author, and applied patches are always re-tested
by the server-authoritative registry verification pipeline (including the
isolated sandbox). Remediation never publishes to the Global Registry.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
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
from execution.sandbox.static_analyzer import analyze_python_code
from registry.registries import PAUSED_STATUSES, TEMPORARY_STATUS_GROUP, RegistryStructureService
from registry.service import ToolRegistryService
from storage.models import (
    Mission30QuarantineCollaboration,
    Mission30RemediationCase,
    TemporaryRegistry,
    ToolRegistryRecord,
    ToolVersion,
)

_OPEN_CASE_STATUSES = {"open", "diagnosed", "patch_proposed", "approved"}
_TYPE_MAP = {
    RegistryScope.PERSONAL.value,
    RegistryScope.PROJECT.value,
    RegistryScope.TEMPORARY.value,
    RegistryScope.GLOBAL.value,
    RegistryScope.QUARANTINE.value,
}


def serialize_remediation_case(case: Mission30RemediationCase) -> dict[str, Any]:
    return {
        "id": case.id,
        "tenant_id": case.tenant_id,
        "tool_id": case.tool_id,
        "submission_id": case.submission_id,
        "registry_scope": case.registry_scope,
        "status": case.status,
        "strategy": case.strategy,
        "issue_code": case.issue_code,
        "attempt_count": case.attempt_count,
        "diagnosis": case.diagnosis or {},
        "actions": case.actions or [],
        "proposed_patch": case.proposed_patch,
        "source_hash_before": case.source_hash_before,
        "source_hash_after": case.source_hash_after,
        "applied_version": case.applied_version,
        "author_id": case.author_id,
        "author_type": case.author_type,
        "approved_by": case.approved_by,
        "verification_run_id": case.verification_run_id,
        "error_message": case.error_message,
        "created_by": case.created_by,
        "created_at": iso(case.created_at),
        "updated_at": iso(case.updated_at),
        "resolved_at": iso(case.resolved_at),
    }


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
        cleaned.append(
            {
                key: value
                for key, value in raw.items()
                if key not in {"passed", "status", "verification_run_id", "verified", "self_reported"}
            }
        )
    return cleaned


class TemporaryRemediationService:
    def __init__(
        self,
        *,
        registry: RegistryStructureService | None = None,
        registry_service: ToolRegistryService | None = None,
        state_machine: RegistryStateMachineService | None = None,
    ) -> None:
        self.registry = registry or RegistryStructureService()
        self.registry_service = registry_service or ToolRegistryService()
        self.state_machine = state_machine or RegistryStateMachineService(self.registry)

    # -------------------------------------------------------------- helpers
    def _get_case(self, db: Session, principal: Principal, case_id: str) -> Mission30RemediationCase:
        case = db.get(Mission30RemediationCase, case_id)
        if case is None:
            raise NotFoundError(f"Remediation case '{case_id}' not found.")
        require_tenant_match(principal, case.tenant_id)
        return case

    def _get_temporary_tool(self, db: Session, principal: Principal, tool_id: str) -> ToolRegistryRecord:
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        if tool.is_revoked or tool.trust_status == TrustStatus.REVOKED.value:
            raise ConflictError("Revoked tools cannot be remediated offline.")
        if tool.registry_scope == RegistryScope.QUARANTINE.value or tool.trust_status == TrustStatus.QUARANTINED.value:
            raise ConflictError(
                "Quarantined tools must use the Quarantine collaboration workflow, not Temporary remediation."
            )
        if tool.registry_scope != RegistryScope.TEMPORARY.value:
            raise ValidationFailureError("Offline remediation applies only to Temporary Registry tools.")
        return tool

    @staticmethod
    def _active_version(db: Session, tool: ToolRegistryRecord) -> ToolVersion | None:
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

    def _submission(
        self, db: Session, principal: Principal, tool: ToolRegistryRecord, submission_id: str | None
    ) -> TemporaryRegistry:
        if submission_id:
            row = db.get(TemporaryRegistry, submission_id)
            if row is None or row.tenant_id != principal.tenant_id or row.tool_id != tool.id:
                raise NotFoundError(f"Temporary submission '{submission_id}' not found for this tool.")
            return row
        row = self.state_machine.latest_submission(db, tool)
        if row is None:
            raise NotFoundError("Temporary Registry submission not found for this tool.")
        return row

    def _propose_wrapper(self, source_code: str) -> dict[str, Any] | None:
        """Build a deterministic wrapper when a callable exists but ``run`` is missing."""
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            return None
        if any(isinstance(node, ast.FunctionDef) and node.name == "run" for node in ast.walk(tree)):
            return None
        candidates: list[ast.FunctionDef] = []
        for node in tree.body:
            if (
                isinstance(node, ast.FunctionDef)
                and not node.decorator_list
                and not node.name.startswith("_")
                and node.args.args
            ):
                candidates.append(node)
        if not candidates:
            return None
        helper = candidates[0]
        new_source = (
            source_code.rstrip()
            + "\n\n\ndef run(params):\n"
            + f"    return {helper.name}(params)\n"
        )
        return {
            "patch_type": "wrap_entrypoint",
            "helper_function": helper.name,
            "summary": (
                f"Wrap existing deterministic function '{helper.name}' in the required "
                "`run(params)` entrypoint without changing its implementation."
            ),
            "source_code": new_source,
        }

    def _next_remediation_version(self, db: Session, tool: ToolRegistryRecord) -> str:
        existing = {
            v.version
            for v in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id))
        }
        base = (tool.version or "1.0.0").split("-", 1)[0][:38]
        for idx in range(1, 100):
            candidate = f"{base}-r{idx}"
            if candidate not in existing:
                return candidate
        raise ConflictError("Unable to allocate a unique remediation version.")

    # --------------------------------------------------------------- reads
    def list_cases(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(Mission30RemediationCase).where(
            Mission30RemediationCase.tenant_id == principal.tenant_id
        )
        if tool_id:
            stmt = stmt.where(Mission30RemediationCase.tool_id == tool_id)
        if status:
            stmt = stmt.where(Mission30RemediationCase.status == status)
        rows = list(
            db.scalars(
                stmt.order_by(Mission30RemediationCase.created_at.desc()).limit(max(1, min(limit, 500)))
            )
        )
        return [serialize_remediation_case(row) for row in rows]

    def get_case(self, db: Session, *, principal: Principal, case_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return serialize_remediation_case(self._get_case(db, principal, case_id))

    # ------------------------------------------------------------- lifecycle
    def open_case(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        submission_id: str | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:test")
        tool = self._get_temporary_tool(db, principal, tool_id)
        submission = self._submission(db, principal, tool, submission_id)
        existing = db.scalar(
            select(Mission30RemediationCase).where(
                Mission30RemediationCase.tenant_id == principal.tenant_id,
                Mission30RemediationCase.tool_id == tool.id,
                Mission30RemediationCase.status.in_(list(_OPEN_CASE_STATUSES)),
            )
        )
        if existing is not None:
            return {**serialize_remediation_case(existing), "reused_open_case": True}
        active = self._active_version(db, tool)
        source_code = active.source_code if active is not None and isinstance(active.source_code, str) else ""
        case = Mission30RemediationCase(
            tenant_id=principal.tenant_id,
            tool_id=tool.id,
            submission_id=submission.id,
            registry_scope=tool.registry_scope,
            status="open",
            strategy="offline_first",
            issue_code="unknown",
            diagnosis={},
            actions=[
                {
                    "action": "case_opened",
                    "actor": principal.actor_id,
                    "provider_used": "none",
                    "note": "Offline-first remediation case opened; no code executed.",
                }
            ],
            source_hash_before=hashlib.sha256(source_code.encode("utf-8")).hexdigest() if source_code else "",
            author_id="mission30.offline_remediator",
            author_type="system",
            created_by=principal.actor_id,
        )
        db.add(case)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.remediation_case_opened",
            resource_type="mission30_remediation_case",
            resource_id=case.id,
            details={"tool_id": tool.id, "submission_id": submission.id, "offline_first": True},
        )
        return {**serialize_remediation_case(case), "reused_open_case": False}

    def diagnose_case(
        self,
        db: Session,
        *,
        principal: Principal,
        case_id: str,
        test_cases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:test")
        case = self._get_case(db, principal, case_id)
        if case.status not in {"open", "diagnosed", "patch_proposed"}:
            raise ConflictError(f"Case in status '{case.status}' cannot be re-diagnosed.")
        tool = self._get_temporary_tool(db, principal, case.tool_id)
        submission = self._submission(db, principal, tool, case.submission_id)
        active = self._active_version(db, tool)
        source_code = active.source_code if active is not None and isinstance(active.source_code, str) else ""
        source_hash = hashlib.sha256(source_code.encode("utf-8")).hexdigest() if source_code else ""
        analysis = analyze_python_code(source_code, require_run_entrypoint=True) if source_code else None
        rules = [{"rule": f.rule, "severity": f.severity, "line": f.line, "message": f.message} for f in (analysis.findings if analysis else [])]
        last_verification = dict((submission.checkpoint_data or {}).get("last_verification") or {})
        cleaned_tests = _clean_test_cases(test_cases)
        plan: dict[str, Any] = {
            "provider_used": "none",
            "offline": True,
            "executed_code": False,
            "submission_status": submission.status,
            "failure_reason": submission.failure_reason,
            "latest_verification": last_verification,
            "static_analysis": analysis.to_dict() if analysis is not None else {"passed": False, "findings": [], "summary": "No source code."},
            "test_cases": cleaned_tests,
        }
        actions: list[dict[str, Any]] = [
            {
                "action": "offline_diagnosis",
                "actor": principal.actor_id,
                "provider_used": "none",
                "static_passed": bool(analysis.passed) if analysis is not None else False,
                "finding_rules": [r["rule"] for r in rules],
            }
        ]
        proposed_patch: dict[str, Any] | None = None
        issue_code = "manual_review_required"
        if submission.status == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value:
            issue_code = "ready_no_remediation"
            actions.append(
                {
                    "action": "no_remediation_needed",
                    "note": "Submission is already READY_FOR_PUBLICATION; use explicit publication approval.",
                }
            )
        elif not source_code.strip():
            issue_code = "missing_source"
            actions.append(
                {
                    "action": "manual_source_required",
                    "note": "No reviewable source code is stored for the active version.",
                }
            )
        elif any(r["rule"] in {"syntax_error"} for r in rules):
            issue_code = "syntax_error"
            actions.append(
                {
                    "action": "manual_fix_required",
                    "note": "Syntax errors are not patched automatically by the offline remediator.",
                }
            )
        elif any(
            r["rule"]
            in {
                "blocked_import",
                "unapproved_import",
                "blocked_name",
                "blocked_call",
                "dangerous_method_call",
                "dunder_escape",
                "format_string_escape",
                "star_import",
                "relative_import",
            }
            for r in rules
        ):
            issue_code = "unsafe_source_manual_review"
            actions.append(
                {
                    "action": "manual_security_review_required",
                    "note": "Blocked security constructs are never auto-rewritten by remediation.",
                }
            )
        elif any(r["rule"] == "missing_entrypoint" for r in rules):
            patch = self._propose_wrapper(source_code)
            if patch is None:
                issue_code = "missing_run_entrypoint"
                actions.append(
                    {
                        "action": "manual_fix_required",
                        "note": "No safe deterministic helper function was found to wrap.",
                    }
                )
            else:
                issue_code = "missing_run_entrypoint"
                patch["version"] = self._next_remediation_version(db, tool)
                patch["test_cases"] = cleaned_tests
                proposed_patch = patch
                actions.append(
                    {
                        "action": "propose_entrypoint_wrapper",
                        "proposed_version": patch["version"],
                        "requires_independent_approval": True,
                        "auto_publish": False,
                    }
                )
        else:
            # Static checks pass (or only non-blocking notes). Verification can be
            # completed offline using deterministic sandboxed tests.
            issue_code = "verification_incomplete"
            actions.append(
                {
                    "action": "resume_independent_verification",
                    "note": "Source passes offline static review; no live AI provider is required.",
                    "requires_independent_approval": True,
                }
            )
            if not cleaned_tests:
                actions.append(
                    {
                        "action": "independent_test_cases_required",
                        "note": "Attach independent test cases before re-verification.",
                    }
                )
        case.issue_code = issue_code
        case.diagnosis = {**plan, "issue_code": issue_code, "rules": rules, "source_hash": source_hash}
        case.proposed_patch = proposed_patch
        case.source_hash_before = source_hash or case.source_hash_before
        case.actions = [*(case.actions or []), *actions]
        if proposed_patch is not None:
            case.status = "patch_proposed"
        elif issue_code in {"verification_incomplete"}:
            case.status = "diagnosed"
        else:
            case.status = "diagnosed"
            case.error_message = "Offline remediation requires manual review; no automatic patch was generated."
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.remediation_diagnosed",
            resource_type="mission30_remediation_case",
            resource_id=case.id,
            details={
                "issue_code": issue_code,
                "patch_proposed": proposed_patch is not None,
                "provider_used": "none",
                "executed_code": False,
            },
        )
        return serialize_remediation_case(case)

    def approve_case(
        self,
        db: Session,
        *,
        principal: Principal,
        case_id: str,
        note: str = "",
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:test")
        case = self._get_case(db, principal, case_id)
        if case.status not in {"patch_proposed", "diagnosed"}:
            raise ConflictError(f"Case in status '{case.status}' is not awaiting approval.")
        if case.issue_code not in {"missing_run_entrypoint", "verification_incomplete"}:
            raise ConflictError(
                f"Case issue '{case.issue_code}' requires manual source review and cannot be approved as-is."
            )
        if case.issue_code == "verification_incomplete":
            tests = list((case.diagnosis or {}).get("test_cases") or [])
            if not tests:
                raise ValidationFailureError(
                    "Attach independent test cases during diagnosis before approving re-verification."
                )
        # Separation of duties: the author of a patch can never approve it, and an
        # AI/agent/system actor can never serve as the human approver.
        if principal.actor_type != "user":
            raise ConflictError("Only an authenticated human admin/operator may approve remediation patches.")
        if principal.actor_id == case.author_id:
            raise ConflictError("Remediation authors cannot approve their own patches.")
        if case.approved_by and case.approved_by == case.author_id:
            raise ConflictError("Invalid prior self-approval detected.")
        case.approved_by = principal.actor_id
        case.status = "approved"
        case.actions = [
            *(case.actions or []),
            {
                "action": "approved_for_application",
                "actor": principal.actor_id,
                "note": note or "Approved for application and independent re-verification.",
                "author_id": case.author_id,
                "author_type": case.author_type,
            },
        ]
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.remediation_approved",
            resource_type="mission30_remediation_case",
            resource_id=case.id,
            details={"issue_code": case.issue_code, "note": note, "author_id": case.author_id},
        )
        return serialize_remediation_case(case)

    def reject_case(
        self,
        db: Session,
        *,
        principal: Principal,
        case_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:test")
        case = self._get_case(db, principal, case_id)
        if case.status in {"verified", "rejected"}:
            raise ConflictError(f"Case in status '{case.status}' cannot be rejected.")
        case.status = "rejected"
        case.error_message = reason or "Rejected during review."
        case.resolved_at = utc_now()
        case.actions = [
            *(case.actions or []),
            {"action": "rejected", "actor": principal.actor_id, "reason": case.error_message},
        ]
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.remediation_rejected",
            resource_type="mission30_remediation_case",
            resource_id=case.id,
            details={"reason": case.error_message},
        )
        return serialize_remediation_case(case)

    def verify_case(
        self,
        db: Session,
        *,
        principal: Principal,
        case_id: str,
        test_cases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:test")
        case = self._get_case(db, principal, case_id)
        if case.status != "approved":
            raise ConflictError(
                f"Case in status '{case.status}' must be independently approved before application/verification."
            )
        if not case.approved_by:
            raise ConflictError("Independent approval evidence is missing.")
        if case.approved_by == case.author_id:
            raise ConflictError("Remediation authors cannot approve their own patches.")
        tool = self._get_temporary_tool(db, principal, case.tool_id)
        submission = self._submission(db, principal, tool, case.submission_id)
        tests = _clean_test_cases(test_cases) if test_cases is not None else list(
            (case.diagnosis or {}).get("test_cases") or []
        )
        if not tests:
            raise ValidationFailureError("Independent test cases are required to verify remediation.")
        active = self._active_version(db, tool)
        old_version = active.version if active is not None else tool.version
        old_source = active.source_code if active is not None and isinstance(active.source_code, str) else ""

        patch = case.proposed_patch or {}
        patch_summary = "No source change; independent verification re-run."
        new_source: str | None = None
        if patch.get("patch_type") == "wrap_entrypoint":
            proposed_source = patch.get("source_code")
            if not isinstance(proposed_source, str) or not proposed_source.strip():
                raise ValidationFailureError("Proposed patch has no source code to apply.")
            new_source = proposed_source
            new_version = str(patch.get("version") or self._next_remediation_version(db, tool))
            if active is not None and active.source_code == new_source:
                new_version = tool.version
            else:
                manifest = {
                    **dict(active.manifest or {} if active is not None else {}),
                    "mission30_remediation_case_id": case.id,
                    "remediation_of_version": old_version,
                }
                self.registry_service.add_version(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    version=new_version,
                    changelog=f"Mission 30 offline remediation case {case.id}: entrypoint wrapper.",
                    source_code=new_source,
                    input_schema=active.input_schema if active is not None else tool.input_schema,
                    output_schema=active.output_schema if active is not None else tool.output_schema,
                    source_revision=active.source_revision if active is not None else "",
                    manifest=manifest,
                    dependencies=list(active.dependencies or []) if active is not None else [],
                    compatibility=dict(active.compatibility or {}) if active is not None else {},
                )
                # The new version must enter Temporary verification from scratch.
                self.state_machine.submit_to_temporary(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    status=TemporaryRegistryStatus.PENDING_VERIFICATION.value,
                    reason="Offline remediation patch applied; full independent re-verification required.",
                    checkpoint_data={
                        "mission30_remediation_case_id": case.id,
                        "previous_version": old_version,
                        "offline_first": True,
                    },
                )
            patch_summary = f"Applied entrypoint wrapper as version {tool.version}."
        submission = self._submission(db, principal, tool, case.submission_id)
        if submission.status not in TEMPORARY_STATUS_GROUP:
            raise ConflictError(
                f"Submission status '{submission.status}' is not eligible for Temporary re-verification."
            )
        if submission.status in PAUSED_STATUSES:
            self.state_machine.resume_submission(
                db,
                principal=principal,
                submission_id=submission.id,
                reason="Offline remediation resumed paused verification.",
            )
            submission = db.get(TemporaryRegistry, submission.id) or submission
        if submission.status != TemporaryRegistryStatus.TESTING_IN_PROGRESS.value:
            # Submission statuses that cannot transition to TESTING_IN_PROGRESS
            # are still validated by the authoritative verification pipeline.
            with contextlib.suppress(ConflictError):
                self.state_machine.mark_testing(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    submission_id=submission.id,
                )
        result = self.state_machine.record_verification(
            db,
            principal=principal,
            submission_id=submission.id,
            test_cases=tests,
            suite_name=f"mission30_remediation_{case.id[:8]}",
        )
        last = (result.get("checkpoint_data") or {}).get("last_verification") or {}
        passed = (
            result.get("registry") == RegistryScope.TEMPORARY.value
            and result.get("status") == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value
        )
        case.attempt_count += 1
        case.verification_run_id = last.get("verification_run_id")
        case.actions = [
            *(case.actions or []),
            {
                "action": "applied_and_independently_verified" if passed else "verification_failed",
                "actor": principal.actor_id,
                "applied_version": tool.version,
                "verification_run_id": case.verification_run_id,
                "outcome": last.get("outcome") or result.get("status"),
                "summary": patch_summary,
                "provider_used": "none",
            },
        ]
        if passed:
            case.status = "verified"
            case.applied_version = tool.version
            verified_source = new_source if patch.get("patch_type") == "wrap_entrypoint" and new_source else old_source
            case.source_hash_after = hashlib.sha256(verified_source.encode("utf-8")).hexdigest()
            case.error_message = None
            case.resolved_at = utc_now()
        else:
            case.status = "failed"
            case.applied_version = tool.version if patch.get("patch_type") == "wrap_entrypoint" else case.applied_version
            case.error_message = result.get("failure_reason") or last.get("outcome") or "Independent re-verification failed."
            case.resolved_at = None
            # Route failed remediation to Quarantine collaboration when possible.
            if (
                tool.registry_scope == RegistryScope.QUARANTINE.value
                and not db.scalar(
                    select(Mission30QuarantineCollaboration).where(
                        Mission30QuarantineCollaboration.tenant_id == principal.tenant_id,
                        Mission30QuarantineCollaboration.tool_id == tool.id,
                        Mission30QuarantineCollaboration.status.in_(["open", "in_review", "patch_proposed"]),
                    )
                )
            ):
                db.add(
                    Mission30QuarantineCollaboration(
                        tenant_id=principal.tenant_id,
                        tool_id=tool.id,
                        submission_id=submission.id,
                        title=f"Quarantine review after failed remediation: {tool.namespace}.{tool.name}",
                        description=case.error_message,
                        severity="high",
                        status="open",
                        test_cases=tests,
                        created_by=principal.actor_id,
                    )
                )
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.remediation_verified" if passed else "mission30.remediation_failed",
            resource_type="mission30_remediation_case",
            resource_id=case.id,
            outcome="success" if passed else "failed",
            details={
                "tool_id": tool.id,
                "applied_version": case.applied_version,
                "verification_run_id": case.verification_run_id,
                "verified": passed,
                "auto_published": False,
            },
        )
        return {**serialize_remediation_case(case), "verification_result": result}
