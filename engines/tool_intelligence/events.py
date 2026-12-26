"""Transactional platform event outbox with idempotency, retry and dead-letter handling."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.types import utc_now
from engines.tool_intelligence.common import canonical_json, iso, sha256_text
from engines.tool_storage.common import redact_secrets
from storage.models import PlatformEvent

EventHandler = Callable[[PlatformEvent], None]


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {str(k): _scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value[:200]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_secrets(str(value))


class PlatformEventBus:
    """In-process handler registry + database-backed outbox (survives restarts)."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = {}
        self._lock = threading.Lock()

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        with self._lock:
            self._handlers.setdefault(event_type, []).append(handler)

    def unsubscribe(self, event_type: str, handler: EventHandler) -> None:
        with self._lock:
            handlers = self._handlers.get(event_type, [])
            if handler in handlers:
                handlers.remove(handler)

    def _handlers_for(self, event_type: str) -> list[EventHandler]:
        with self._lock:
            return list(self._handlers.get(event_type, [])) + list(self._handlers.get("*", []))

    def publish(
        self,
        db: Session,
        *,
        tenant_id: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
        aggregate_type: str = "",
        aggregate_id: str = "",
        correlation_id: str = "",
        idempotency_key: str | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        event_type = (event_type or "").strip()[:80]
        if not event_type:
            raise ValueError("event_type is required")
        key_source = idempotency_key or f"{tenant_id}:{event_type}:{aggregate_type}:{aggregate_id}:{uuid.uuid4().hex}"
        key = sha256_text(key_source) if len(key_source) > 180 else key_source
        existing = db.scalar(select(PlatformEvent).where(PlatformEvent.idempotency_key == key))
        if existing is not None:
            return {**serialize_event(existing), "duplicate": True}
        event = PlatformEvent(
            tenant_id=tenant_id,
            event_type=event_type,
            aggregate_type=(aggregate_type or "")[:64],
            aggregate_id=(aggregate_id or "")[:80],
            correlation_id=(correlation_id or "")[:64],
            idempotency_key=key,
            payload=_scrub(payload or {}),
            status="pending",
            attempts=0,
            max_attempts=max(1, int(max_attempts)),
            available_at=utc_now(),
        )
        db.add(event)
        db.flush()
        return {**serialize_event(event), "duplicate": False}

    def process_pending(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        limit: int = 100,
        ignore_backoff: bool = False,
    ) -> dict[str, Any]:
        now = utc_now()
        query = select(PlatformEvent).where(PlatformEvent.status == "pending")
        if tenant_id:
            query = query.where(PlatformEvent.tenant_id == tenant_id)
        if not ignore_backoff:
            query = query.where(PlatformEvent.available_at <= now)
        events = list(db.scalars(query.order_by(PlatformEvent.created_at.asc()).limit(max(1, min(limit, 500)))))
        processed = 0
        failed = 0
        dead_lettered = 0
        for event in events:
            event.attempts = int(event.attempts or 0) + 1
            handlers = self._handlers_for(event.event_type)
            try:
                for handler in handlers:
                    handler(event)
            except Exception as exc:  # noqa: BLE001 - failures are persisted for retry/DLQ
                failed += 1
                event.error_message = f"{type(exc).__name__}: {exc}"[:1000]
                if event.attempts >= int(event.max_attempts or 1):
                    event.status = "dead_letter"
                    dead_lettered += 1
                else:
                    event.status = "pending"
                    backoff_seconds = min(2 ** (event.attempts - 1), 60)
                    event.available_at = now + timedelta(seconds=backoff_seconds)
            else:
                processed += 1
                event.status = "processed"
                event.error_message = None
                event.processed_at = utc_now()
            db.flush()
        return {
            "examined": len(events),
            "processed": processed,
            "failed": failed,
            "dead_lettered": dead_lettered,
        }


def serialize_event(event: PlatformEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "tenant_id": event.tenant_id,
        "event_type": event.event_type,
        "aggregate_type": event.aggregate_type,
        "aggregate_id": event.aggregate_id,
        "correlation_id": event.correlation_id,
        "idempotency_key": event.idempotency_key,
        "payload": event.payload or {},
        "status": event.status,
        "attempts": event.attempts,
        "max_attempts": event.max_attempts,
        "error_message": event.error_message,
        "available_at": iso(event.available_at),
        "created_at": iso(event.created_at),
        "processed_at": iso(event.processed_at),
    }


def event_stable_key(*parts: Any) -> str:
    return sha256_text(canonical_json(list(parts)))


event_bus = PlatformEventBus()
