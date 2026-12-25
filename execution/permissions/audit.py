"""Persistent audit event and security event writers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.logging_utils import correlation_id_var, redact_sensitive
from storage.models import AuditEvent, SecurityEvent


def record_audit(
    db: Session,
    *,
    tenant_id: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str = "",
    actor_type: str = "user",
    outcome: str = "success",
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details=redact_sensitive(details or {}),
        correlation_id=correlation_id_var.get() or "",
    )
    db.add(event)
    db.flush()
    return event


def record_security_event(
    db: Session,
    *,
    tenant_id: str,
    severity: str,
    event_type: str,
    message: str,
    actor_id: str = "",
    target: str = "",
    blocked: bool = True,
    details: dict[str, Any] | None = None,
    commit: bool = True,
) -> SecurityEvent:
    event = SecurityEvent(
        tenant_id=tenant_id,
        severity=severity,
        event_type=event_type,
        actor_id=actor_id,
        target=target,
        blocked=blocked,
        message=message,
        details=redact_sensitive(details or {}),
    )
    db.add(event)
    db.flush()
    if commit:
        # Persist immediately so the security event survives request rollback when
        # the caller raises SecurityViolationError / AuthenticationError.
        db.commit()
    return event
