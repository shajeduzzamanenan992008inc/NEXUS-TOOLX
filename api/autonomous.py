"""Authenticated Admin API for the Supreme Autonomous AI Agent System (Mission 29).

All endpoints are restricted to Admin/Operator roles so the user-facing help
chat cannot consume Admin AI credits or gain tool-building, testing,
benchmarking or registry privileges.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.deps import get_current_principal
from core.errors import ValidationFailureError
from core.types import Principal, RegistryScope, UserRole
from engines.autonomous.import_policy import ExternalAgentPolicyService, serialize_import_request
from engines.autonomous.missions import autonomous_mission_service, serialize_mission
from engines.autonomous.providers import ProviderCoordinator
from engines.autonomous.specialists import SPECIALIST_PROFILES
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role
from storage.database import get_db
from storage.models import (
    ExternalAgentAuthorization,
    ExternalImportRequest,
    ToolRegistryRecord,
)

router = APIRouter(prefix="/autonomous", tags=["autonomous-agents"])
provider_coordinator = ProviderCoordinator()
import_policy_service = ExternalAgentPolicyService()


def require_admin_access(principal: Principal = Depends(get_current_principal)) -> Principal:
    require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
    return principal


class ProviderProbeRequest(BaseModel):
    timeout_seconds: float = Field(default=8.0, ge=1.0, le=30.0)


class MissionCreateRequest(BaseModel):
    mission_type: str = Field(min_length=3, max_length=64)
    objective: str = Field(min_length=4, max_length=4000)
    policy: dict[str, Any] = Field(default_factory=dict)
    max_parallel: int = Field(default=1, ge=1, le=4)


class ImportPolicyUpdateRequest(BaseModel):
    mode: str = Field(min_length=3, max_length=24)


class ExternalAuthorizationRequest(BaseModel):
    agent_id: str = Field(min_length=1)
    connection_id: str = Field(min_length=1)
    scopes: list[str] = Field(default_factory=lambda: ["tools:discover"])
    consent_reference: str = ""


class ExternalImportCreateRequest(BaseModel):
    agent_id: str | None = None
    source_type: str = "agent"
    source_identity: str = Field(min_length=1, max_length=240)
    candidate: dict[str, Any]
    test_cases: list[dict[str, Any]] | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)
    policy_mode: str | None = None


class ExternalImportDecisionRequest(BaseModel):
    note: str = ""
    reason: str = ""
    test_cases: list[dict[str, Any]] | None = None


@router.get("/summary")
def autonomous_summary(
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    providers = provider_coordinator.inventory(db, tenant_id=principal.tenant_id)
    scope_counts = {
        scope: int(
            db.scalar(
                select(func.count(ToolRegistryRecord.id)).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                    ToolRegistryRecord.registry_scope == scope,
                )
            )
            or 0
        )
        for scope in (
            RegistryScope.GLOBAL.value,
            RegistryScope.TEMPORARY.value,
            RegistryScope.QUARANTINE.value,
        )
    }
    missions = autonomous_mission_service.list_missions(db, principal=principal, limit=50)
    pending = list(
        db.scalars(
            select(ExternalImportRequest).where(
                ExternalImportRequest.tenant_id == principal.tenant_id,
                ExternalImportRequest.status == "pending_user_approval",
            )
        )
    )
    authorizations = list(
        db.scalars(
            select(ExternalAgentAuthorization).where(
                ExternalAgentAuthorization.tenant_id == principal.tenant_id,
                ExternalAgentAuthorization.is_revoked.is_(False),
            )
        )
    )
    return {
        "specialists": {
            "count": len(SPECIALIST_PROFILES),
            "roles": [{"id": k, "name": v["name"], "task_type": v["task_type"]} for k, v in SPECIALIST_PROFILES.items()],
        },
        "orchestrator": {
            "type": "SupremeCentralOrchestrator",
            "mission_service": "engines.autonomous.missions",
            "specialist_executor": "engines.autonomous.specialists",
            "provider_coordinator": "engines.autonomous.providers",
            "deterministic_specialists_only": True,
            "live_provider_required_for_llm_roles": True,
        },
        "providers": {
            "total": len(providers),
            "live_available": len([p for p in providers if p["available"]]),
            "configured_not_probed": len([p for p in providers if p["configured"] and not p["available"]]),
            "deterministic_non_llm": len([p for p in providers if p["deterministic_fallback_available"]]),
            "inventory": providers,
        },
        "missions": {
            "total": len(missions),
            "running": len([m for m in missions if m["status"] == "running"]),
            "recent": missions[:10],
        },
        "registries": {
            "global": scope_counts[RegistryScope.GLOBAL.value],
            "temporary": scope_counts[RegistryScope.TEMPORARY.value],
            "quarantine": scope_counts[RegistryScope.QUARANTINE.value],
        },
        "pending_import_approvals": [serialize_import_request(r) for r in pending],
        "same_agent_authorizations_active": len(authorizations),
        "import_policy_mode": import_policy_service.get_policy_mode(db, tenant_id=principal.tenant_id),
        "user_dashboard_isolation": {
            "autonomous_endpoints_require_admin_or_operator": True,
            "help_chat_uses_admin_credits": False,
        },
    }


@router.get("/agents")
def autonomous_agents(principal: Principal = Depends(require_admin_access)) -> dict[str, Any]:
    return {
        "count": len(SPECIALIST_PROFILES),
        "specialists": [
            {
                "id": role_id,
                "role": role_id,
                **profile,
            }
            for role_id, profile in SPECIALIST_PROFILES.items()
        ],
    }


@router.get("/providers")
def autonomous_providers(
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inventory = provider_coordinator.inventory(db, tenant_id=principal.tenant_id)
    return {
        "total": len(inventory),
        "live_available": len([p for p in inventory if p["available"]]),
        "deterministic_non_llm": len([p for p in inventory if p["deterministic_fallback_available"]]),
        "providers": inventory,
        "policy": "Configured is not available; only probed healthy live providers are selectable.",
    }


@router.post("/providers/probe")
async def autonomous_provider_probe(
    body: ProviderProbeRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    results = await provider_coordinator.probe_all(
        db, tenant_id=principal.tenant_id, timeout_seconds=body.timeout_seconds
    )
    record_audit(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.actor_id,
        actor_type=principal.actor_type,
        action="autonomous.providers_probed",
        resource_type="tenant",
        resource_id=principal.tenant_id,
        details={"providers": [{"name": r.get("name"), "status": r.get("status")} for r in results]},
    )
    db.commit()
    return {
        "results": results,
        "live_available": len([r for r in results if r.get("healthy") and r.get("is_real_model")]),
        "deterministic_non_llm": len(
            [r for r in results if r.get("status") == "deterministic_fallback"]
        ),
    }


@router.post("/missions")
def autonomous_create_mission(
    body: MissionCreateRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mission = autonomous_mission_service.create_mission(
        db,
        principal=principal,
        mission_type=body.mission_type,
        objective=body.objective,
        policy=body.policy,
        max_parallel=body.max_parallel,
    )
    return serialize_mission(mission)


@router.get("/missions")
def autonomous_list_missions(
    status: str | None = Query(default=None),
    mission_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": autonomous_mission_service.list_missions(
            db, principal=principal, status=status, mission_type=mission_type, limit=limit
        )
    }


@router.get("/missions/{mission_id}")
def autonomous_get_mission(
    mission_id: str,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return serialize_mission(autonomous_mission_service.get_mission(db, principal=principal, mission_id=mission_id))


@router.get("/missions/{mission_id}/tasks")
def autonomous_mission_tasks(
    mission_id: str,
    classification: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=1000),
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tasks = autonomous_mission_service.list_tasks(
        db,
        principal=principal,
        mission_id=mission_id,
        classification=classification,
        status=status,
        limit=limit,
    )
    return {"items": tasks, "count": len(tasks)}


@router.post("/missions/{mission_id}/run")
def autonomous_run_mission(
    mission_id: str,
    resume: bool = Query(default=False),
    max_tasks: int | None = Query(default=None, ge=1, le=1000),
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mission = autonomous_mission_service.run_mission(
        db, principal=principal, mission_id=mission_id, resume=resume, max_tasks=max_tasks
    )
    return serialize_mission(mission)


@router.post("/missions/{mission_id}/cancel")
def autonomous_cancel_mission(
    mission_id: str,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return autonomous_mission_service.cancel_mission(db, principal=principal, mission_id=mission_id)


@router.get("/import-policy")
def autonomous_get_import_policy(
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "policy_mode": import_policy_service.get_policy_mode(db, tenant_id=principal.tenant_id),
        "modes": ["ask", "all_allow"],
        "note": "ALL ALLOW never bypasses security, licensing, provenance, sandbox or backend registry gates.",
    }


@router.put("/import-policy")
def autonomous_set_import_policy(
    body: ImportPolicyUpdateRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = import_policy_service.set_policy_mode(db, principal=principal, mode=body.mode)
    db.commit()
    return result


@router.post("/external/authorizations")
def autonomous_authorize_external_agent(
    body: ExternalAuthorizationRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = import_policy_service.authorize_agent_connection(
        db,
        principal=principal,
        agent_id=body.agent_id,
        connection_id=body.connection_id,
        scopes=body.scopes,
        consent_reference=body.consent_reference,
    )
    db.commit()
    return result


@router.post("/external/authorizations/{authorization_id}/revoke")
def autonomous_revoke_external_agent(
    authorization_id: str,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = import_policy_service.revoke_authorization(db, principal=principal, authorization_id=authorization_id)
    db.commit()
    return result


@router.get("/external/agents/{agent_id}/discover")
def autonomous_discover_external_tools(
    agent_id: str,
    connection_id: str | None = Query(default=None),
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return import_policy_service.discover_authorized_tools(
        db, principal=principal, agent_id=agent_id, connection_id=connection_id
    )


@router.post("/import-requests")
def autonomous_submit_import_request(
    body: ExternalImportCreateRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.policy_mode and body.policy_mode not in {"ask", "all_allow"}:
        raise ValidationFailureError("policy_mode must be 'ask' or 'all_allow'.")
    result = import_policy_service.submit_import(
        db,
        principal=principal,
        agent_id=body.agent_id,
        source_type=body.source_type,
        source_identity=body.source_identity,
        candidate=body.candidate,
        test_cases=body.test_cases,
        idempotency_key=body.idempotency_key,
        policy_mode=body.policy_mode,
    )
    db.commit()
    return result


@router.get("/import-requests")
def autonomous_list_import_requests(
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": import_policy_service.list_import_requests(
            db, principal=principal, status=status, limit=limit
        )
    }


@router.post("/import-requests/{request_id}/approve")
def autonomous_approve_import_request(
    request_id: str,
    body: ExternalImportDecisionRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = import_policy_service.approve_import(
        db,
        principal=principal,
        request_id=request_id,
        note=body.note,
        test_cases=body.test_cases,
    )
    db.commit()
    return result


@router.post("/import-requests/{request_id}/reject")
def autonomous_reject_import_request(
    request_id: str,
    body: ExternalImportDecisionRequest,
    principal: Principal = Depends(require_admin_access),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = import_policy_service.reject_import(
        db, principal=principal, request_id=request_id, reason=body.reason
    )
    db.commit()
    return result
