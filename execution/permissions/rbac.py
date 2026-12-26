"""RBAC, scoped permissions, tenant isolation, and autonomy-level enforcement."""

from __future__ import annotations

from core.errors import ApprovalRequiredError, AuthorizationError
from core.types import AutonomyLevel, Principal, UserRole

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
