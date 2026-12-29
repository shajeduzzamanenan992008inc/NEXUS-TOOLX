"""Admin policy configuration endpoints for MCP gateway rate limiting."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.deps import get_current_principal
from core.types import Principal, UserRole
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role
from integrations.rate_limit import (
    get_mcp_rate_limiter,
    load_policy,
    save_policy,
    validate_policy_document,
)
from storage.database import get_db

router = APIRouter(tags=["MCP Rate Limits"])


class RateLimitPolicyUpdate(BaseModel):
    policy: dict[str, Any]


@router.get("/admin/rate-limits")
def get_rate_limits(
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
    policy, meta = load_policy()
    limiter = get_mcp_rate_limiter()
    return {
        "policy": policy.to_dict(),
        "source": meta.get("source", ""),
        "policy_error": meta.get("error", ""),
        "backend": limiter.backend_status(),
    }


@router.put("/admin/rate-limits")
def update_rate_limits(
    body: RateLimitPolicyUpdate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(principal, {UserRole.ADMIN})
    previous, _ = load_policy()
    validated = validate_policy_document(body.policy)
    saved = save_policy(validated)
    record_audit(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.actor_id,
        action="mcp.rate_limit_policy.update",
        resource_type="mcp_rate_limit_policy",
        resource_id="policy",
        details={
            "previous": previous.to_dict(),
            "updated": saved,
            "backend": get_mcp_rate_limiter().backend_status(),
        },
    )
    db.flush()
    return {
        "policy": saved,
        "active": saved,
        "message": "MCP rate limit policy updated.",
    }
