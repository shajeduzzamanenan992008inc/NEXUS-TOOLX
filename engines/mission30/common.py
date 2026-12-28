"""Shared helpers for Mission 30 services."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def system_principal(tenant_id: str, actor_id: str = "mission30.orchestrator") -> Any:
    """Internal least-privilege orchestrator principal (audited as system)."""
    from core.types import Principal, UserRole

    return Principal(
        actor_id=actor_id,
        actor_type="system",
        tenant_id=tenant_id,
        role=UserRole.ADMIN,
        scopes=["*"],
    )
