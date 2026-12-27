"""REST endpoints for the three-registry structure (Global / Temporary / Quarantine)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.deps import get_current_principal
from api.schemas import (
    RegistryNoteRequest,
    RegistryPauseRequest,
    RegistryQuarantineRequest,
    RegistryRejectRequest,
    RegistrySubmitRequest,
    RegistryVerifyRequest,
)
from core.types import Principal
from registry.registries import RegistryStructureService
from storage.database import get_db

router = APIRouter(tags=["Registries"])
registry_structure = RegistryStructureService()


@router.get("/registries/summary")
def registries_summary(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.summary(db, principal=principal)


@router.get("/registries/global")
def registries_global(
    q: str = Query(default=""),
    category: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.list_global(
        db, principal=principal, q=q, category=category, page=page, page_size=page_size
    )


@router.get("/registries/temporary")
def registries_temporary(
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.list_temporary(
        db, principal=principal, status=status, page=page, page_size=page_size
    )


@router.get("/registries/quarantine")
def registries_quarantine(
    category: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.list_quarantine(
        db, principal=principal, category=category, page=page, page_size=page_size
    )


@router.post("/registries/temporary/submit", status_code=201)
def registries_temporary_submit(
    body: RegistrySubmitRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.submit_to_temporary(
        db,
        principal=principal,
        tool_id=body.tool_id,
        status=body.status,
        reason=body.reason,
        ai_provider_checkpoint=body.ai_provider_checkpoint,
        checkpoint_data=body.checkpoint_data,
    )


@router.post("/registries/temporary/{submission_id}/pause")
def registries_temporary_pause(
    submission_id: str,
    body: RegistryPauseRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.pause_submission(
        db,
        principal=principal,
        submission_id=submission_id,
        reason=body.reason,
        provider_checkpoint=body.provider_checkpoint,
        provider_unavailable=body.provider_unavailable,
    )


@router.post("/registries/temporary/{submission_id}/resume")
def registries_temporary_resume(
    submission_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.resume_submission(db, principal=principal, submission_id=submission_id)


@router.post("/registries/temporary/{submission_id}/verify")
def registries_temporary_verify(
    submission_id: str,
    body: RegistryVerifyRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.record_verification(
        db,
        principal=principal,
        submission_id=submission_id,
        passed=body.passed,
        critical_failure=body.critical_failure,
        suspicious=body.suspicious,
        reason=body.reason,
        score=body.score,
        stages_completed=body.stages_completed,
    )


@router.post("/registries/temporary/{submission_id}/publish")
def registries_temporary_publish(
    submission_id: str,
    body: RegistryNoteRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.publish_submission(
        db, principal=principal, submission_id=submission_id, note=body.note
    )


@router.post("/registries/temporary/{submission_id}/reject")
def registries_temporary_reject(
    submission_id: str,
    body: RegistryRejectRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.reject_submission(
        db, principal=principal, submission_id=submission_id, reason=body.reason
    )


@router.post("/registries/quarantine", status_code=201)
def registries_quarantine_tool(
    body: RegistryQuarantineRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.quarantine(
        db,
        principal=principal,
        tool_id=body.tool_id,
        category=body.category,
        reason=body.reason,
    )


@router.post("/registries/quarantine/{tool_id}/release")
def registries_quarantine_release(
    tool_id: str,
    body: RegistryNoteRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return registry_structure.release(db, principal=principal, tool_id=tool_id, note=body.note)
