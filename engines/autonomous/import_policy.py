"""External-agent authorization and ALL ALLOW / ASK auto-import policy.

Only explicitly authorized same-agent connections can be discovered. ALL ALLOW
never bypasses license, provenance, security, functional verification or the
existing backend registry gates; promotion remains blocked unless every
mandatory gate and Admin registry policy is satisfied.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import Principal, UserRole, utc_now
from engines.tool_intelligence.dedup import SemanticDeduplicator
from engines.tool_intelligence.verification import CandidateVerifier
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from registry.registries import RegistryStructureService
from storage.models import (
    Agent,
    AgentDelegation,
    ExternalAgentAuthorization,
    ExternalImportRequest,
    McpConnection,
    Tenant,
    ToolRegistryRecord,
)

POLICY_MODES = {"ask", "all_allow"}
logger = logging.getLogger(__name__)


def _serialize_auth(row: ExternalAgentAuthorization) -> dict[str, Any]:
    return {
        "id": row.id,
        "agent_id": row.agent_id,
        "connection_id": row.connection_id,
        "scopes": row.scopes or [],
        "consent_reference": row.consent_reference,
        "is_revoked": row.is_revoked,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def serialize_import_request(row: ExternalImportRequest) -> dict[str, Any]:
    return {
        "id": row.id,
        "agent_id": row.agent_id,
        "source_type": row.source_type,
        "source_identity": row.source_identity,
        "policy_mode": row.policy_mode,
        "status": row.status,
        "tool_identity": row.tool_identity or {},
        "summary": row.summary or {},
        "tool_id": row.tool_id,
        "verification_run_id": row.verification_run_id,
        "reason": row.reason,
        "decided_by": row.decided_by,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


class ExternalAgentPolicyService:
    def __init__(self) -> None:
        self.verifier = CandidateVerifier()
        self.dedup = SemanticDeduplicator()
        self.registry_structure = RegistryStructureService()

    # ----------------------------------------------------------------- policy
    def get_policy_mode(self, db: Session, *, tenant_id: str) -> str:
        tenant = db.get(Tenant, tenant_id)
        if tenant is None:
            raise NotFoundError("Tenant not found.")
        mode = str((tenant.settings or {}).get("external_agent_import_policy", "ask")).lower()
        return mode if mode in POLICY_MODES else "ask"

    def set_policy_mode(self, db: Session, *, principal: Principal, mode: str) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        mode = str(mode or "").lower()
        if mode not in POLICY_MODES:
            raise ValidationFailureError("policy mode must be 'ask' or 'all_allow'.")
        tenant = db.get(Tenant, principal.tenant_id)
        if tenant is None:
            raise NotFoundError("Tenant not found.")
        settings = dict(tenant.settings or {})
        settings["external_agent_import_policy"] = mode
        tenant.settings = settings
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.import_policy_updated",
            resource_type="tenant",
            resource_id=principal.tenant_id,
            details={"mode": mode},
        )
        db.flush()
        return {"policy_mode": mode}

    # ------------------------------------------------------- same-agent consent
    def authorize_agent_connection(
        self,
        db: Session,
        *,
        principal: Principal,
        agent_id: str,
        connection_id: str,
        scopes: list[str] | None = None,
        consent_reference: str = "",
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "federation:write")
        agent = db.get(Agent, agent_id)
        if agent is None or agent.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Agent '{agent_id}' not found.")
        connection = db.get(McpConnection, connection_id)
        if connection is None or connection.tenant_id != principal.tenant_id:
            raise NotFoundError(f"MCP connection '{connection_id}' not found.")
        if connection.is_revoked or not connection.is_enabled:
            raise ConflictError("MCP connection is disabled or revoked.")
        allowed = sorted({str(s) for s in (scopes or ["tools:discover"]) if str(s).strip()})
        if not allowed:
            raise ValidationFailureError("At least one authorization scope is required.")
        row = db.scalar(
            select(ExternalAgentAuthorization).where(
                ExternalAgentAuthorization.tenant_id == principal.tenant_id,
                ExternalAgentAuthorization.agent_id == agent_id,
                ExternalAgentAuthorization.connection_id == connection_id,
            )
        )
        if row is None:
            row = ExternalAgentAuthorization(
                tenant_id=principal.tenant_id,
                agent_id=agent_id,
                connection_id=connection_id,
                scopes=allowed,
                consent_reference=consent_reference[:240],
                created_by=principal.actor_id,
            )
            db.add(row)
            db.flush()
        else:
            row.scopes = allowed
            row.consent_reference = consent_reference[:240]
            row.is_revoked = False
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.external_agent_authorized",
            resource_type="external_agent_authorization",
            resource_id=row.id,
            details={"agent_id": agent_id, "connection_id": connection_id, "scopes": allowed},
        )
        db.flush()
        return _serialize_auth(row)

    def revoke_authorization(self, db: Session, *, principal: Principal, authorization_id: str) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        row = db.get(ExternalAgentAuthorization, authorization_id)
        if row is None:
            raise NotFoundError("Authorization not found.")
        require_tenant_match(principal, row.tenant_id)
        row.is_revoked = True
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.external_agent_authorization_revoked",
            resource_type="external_agent_authorization",
            resource_id=row.id,
        )
        db.flush()
        return _serialize_auth(row)

    def discover_authorized_tools(
        self,
        db: Session,
        *,
        principal: Principal,
        agent_id: str,
        connection_id: str | None = None,
    ) -> dict[str, Any]:
        """Discover MCP tools and agent-created tools the same agent is authorized for."""
        require_scope(principal, "agents:read")
        agent = db.get(Agent, agent_id)
        if agent is None or agent.tenant_id != principal.tenant_id:
            raise NotFoundError(f"Agent '{agent_id}' not found.")
        auth_stmt = select(ExternalAgentAuthorization).where(
            ExternalAgentAuthorization.tenant_id == principal.tenant_id,
            ExternalAgentAuthorization.agent_id == agent_id,
            ExternalAgentAuthorization.is_revoked.is_(False),
        )
        if connection_id:
            auth_stmt = auth_stmt.where(ExternalAgentAuthorization.connection_id == connection_id)
        authorizations = list(db.scalars(auth_stmt))
        if not authorizations:
            return {
                "agent_id": agent_id,
                "authorized_connections": [],
                "mcp_tools": [],
                "agent_created_tools": [],
                "note": "No same-agent authorization; no discovery or traffic visibility is claimed.",
            }
        connections: list[McpConnection] = []
        for auth in authorizations:
            connection = db.get(McpConnection, auth.connection_id)
            if connection is None or connection.tenant_id != principal.tenant_id:
                continue
            if connection.is_revoked or not connection.is_enabled:
                continue
            connections.append(connection)
        tools: list[dict[str, Any]] = []
        for connection in connections:
            rows = db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                    ToolRegistryRecord.is_revoked.is_(False),
                    (ToolRegistryRecord.source_mcp_server == connection.name)
                    | (ToolRegistryRecord.namespace == f"mcp.{connection.name}"),
                )
            )
            for tool in rows:
                tools.append(
                    {
                        "id": tool.id,
                        "name": tool.name,
                        "namespace": tool.namespace,
                        "source": tool.source,
                        "connection_id": connection.id,
                        "connection_name": connection.name,
                        "trust_status": tool.trust_status,
                        "provenance_source": "external_mcp_connection",
                    }
                )
        agent_tools: list[dict[str, Any]] = []
        delegations = list(
            db.scalars(
                select(AgentDelegation).where(
                    AgentDelegation.tenant_id == principal.tenant_id,
                    AgentDelegation.agent_id == agent_id,
                    AgentDelegation.result_tool_id.is_not(None),
                )
            )
        )
        for delegation in delegations:
            tool = db.get(ToolRegistryRecord, delegation.result_tool_id) if delegation.result_tool_id else None
            if tool is None or tool.tenant_id != principal.tenant_id or tool.is_revoked:
                continue
            agent_tools.append(
                {
                    "id": tool.id,
                    "name": tool.name,
                    "namespace": tool.namespace,
                    "source": tool.source,
                    "delegation_id": delegation.id,
                    "trust_status": tool.trust_status,
                    "provenance_source": "authorized_agent_delegation",
                }
            )
        return {
            "agent_id": agent_id,
            "authorized_connections": [{"id": c.id, "name": c.name} for c in connections],
            "mcp_tools": tools,
            "agent_created_tools": agent_tools,
            "note": "Discovery is limited to explicitly authorized same-agent connections and delegations.",
        }

    # ------------------------------------------------------------ import policy
    def submit_import(
        self,
        db: Session,
        *,
        principal: Principal,
        agent_id: str | None,
        source_type: str,
        source_identity: str,
        candidate: dict[str, Any],
        test_cases: list[dict[str, Any]] | None = None,
        idempotency_key: str | None = None,
        policy_mode: str | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:create")
        if source_type not in {"mcp", "agent", "project"}:
            raise ValidationFailureError("source_type must be one of: mcp, agent, project.")
        if not isinstance(candidate, dict):
            raise ValidationFailureError("candidate must be an object.")
        namespace = str(candidate.get("namespace") or "").strip()
        name = str(candidate.get("name") or "").strip()
        if not namespace or not name:
            raise ValidationFailureError("candidate requires namespace and name.")
        if agent_id:
            agent = db.get(Agent, agent_id)
            if agent is None or agent.tenant_id != principal.tenant_id:
                raise NotFoundError(f"Agent '{agent_id}' not found.")
        mode = (policy_mode or self.get_policy_mode(db, tenant_id=principal.tenant_id)).lower()
        if mode not in POLICY_MODES:
            raise ValidationFailureError("Unsupported import policy mode.")

        canonical_id = str(candidate.get("canonical_id") or f"{namespace}.{name}")
        source_code = candidate.get("source_code")
        code_hash = hashlib.sha256(source_code.encode("utf-8")).hexdigest() if isinstance(source_code, str) else ""
        key = idempotency_key or hashlib.sha256(
            json.dumps(
                {
                    "tenant": principal.tenant_id,
                    "agent": agent_id or "",
                    "source": source_identity,
                    "canonical_id": canonical_id,
                    "code_hash": code_hash,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        existing = db.scalar(
            select(ExternalImportRequest).where(
                ExternalImportRequest.tenant_id == principal.tenant_id,
                ExternalImportRequest.idempotency_key == key,
            )
        )
        if existing is not None:
            return serialize_import_request(existing)

        duplicate = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == principal.tenant_id,
                ToolRegistryRecord.is_benchmark.is_(False),
                (ToolRegistryRecord.canonical_id == canonical_id)
                | ((ToolRegistryRecord.namespace == namespace) & (ToolRegistryRecord.name == name)),
            )
        )
        duplicate_summary: dict[str, Any] = {"existing_tool_id": duplicate.id if duplicate else None}
        if duplicate is not None:
            duplicate_summary["canonical_id"] = duplicate.canonical_id
            duplicate_summary["registry_scope"] = duplicate.registry_scope
            duplicate_summary["proposed_canonical"] = "existing_until_independent_comparison_passes"
        tool_identity = {
            "namespace": namespace,
            "name": name,
            "canonical_id": canonical_id,
            "description": str(candidate.get("description") or "")[:2000],
            "category": str(candidate.get("category") or "custom_ai_tools"),
            "version": str(candidate.get("version") or "1.0.0"),
            "license_spdx": str(candidate.get("license_spdx") or "UNLICENSED"),
            "risk_level": str(candidate.get("risk_level") or "unknown"),
            "source": {"type": source_type, "identity": source_identity, "agent_id": agent_id},
            "capabilities": {
                "input_schema": candidate.get("input_schema") or {},
                "output_schema": candidate.get("output_schema") or {},
            },
            "verification_status": "not_started",
            "duplicate_check": "existing_canonical_present" if duplicate else "new_tool",
        }
        row = ExternalImportRequest(
            tenant_id=principal.tenant_id,
            agent_id=agent_id,
            source_type=source_type,
            source_identity=source_identity[:240],
            policy_mode=mode,
            idempotency_key=key,
            tool_identity=tool_identity,
            candidate=dict(candidate),
            summary={
                "proposed_canonical": "existing" if duplicate else "new_tool",
                "duplicate": duplicate_summary,
                "risk": tool_identity["risk_level"],
                "license": tool_identity["license_spdx"],
                "verification_status": "not_started",
                "auto_promote_allowed": False,
            },
            created_by=principal.actor_id,
        )
        if mode == "all_allow":
            row.status = "submitting"
            db.add(row)
            db.flush()
            self._run_verification(db, principal=principal, row=row, test_cases=test_cases or [])
        else:
            row.status = "pending_user_approval"
            row.reason = "Awaiting user approval under ASK policy; no verification or import before approval."
            db.add(row)
            db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.external_import_submitted",
            resource_type="external_import_request",
            resource_id=row.id,
            details={"mode": mode, "status": row.status, "canonical_id": canonical_id, "source": source_type},
        )
        db.flush()
        return serialize_import_request(row)

    def approve_import(
        self,
        db: Session,
        *,
        principal: Principal,
        request_id: str,
        note: str = "",
        test_cases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        row = db.get(ExternalImportRequest, request_id)
        if row is None:
            raise NotFoundError("Import request not found.")
        require_tenant_match(principal, row.tenant_id)
        if row.status != "pending_user_approval":
            raise ConflictError(f"Import request in status '{row.status}' cannot be approved.")
        row.decided_by = principal.actor_id
        row.decided_at = utc_now()
        row.reason = note or "Approved by user."
        row.status = "submitting"
        db.flush()
        self._run_verification(db, principal=principal, row=row, test_cases=test_cases or [])
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.external_import_approved",
            resource_type="external_import_request",
            resource_id=row.id,
            details={"status": row.status, "tool_id": row.tool_id},
        )
        db.flush()
        return serialize_import_request(row)

    def reject_import(
        self,
        db: Session,
        *,
        principal: Principal,
        request_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        row = db.get(ExternalImportRequest, request_id)
        if row is None:
            raise NotFoundError("Import request not found.")
        require_tenant_match(principal, row.tenant_id)
        if row.status not in {"pending_user_approval", "submitting"}:
            raise ConflictError(f"Import request in status '{row.status}' cannot be rejected.")
        row.status = "rejected"
        row.reason = reason or "Rejected by user."
        row.decided_by = principal.actor_id
        row.decided_at = utc_now()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.external_import_rejected",
            resource_type="external_import_request",
            resource_id=row.id,
            details={"reason": row.reason},
        )
        db.flush()
        return serialize_import_request(row)

    def list_import_requests(
        self,
        db: Session,
        *,
        principal: Principal,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(ExternalImportRequest).where(ExternalImportRequest.tenant_id == principal.tenant_id)
        if status:
            stmt = stmt.where(ExternalImportRequest.status == status)
        rows = db.scalars(stmt.order_by(ExternalImportRequest.created_at.desc()).limit(max(1, min(limit, 500))))
        return [serialize_import_request(r) for r in rows]

    def _run_verification(
        self,
        db: Session,
        *,
        principal: Principal,
        row: ExternalImportRequest,
        test_cases: list[dict[str, Any]],
    ) -> None:
        candidate = dict(row.candidate or {})
        # Imported tools start in the Temporary Registry, never directly Global.
        candidate.setdefault("registry_scope", "temporary")
        source_type = row.source_type if row.source_type in {"agent", "mcp", "project", "imported"} else "imported"
        try:
            run = self.verifier.verify_candidate(
                db,
                principal=principal,
                candidate=candidate,
                test_cases=test_cases,
                subject_type="external_import",
                subject_id=row.id,
                suite_name="external_import_independent_verification",
                register=True,
                persist=True,
            )
        except Exception:  # noqa: BLE001 - keep request evidence and fail closed
            logger.exception(
                "External import verification failed for request_id=%s", row.id
            )
            row.status = "verification_failed"
            row.reason = "Verification failed due to an internal error."
            row.summary = {
                **(row.summary or {}),
                "verification_status": "failed",
                "failure_reason": row.reason,
                "promotion_allowed": False,
            }
            db.flush()
            return
        row.verification_run_id = run.id
        row.tool_id = run.tool_id
        row.summary = {
            **(row.summary or {}),
            "verification_status": "passed" if run.passed else "failed",
            "verification": {
                "run_id": run.id,
                "passed": run.passed,
                "risk_level": run.risk_level,
                "security_summary": run.security_summary or {},
            },
            "source_type": source_type,
            "promotion_allowed": False,
            "promotion_decision": (
                "verified_temporary_awaiting_backend_registry_gates"
                if run.passed
                else "blocked_verification_failed"
            ),
        }
        if run.passed:
            try:
                # Verification registers the candidate privately first. Move it
                # into the Temporary Registry through the backend gate so the
                # reported scope matches the actual registry state.
                self.registry_structure.submit_to_temporary(
                    db,
                    principal=principal,
                    tool_id=run.tool_id,
                    status="READY_FOR_PUBLICATION",
                    reason="Verified in Temporary Registry; Global promotion still requires backend registry gates.",
                )
            except Exception:  # noqa: BLE001 - fail closed with evidence
                logger.exception(
                    "Temporary registry submission failed for request_id=%s tool_id=%s",
                    row.id,
                    run.tool_id,
                )
                row.status = "verification_failed"
                row.reason = "Temporary registry submission failed due to an internal error."
                row.summary = {
                    **(row.summary or {}),
                    "verification_status": "failed",
                    "failure_reason": row.reason,
                    "promotion_allowed": False,
                }
                db.flush()
                return
            row.status = "verified_temporary"
            row.reason = "Verified in Temporary Registry; Global promotion still requires backend registry gates."
        else:
            row.status = "verification_failed"
            row.reason = "Independent verification failed; tool was not imported."
        db.flush()
