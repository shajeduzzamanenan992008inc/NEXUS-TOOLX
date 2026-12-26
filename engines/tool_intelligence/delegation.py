"""DELEGATE_TO_AGENT protocol — local-first agent delegation with independent verification."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import Principal, TOOL_CATEGORIES, ToolSource, TrustStatus, utc_now
from engines.tool_intelligence.common import (
    canonical_capability,
    canonical_json,
    iso,
    sha256_text,
    slug_identifier,
)
from engines.tool_intelligence.events import event_bus
from engines.tool_intelligence.templates import build_template_plan, get_template, rank_templates
from engines.tool_intelligence.verification import CandidateVerifier
from engines.tool_storage.common import SOURCE_RESTRICTED_LICENSES
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.sandbox.static_analyzer import ALLOWED_IMPORTS
from storage.models import AgentDelegation, GenerationTask, ToolRegistryRecord

DELEGATION_PROTOCOL = "NEXUS_TOOL_DELEGATION_V1"
_DELEGATION_ENTRYPOINT = "def run(params: dict) -> dict"


def _public_request(payload: dict[str, Any]) -> dict[str, Any]:
    public = {k: v for k, v in (payload or {}).items() if not str(k).startswith("_")}
    tests = (payload or {}).get("_verification_tests") or []
    public["verification"] = {
        "independent": True,
        "test_cases_count": len(tests),
        "test_cases_withheld": True,
        "note": "Platform test cases are withheld from the delegated agent and are never replaced by self-reported tests.",
    }
    return public


def serialize_delegation(delegation: AgentDelegation) -> dict[str, Any]:
    payload = delegation.request_payload or {}
    return {
        "id": delegation.id,
        "tenant_id": delegation.tenant_id,
        "task_id": delegation.task_id,
        "agent_id": delegation.agent_id,
        "protocol": delegation.protocol,
        "capability": delegation.capability,
        "canonical_id": str(payload.get("canonical_id") or ""),
        "status": delegation.status,
        "request": _public_request(payload),
        "response_payload": delegation.response_payload,
        "submission_hash": delegation.submission_hash,
        "verification_run_id": delegation.verification_run_id,
        "result_tool_id": delegation.result_tool_id,
        "error_message": delegation.error_message,
        "attempts": delegation.attempts,
        "max_attempts": delegation.max_attempts,
        "deadline_at": iso(delegation.deadline_at),
        "created_at": iso(delegation.created_at),
        "updated_at": iso(delegation.updated_at),
    }


class AgentDelegationService:
    """Creates delegated tool requests and verifies submitted candidates."""

    def __init__(self) -> None:
        self.verifier = CandidateVerifier()

    # ---------------------------------------------------------------- creation
    def create_delegation(
        self,
        db: Session,
        *,
        principal: Principal,
        capability: str,
        objective: str = "",
        category: str = "custom_ai_tools",
        task_id: str | None = None,
        test_cases: list[dict[str, Any]] | None = None,
        namespace: str = "",
        tool_name: str = "",
        canonical_id: str = "",
        version: str = "",
        agent_id: str | None = None,
        max_attempts: int = 3,
        deadline_seconds: int = 3600,
    ) -> AgentDelegation:
        require_scope(principal, "tools:create")
        capability = (capability or "").strip()
        if len(capability) < 2:
            raise ValidationFailureError("capability is required (min 2 characters).")
        objective = (objective or capability).strip()[:4000]
        cap_key = canonical_capability(capability)
        canonical = (canonical_id or f"capability.{cap_key}")[:320]
        namespace = (namespace or "agent_delegated").strip()[:160]
        tool_name = (tool_name or slug_identifier(cap_key)).strip()[:160]
        category = category if category in TOOL_CATEGORIES else "custom_ai_tools"

        ranked = rank_templates(capability, objective, category if category != "custom_ai_tools" else None)
        hint_template = ranked[0][1] if ranked else None
        hint_score = ranked[0][0] if ranked else 0.0
        tests = [dict(case) for case in (test_cases or []) if isinstance(case, dict)]
        suggested_input_schema: dict[str, Any] | None = None
        suggested_output_schema: dict[str, Any] | None = None
        if not tests and hint_template is not None:
            plan = build_template_plan(hint_template, capability=capability, objective=objective, category=category if category != "custom_ai_tools" else None)
            tests = plan["test_cases"]
            suggested_input_schema = plan["input_schema"]
            suggested_output_schema = plan["output_schema"]
        elif hint_template is not None:
            suggested_input_schema = hint_template["input_schema"]
            suggested_output_schema = hint_template["output_schema"]

        payload: dict[str, Any] = {
            "protocol": DELEGATION_PROTOCOL,
            "protocol_version": "1.0",
            "message_type": "tool_delegation_request",
            "capability": capability[:200],
            "objective": objective,
            "category": category,
            "canonical_id": canonical,
            "namespace_hint": namespace,
            "tool_name_hint": tool_name,
            "version_hint": version,
            "entrypoint": _DELEGATION_ENTRYPOINT,
            "suggested_input_schema": suggested_input_schema,
            "suggested_output_schema": suggested_output_schema,
            "sandbox_constraints": {
                "language": "python",
                "allowed_imports": sorted(ALLOWED_IMPORTS),
                "filesystem_access": False,
                "network_access": False,
                "process_spawning": False,
                "must_return_json_object": True,
                "timeout_seconds": 15.0,
                "memory_limit_mb": 256,
            },
            "response_format": {
                "protocol": DELEGATION_PROTOCOL,
                "candidate": {
                    "namespace": "string",
                    "name": "string",
                    "description": "string",
                    "category": "one of the 25 supported tool categories",
                    "version": "semver",
                    "source_code": "Python source defining run(params)",
                    "input_schema": "JSON Schema object",
                    "output_schema": "JSON Schema object",
                    "license_spdx": "optional SPDX license id",
                },
                "reported_tests": "optional and UNTRUSTED; platform will ignore it",
            },
            "verification_policy": {
                "independent_verification_required": True,
                "never_auto_activate": True,
                "agent_reported_tests_trusted": False,
            },
            "_verification_tests": tests,
            "_template_hint": hint_template["name"] if hint_template and hint_score > 0 else None,
        }
        deadline = utc_now() + timedelta(seconds=max(10, min(int(deadline_seconds), 7 * 24 * 3600)))
        delegation = AgentDelegation(
            tenant_id=principal.tenant_id,
            task_id=task_id,
            agent_id=agent_id,
            protocol=DELEGATION_PROTOCOL,
            capability=capability[:200],
            request_payload=payload,
            status="pending",
            attempts=0,
            max_attempts=max(1, min(int(max_attempts), 10)),
            deadline_at=deadline,
        )
        db.add(delegation)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.delegation_created",
            resource_type="agent_delegation",
            resource_id=delegation.id,
            details={
                "capability": capability,
                "canonical_id": canonical,
                "task_id": task_id,
                "protocol": DELEGATION_PROTOCOL,
                "independent_test_cases": len(tests),
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="delegation.created",
            aggregate_type="agent_delegation",
            aggregate_id=delegation.id,
            idempotency_key=f"delegation:{delegation.id}:created",
            payload={"delegation_id": delegation.id, "capability": capability, "canonical_id": canonical},
        )
        db.flush()
        return delegation

    # ----------------------------------------------------------------- submits
    def submit_response(
        self,
        db: Session,
        *,
        principal: Principal,
        delegation_id: str,
        response_payload: dict[str, Any],
    ) -> AgentDelegation:
        require_scope(principal, "tools:create")
        delegation = self.get_delegation(db, principal=principal, delegation_id=delegation_id)
        if delegation.status == "verified":
            raise ConflictError("Delegation has already been verified and registered.")
        if delegation.status == "cancelled":
            raise ValidationFailureError("Delegation has been cancelled.")
        if not isinstance(response_payload, dict):
            raise ValidationFailureError("Delegation response must be a JSON object.")
        size = len(canonical_json(response_payload))
        if size > 2_000_000:
            raise ValidationFailureError("Delegation response exceeds maximum size (2 MB).")
        now = utc_now()
        if delegation.deadline_at is not None:
            deadline = delegation.deadline_at
            if deadline.tzinfo is None and now.tzinfo is not None:
                deadline = deadline.replace(tzinfo=now.tzinfo)
            if now > deadline:
                delegation.status = "expired"
                delegation.error_message = "Delegation deadline passed before submission."
                db.flush()
                raise ValidationFailureError("Delegation deadline passed before submission.")
        if int(delegation.attempts or 0) >= int(delegation.max_attempts or 1):
            raise ValidationFailureError("Delegation maximum submission attempts exceeded.")

        protocol = str(response_payload.get("protocol") or "")
        if protocol != DELEGATION_PROTOCOL:
            delegation.attempts = int(delegation.attempts or 0) + 1
            delegation.status = "rejected"
            delegation.error_message = f"Unsupported or missing delegation protocol '{protocol}'."
            db.flush()
            raise ValidationFailureError(
                f"Delegation response must declare protocol '{DELEGATION_PROTOCOL}'.",
                details={"expected_protocol": DELEGATION_PROTOCOL},
            )

        delegation.attempts = int(delegation.attempts or 0) + 1
        delegation.submission_hash = sha256_text(canonical_json(response_payload))
        delegation.response_payload = response_payload
        request = delegation.request_payload or {}
        tests = request.get("_verification_tests") or []
        category = request.get("category") if request.get("category") in TOOL_CATEGORIES else "custom_ai_tools"

        raw_candidate: dict[str, Any] = {}
        if isinstance(response_payload.get("candidate"), dict):
            raw_candidate = dict(response_payload["candidate"])
        elif isinstance(response_payload.get("manifest"), dict):
            raw_candidate = dict(response_payload["manifest"])
        else:
            raw_candidate = {k: v for k, v in response_payload.items() if k not in {"protocol", "reported_tests", "test_results", "agent_tests", "self_reported_tests", "delegation_id"}}

        license_spdx = str(raw_candidate.get("license_spdx") or "UNLICENSED").upper()
        if license_spdx in SOURCE_RESTRICTED_LICENSES:
            delegation.status = "rejected"
            delegation.error_message = "Restricted/proprietary license submissions require explicit permission and are not accepted."
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="tool_intelligence.delegation_rejected",
                resource_type="agent_delegation",
                resource_id=delegation.id,
                outcome="rejected",
                details={"reason": "restricted_license", "license_spdx": license_spdx},
            )
            db.flush()
            return delegation

        canonical = str(request.get("canonical_id") or raw_candidate.get("canonical_id") or f"capability.{canonical_capability(delegation.capability)}")[:320]
        namespace = str(raw_candidate.get("namespace") or request.get("namespace_hint") or "agent_delegated")[:160]
        base_name = str(raw_candidate.get("name") or request.get("tool_name_hint") or slug_identifier(canonical_capability(delegation.capability)))[:160]
        candidate_name = base_name
        suffix = 1
        while db.scalar(
            select(ToolRegistryRecord.id).where(
                ToolRegistryRecord.tenant_id == principal.tenant_id,
                ToolRegistryRecord.registry_scope == "personal",
                ToolRegistryRecord.namespace == namespace,
                ToolRegistryRecord.name == candidate_name,
            )
        ):
            suffix += 1
            candidate_name = f"{base_name[:140]}_{suffix}"

        existing_impls = int(
            db.scalar(
                select(func.count(ToolRegistryRecord.id)).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.canonical_id == canonical,
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
            or 0
        )
        version = str(raw_candidate.get("version") or request.get("version_hint") or f"1.0.{existing_impls}")
        candidate: dict[str, Any] = {
            "namespace": namespace,
            "name": candidate_name,
            "description": str(raw_candidate.get("description") or request.get("objective") or delegation.capability)[:2000],
            "category": str(raw_candidate.get("category") or category),
            "version": version,
            "source_type": "agent_generated",
            "source_code": raw_candidate.get("source_code") or "",
            "input_schema": raw_candidate.get("input_schema") or request.get("suggested_input_schema") or {"type": "object", "properties": {}, "additionalProperties": True},
            "output_schema": raw_candidate.get("output_schema") or request.get("suggested_output_schema") or {"type": "object"},
            "dependencies": raw_candidate.get("dependencies") or [],
            "permissions": raw_candidate.get("permissions") or [
                {"permission": "compute:pure", "risk_level": "low", "required_autonomy": "L2", "justification": "agent-delegated sandbox tool"}
            ],
            "tags": raw_candidate.get("tags") or ["agent_generated", "delegated"],
            "license_spdx": license_spdx if license_spdx else "UNLICENSED",
            "canonical_id": canonical,
            "origin_ref": f"delegation:{delegation.id}:attempt:{delegation.attempts}",
            "source_repository": str(raw_candidate.get("source_repository") or ""),
            "source_mcp_server": str(raw_candidate.get("source_mcp_server") or ""),
            "original_tool_id": str(raw_candidate.get("original_tool_id") or ""),
            "runtime_requirements": raw_candidate.get("runtime_requirements") or {},
            "author": str(raw_candidate.get("author") or f"agent:{delegation.agent_id or 'delegated'}"),
            # Preserve (but never trust) self-reported test claims for audit only.
            "reported_tests": response_payload.get("reported_tests") or response_payload.get("test_results") or [],
        }
        verification = self.verifier.verify_candidate(
            db,
            principal=principal,
            candidate=candidate,
            test_cases=tests,
            subject_type="agent_delegation",
            subject_id=delegation.id,
            task_id=delegation.task_id,
            delegation_id=delegation.id,
            suite_name=f"delegated_{delegation.id[:8]}",
            register=False,
            source_override=ToolSource.AGENT_GENERATED,
        )
        delegation.verification_run_id = verification.id
        if not verification.passed:
            delegation.status = "rejected"
            delegation.error_message = "; ".join((verification.report or {}).get("failure_reasons", [])[:4]) or "Independent verification failed."
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="tool_intelligence.delegation_verification_failed",
                resource_type="agent_delegation",
                resource_id=delegation.id,
                outcome="failed",
                details={
                    "verification_run_id": verification.id,
                    "attempts": delegation.attempts,
                    "risk_level": verification.risk_level,
                },
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="delegation.rejected",
                aggregate_type="agent_delegation",
                aggregate_id=delegation.id,
                idempotency_key=f"delegation:{delegation.id}:rejected:{delegation.attempts}",
                payload={"delegation_id": delegation.id, "verification_run_id": verification.id},
            )
            db.flush()
            return delegation

        # Verification passed: register at VERIFIED trust, but NEVER activate.
        try:
            tool = self.verifier.register_verified_candidate(
                db,
                principal=principal,
                candidate=candidate,
                manifest={
                    "namespace": candidate["namespace"],
                    "name": candidate["name"],
                    "description": candidate["description"],
                    "category": candidate["category"],
                    "version": candidate["version"],
                    "input_schema": candidate["input_schema"],
                    "output_schema": candidate["output_schema"],
                    "source_code": candidate["source_code"],
                    "dependencies": candidate["dependencies"],
                    "permissions": candidate["permissions"],
                    "license_spdx": candidate["license_spdx"],
                    "canonical_id": candidate["canonical_id"],
                    "tags": candidate["tags"],
                },
                verification=verification,
                source=ToolSource.AGENT_GENERATED,
                suite_name=f"delegated_{delegation.id[:8]}",
                test_cases=tests,
            )
        except Exception as exc:  # noqa: BLE001
            delegation.status = "rejected"
            delegation.error_message = f"Registration failed after verification: {type(exc).__name__}: {exc}"[:1000]
            db.flush()
            return delegation

        delegation.status = "verified"
        delegation.result_tool_id = tool.id
        delegation.error_message = None

        if delegation.task_id:
            task = db.get(GenerationTask, delegation.task_id)
            if task is not None and task.tenant_id == principal.tenant_id:
                task.status = "completed"
                task.result_tool_id = tool.id
                task.error_message = None
                prior = dict(task.result or {})
                prior.update(
                    {
                        "decision": "delegated_verified",
                        "delegation_id": delegation.id,
                        "verification_run_id": verification.id,
                        "tool_id": tool.id,
                        "canonical_id": tool.canonical_id,
                        "trust_status": tool.trust_status,
                        "execution_status": tool.execution_status,
                        "activation_required": True,
                        "auto_activated": False,
                    }
                )
                task.result = prior

        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool_intelligence.delegation_verified",
            resource_type="agent_delegation",
            resource_id=delegation.id,
            details={
                "tool_id": tool.id,
                "canonical_id": tool.canonical_id,
                "verification_run_id": verification.id,
                "auto_activated": False,
                "trust_status": tool.trust_status,
                "execution_status": tool.execution_status,
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="delegation.verified",
            aggregate_type="agent_delegation",
            aggregate_id=delegation.id,
            idempotency_key=f"delegation:{delegation.id}:verified",
            payload={
                "delegation_id": delegation.id,
                "tool_id": tool.id,
                "canonical_id": tool.canonical_id,
                "auto_activated": False,
            },
        )
        db.flush()
        return delegation

    def simulate_local(
        self,
        db: Session,
        *,
        principal: Principal,
        delegation_id: str,
        candidate_override: dict[str, Any] | None = None,
    ) -> AgentDelegation:
        """Produce a local deterministic agent response without any network call."""
        delegation = self.get_delegation(db, principal=principal, delegation_id=delegation_id)
        if delegation.status == "verified":
            raise ConflictError("Delegation has already been verified.")
        if candidate_override is not None:
            response = {
                "protocol": DELEGATION_PROTOCOL,
                "delegation_id": delegation.id,
                "candidate": candidate_override,
                "reported_tests": [{"name": "agent_claimed", "ok": True}],
            }
            return self.submit_response(db, principal=principal, delegation_id=delegation.id, response_payload=response)
        request = delegation.request_payload or {}
        template_name = request.get("_template_hint")
        template = get_template(str(template_name)) if template_name else None
        if template is None:
            ranked = rank_templates(delegation.capability, str(request.get("objective") or ""))
            if ranked:
                template = ranked[0][1]
        if template is None:
            raise ValidationFailureError("No deterministic local template matches this delegation; submit a candidate explicitly.")
        category = request.get("category") if request.get("category") in TOOL_CATEGORIES else None
        plan = build_template_plan(
            template,
            capability=delegation.capability,
            objective=str(request.get("objective") or ""),
            category=category,
        )
        candidate = {
            "namespace": request.get("namespace_hint") or "agent_delegated",
            "name": request.get("tool_name_hint") or slug_identifier(canonical_capability(delegation.capability)),
            "description": plan["description"],
            "category": plan["category"],
            "version": request.get("version_hint") or "",
            "source_code": plan["source_code"],
            "input_schema": plan["input_schema"],
            "output_schema": plan["output_schema"],
            "license_spdx": "MIT",
            "tags": ["agent_generated", "delegated", "locally_simulated"],
            "author": "local_deterministic_agent_simulation",
        }
        response = {
            "protocol": DELEGATION_PROTOCOL,
            "delegation_id": delegation.id,
            "candidate": candidate,
            "reported_tests": [{"name": case.get("name", "case"), "ok": True} for case in plan["test_cases"]],
        }
        return self.submit_response(db, principal=principal, delegation_id=delegation.id, response_payload=response)

    def cancel_delegation(self, db: Session, *, principal: Principal, delegation_id: str) -> AgentDelegation:
        require_scope(principal, "tools:create")
        delegation = self.get_delegation(db, principal=principal, delegation_id=delegation_id)
        if delegation.status == "verified":
            raise ConflictError("Verified delegations cannot be cancelled.")
        delegation.status = "cancelled"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool_intelligence.delegation_cancelled",
            resource_type="agent_delegation",
            resource_id=delegation.id,
        )
        db.flush()
        return delegation

    def get_delegation(self, db: Session, *, principal: Principal, delegation_id: str) -> AgentDelegation:
        delegation = db.get(AgentDelegation, delegation_id)
        if delegation is None:
            raise NotFoundError(f"Delegation '{delegation_id}' not found.")
        require_tenant_match(principal, delegation.tenant_id)
        return delegation

    def list_delegations(self, db: Session, *, principal: Principal, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(AgentDelegation).where(AgentDelegation.tenant_id == principal.tenant_id)
        if status:
            stmt = stmt.where(AgentDelegation.status == status)
        rows = db.scalars(stmt.order_by(AgentDelegation.created_at.desc()).limit(max(1, min(limit, 200))))
        return [serialize_delegation(row) for row in rows]
