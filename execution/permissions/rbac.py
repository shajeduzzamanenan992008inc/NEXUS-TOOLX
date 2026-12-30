"""RBAC, scoped permissions, tenant isolation, and autonomy-level enforcement."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.errors import ApprovalRequiredError, AuthorizationError
from core.types import AutonomyLevel, Principal, UserRole
from execution.permissions.approvals import has_approved_request

ROLE_DEFAULT_SCOPES: dict[UserRole, list[str]] = {
    UserRole.ADMIN: ["*"],
    UserRole.OPERATOR: [
        "tools:*",
        "collections:*",
        "github:*",
        "agents:*",
        "models:*",
        "memory:*",
        "knowledge:*",
        "research:*",
        "workflows:*",
        "federation:*",
        "approvals:*",
        "evaluations:*",
        "security:read",
        "audit:read",
        "improvements:read",
        "improvements:propose",
    ],
    UserRole.DEVELOPER: [
        "tools:read",
        "tools:create",
        "tools:import",
        "tools:export",
        "tools:restore",
        "tools:manage",
        "tools:execute",
        "tools:test",
        "collections:read",
        "collections:manage",
        "github:read",
        "workflows:*",
        "agents:read",
        "agents:register",
        "agents:run",
        "models:read",
        "models:route",
        "memory:read",
        "memory:write",
        "knowledge:read",
        "knowledge:write",
        "research:read",
        "research:write",
        "reverse_engineering:analyze",
        "engineering:*",
        "evaluations:read",
        "evaluations:run",
        "improvements:read",
        "improvements:propose",
    ],
    UserRole.ANALYST: [
        "tools:read",
        "collections:read",
        "agents:read",
        "models:read",
        "memory:read",
        "memory:write",
        "knowledge:read",
        "knowledge:write",
        "research:*",
        "evaluations:read",
        "audit:read",
    ],
    UserRole.MEMBER: [
        "tools:read",
        "tools:execute",
        "agents:read",
        "models:read",
        "models:route",
        "memory:read",
        "memory:write",
        "knowledge:read",
        "research:read",
        "workflows:read",
    ],
    UserRole.VIEWER: [
        "tools:read",
        "agents:read",
        "models:read",
        "memory:read",
        "knowledge:read",
        "research:read",
        "workflows:read",
        "evaluations:read",
    ],
}


def default_scopes_for_role(role: UserRole) -> list[str]:
    return list(ROLE_DEFAULT_SCOPES.get(role, ROLE_DEFAULT_SCOPES[UserRole.VIEWER]))


def require_scope(principal: Principal, scope: str) -> None:
    if not principal.has_scope(scope):
        raise AuthorizationError(
            f"Missing required permission scope '{scope}'.",
            details={"required_scope": scope, "role": principal.role.value},
        )


def require_role(principal: Principal, allowed_roles: set[UserRole]) -> None:
    if principal.role not in allowed_roles:
        raise AuthorizationError(
            f"Role '{principal.role.value}' is not authorized for this action.",
            details={"allowed_roles": sorted(r.value for r in allowed_roles)},
        )


def require_tenant_match(principal: Principal, target_tenant_id: str) -> None:
    if principal.tenant_id != target_tenant_id:
        raise AuthorizationError("Cross-tenant access denied.")


def enforce_autonomy(
    principal: Principal,
    required_level: AutonomyLevel,
    *,
    action_description: str,
    has_approval: bool = False,
) -> None:
    """Enforce L0–L5 controlled autonomy gates on operations.

    A persisted, backend-verified approval (``has_approval=True`` from an approved
    ApprovalRequest) satisfies a higher required autonomy level; callers must never
    pass this flag directly from client input.
    """
    if principal.autonomy_level.rank < required_level.rank:
        if has_approval:
            return
        raise ApprovalRequiredError(
            f"Action '{action_description}' requires autonomy {required_level.value} or explicit approval "
            f"(current principal level: {principal.autonomy_level.value}).",
            details={
                "required_autonomy": required_level.value,
                "current_autonomy": principal.autonomy_level.value,
            },
        )


# Multi-agent execution is an L4 "multi-step autonomous workflow" activity:
# it consumes budgets across several specialists at once, so it sits one level
# above single-tool execution (L2–L3). A backend-verified ApprovalRequest for
# the same actor/tenant satisfies the level requirement.
MULTI_AGENT_REQUIRED_AUTONOMY = AutonomyLevel.L4


def require_multi_agent(db: Session, principal: Principal, *, task_id: str) -> bool:
    """Shared authorization gate for every multi-agent execution entry point.

    Enforces, in order: the ``agents:run`` scope, then the L4 autonomy level,
    unless the tenant has a persisted, backend-verified approval pre-authorizing
    this actor for multi-agent runs. Returns whether an approval was present so
    callers can record the same decision in their audit trail (``task_id`` is the
    execution record id). Failing any gate raises — never returns.
    """
    require_scope(principal, "agents:run")
    approved = has_approved_request(
        db,
        tenant_id=principal.tenant_id,
        action_type="multi_agent_run",
        target_type="multi_agent_policy",
        target_id=principal.actor_id,
        requested_by=principal.actor_id,
    )
    enforce_autonomy(
        principal,
        MULTI_AGENT_REQUIRED_AUTONOMY,
        action_description=f"multi_agent_run:{task_id}",
        has_approval=approved,
    )
    return approved


# ── Agent identity lifecycle enforcement ──────────────────────────────────────
# Called from _validate_active_principal and the MCP token verifier; fail-closed
# on every agent state boundary so that missing, deleted, disabled, revoked, or
# cross-tenant agents cannot silently pass authorization.


def validate_agent_identity(db: Session, agent: object | None, principal: Principal) -> None:
    """Fail-closed agent identity lifecycle check (MEDIUM finding, Mission 33.1).

    Raises AuthorizationError on any of:
      - agent row absent (missing/deleted identity)
      - agent status not "active" (inactive or revoked states)
      - revoked flag set
      - cross-tenant agent (principal and agent differ in tenant_id)

    A token must always be backed by a live, same-tenant, active agent identity;
    unknown lifecycle states fail closed.
    """
    if agent is None:
        raise AuthorizationError("Agent identity not found; principal is not authorized.")
    if agent.status != "active":
        raise AuthorizationError(f"Agent is not active (status='{agent.status}'); access denied.")
    if getattr(agent, "revoked", False):
        raise AuthorizationError("Agent has been revoked; access denied.")
    if agent.tenant_id != principal.tenant_id:
        raise AuthorizationError("Cross-tenant agent access denied.")
