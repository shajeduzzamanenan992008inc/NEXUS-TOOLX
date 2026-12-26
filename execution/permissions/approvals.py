"""Backend-verified approval checks for privileged or untrusted operations.

Client-supplied boolean flags are never trusted. An operation that requires human
approval must have an approved ``ApprovalRequest`` row in the database for the same
tenant, target, and requesting actor.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from storage.models import ApprovalRequest, User


def has_approved_request(
    db: Session,
    *,
    tenant_id: str,
    action_type: str,
    target_type: str,
    target_id: str,
    requested_by: str,
) -> bool:
    """Return True only when a matching approved ApprovalRequest exists."""
    row = db.scalar(
        select(ApprovalRequest.id)
        .where(
            ApprovalRequest.tenant_id == tenant_id,
            ApprovalRequest.action_type == action_type,
            ApprovalRequest.target_type == target_type,
            ApprovalRequest.target_id == target_id,
            ApprovalRequest.requested_by == requested_by,
            ApprovalRequest.status == "approved",
        )
        .limit(1)
    )
    return row is not None


def get_approver(db: Session, actor_id: str) -> User | None:
    """Resolve a user actor for additional separation-of-duties checks."""
    return db.get(User, actor_id)
