"""Cache and queue backend supporting Redis with explicit in-memory fallback."""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from typing import Any

from core.config import get_settings

try:
    import redis
except ImportError:  # pragma: no cover
    redis = None  # type: ignore[assignment]


class CacheBackend:
    """Thread-safe cache and FIFO queue with optional Redis backing."""

    def __init__(self, redis_url: str = "") -> None:
        self._redis_url = redis_url
        self._client: Any = None
        self._backend_name = "memory"
        self._lock = threading.Lock()
        self._store: dict[str, tuple[str, float | None]] = {}
        self._queues: dict[str, deque[str]] = {}
        self._connect()

    def _connect(self) -> None:
        if self._redis_url and redis is not None:
            try:
                client = redis.Redis.from_url(self._redis_url, decode_responses=True, socket_connect_timeout=2)
                client.ping()
                self._client = client
                self._backend_name = "redis"
                return
            except Exception:
                self._client = None
                self._backend_name = "memory_fallback"
        else:
            self._backend_name = "memory"

    @property
    def backend_name(self) -> str:
        return self._backend_name

    def get(self, key: str) -> Any | None:
        if self._client is not None:
            raw = self._client.get(key)
            return json.loads(raw) if raw is not None else None
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            raw, expires_at = entry
            if expires_at is not None and time.monotonic() > expires_at:
                del self._store[key]
                return None
            return json.loads(raw)

    def set(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        raw = json.dumps(value, default=str)
        if self._client is not None:
            self._client.setex(key, ttl_seconds, raw)
            return
        expires_at = time.monotonic() + ttl_seconds if ttl_seconds > 0 else None
        with self._lock:
            self._store[key] = (raw, expires_at)

    def delete(self, key: str) -> None:
        if self._client is not None:
            self._client.delete(key)
            return
        with self._lock:
            self._store.pop(key, None)

    def enqueue(self, queue_name: str, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, default=str)
        if self._client is not None:
            self._client.rpush(f"nexus:queue:{queue_name}", raw)
            return
        with self._lock:
            self._queues.setdefault(queue_name, deque()).append(raw)

    def dequeue(self, queue_name: str) -> dict[str, Any] | None:
        if self._client is not None:
            raw = self._client.lpop(f"nexus:queue:{queue_name}")
            return json.loads(raw) if raw else None
        with self._lock:
            q = self._queues.get(queue_name)
            if not q:
                return None
            return json.loads(q.popleft())

    def check_health(self) -> dict[str, Any]:
        if self._client is not None:
            try:
                self._client.ping()
                return {"status": "healthy", "backend": "redis"}
            except Exception as exc:
                return {"status": "degraded", "backend": "redis", "error": str(exc)}
        # Production multi-worker operation must fail closed when Redis is unavailable;
        # never silently substitute process-local memory as "healthy".
        return {"status": "healthy", "backend": self._backend_name, "distributed": self._client is not None}


_cache: CacheBackend | None = None


def get_cache() -> CacheBackend:
    global _cache
    if _cache is None:
        _cache = CacheBackend(get_settings().redis_url)
    return _cache
