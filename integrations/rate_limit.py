"""MCP gateway rate limiting with trusted identity, concurrency control, and
Redis/Valkey distributed coordination.

Enforcement happens in two places so every MCP transport and every execution
route is covered:

* HTTP middleware wraps the Streamable HTTP Starlette app and returns a real
  HTTP 429 with a ``Retry-After`` header for every MCP request.
* Every registered MCP tool wrapper enforces the same limits for stdio /
  direct in-process calls. When the HTTP middleware has already enforced a
  request, a context variable marks the checked tool so the call is not
  counted twice.

Identity comes only from the verified ``Principal`` produced by NEXUS
authentication (JWT, API key, or explicit local stdio context). Client
supplied headers such as ``X-User-Id``, ``X-Agent-Id``, ``X-Forwarded-For``
or ``Mcp-Session-Id`` are never used as identity.

The policy is admin-configurable through ``config/mcp_rate_limits.json`` and
``/api/v1/admin/rate-limits``. Denials are written to the security event
audit trail. Redis/Valkey is used atomically through a Lua script; when it is
configured but unavailable the limiter fails closed in production and can use
the process-local store only when the policy explicitly allows it outside
production.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.config import get_settings
from core.errors import AuthenticationError, RateLimitExceededError, ValidationFailureError
from core.types import Principal

logger = logging.getLogger(__name__)

DEFAULT_POLICY_PATH = Path("config/mcp_rate_limits.json")

# Headers that must never influence rate-limit identity.
UNTRUSTED_IDENTITY_HEADERS = (
    "x-user-id",
    "x-agent-id",
    "x-tenant-id",
    "x-session-id",
    "mcp-session-id",
    "x-forwarded-for",
    "x-real-ip",
    "forwarded",
    "x-api-key",
)

DEFAULT_POLICY: dict[str, Any] = {
    "enabled": True,
    "window_seconds": 60,
    "per_user": 300,
    "per_agent": 300,
    "per_session": 180,
    "per_tool": 120,
    "global_limit": 1200,
    "burst_multiplier": 1.0,
    "max_concurrent_per_user": 8,
    "max_concurrent_global": 32,
    "lease_seconds": 30,
    # "memory" allows a clearly flagged process-local fallback outside production.
    # "fail_closed" refuses requests when Redis/Valkey is unavailable.
    "fallback_mode": "memory",
    "audit_denials": True,
}

_INT_FIELDS = (
    "window_seconds",
    "per_user",
    "per_agent",
    "per_session",
    "per_tool",
    "global_limit",
    "max_concurrent_per_user",
    "max_concurrent_global",
    "lease_seconds",
)


@dataclass(frozen=True)
class RateLimitPolicy:
    enabled: bool = True
    window_seconds: int = 60
    per_user: int = 300
    per_agent: int = 300
    per_session: int = 180
    per_tool: int = 120
    global_limit: int = 1200
    burst_multiplier: float = 1.0
    max_concurrent_per_user: int = 8
    max_concurrent_global: int = 32
    lease_seconds: int = 30
    fallback_mode: str = "memory"
    audit_denials: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "window_seconds": self.window_seconds,
            "per_user": self.per_user,
            "per_agent": self.per_agent,
            "per_session": self.per_session,
            "per_tool": self.per_tool,
            "global_limit": self.global_limit,
            "burst_multiplier": self.burst_multiplier,
            "max_concurrent_per_user": self.max_concurrent_per_user,
            "max_concurrent_global": self.max_concurrent_global,
            "lease_seconds": self.lease_seconds,
            "fallback_mode": self.fallback_mode,
            "audit_denials": self.audit_denials,
        }


def validate_policy_document(data: Any) -> dict[str, Any]:
    """Validate and normalize an admin policy document. Raises on invalid input."""
    if not isinstance(data, dict):
        raise ValidationFailureError("Rate limit policy must be a JSON object.")
    unknown = sorted(set(data) - set(DEFAULT_POLICY))
    if unknown:
        raise ValidationFailureError(
            "Rate limit policy has unknown fields.", details={"unknown_fields": unknown}
        )
    merged = dict(DEFAULT_POLICY)
    merged.update({key: value for key, value in data.items() if key in DEFAULT_POLICY})
    if not isinstance(merged["enabled"], bool):
        raise ValidationFailureError("'enabled' must be true or false.")
    if not isinstance(merged["audit_denials"], bool):
        raise ValidationFailureError("'audit_denials' must be true or false.")
    for field_name in _INT_FIELDS:
        value = merged[field_name]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationFailureError(f"'{field_name}' must be an integer.")
        if value < 1:
            raise ValidationFailureError(f"'{field_name}' must be at least 1.")
    multiplier = merged["burst_multiplier"]
    if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
        raise ValidationFailureError("'burst_multiplier' must be a number.")
    if float(multiplier) < 1.0 or float(multiplier) > 20.0:
        raise ValidationFailureError("'burst_multiplier' must be between 1.0 and 20.0.")
    merged["burst_multiplier"] = float(multiplier)
    if merged["fallback_mode"] not in {"memory", "fail_closed"}:
        raise ValidationFailureError("'fallback_mode' must be 'memory' or 'fail_closed'.")
    if merged["max_concurrent_global"] < merged["max_concurrent_per_user"]:
        raise ValidationFailureError(
            "'max_concurrent_global' must be greater than or equal to 'max_concurrent_per_user'."
        )
    return merged


def _policy_path() -> Path:
    settings = get_settings()
    custom = getattr(settings, "mcp_rate_limit_policy_file", "") or ""
    raw = custom.strip() or str(DEFAULT_POLICY_PATH)
    return Path(raw)


_POLICY_LOCK = threading.RLock()
_POLICY_CACHE: dict[str, Any] | None = None
_POLICY_STAMP: tuple[str, int, int] | None = None
_POLICY_SOURCE: str = ""
_POLICY_ERROR: str = ""


def load_policy() -> tuple[RateLimitPolicy, dict[str, Any]]:
    """Load the active policy, re-reading the file when it changes on disk.

    An invalid file never disables enforcement: the safe built-in defaults are
    used and the load error is reported.
    """
    global _POLICY_CACHE, _POLICY_STAMP, _POLICY_SOURCE, _POLICY_ERROR
    path = _policy_path()
    settings = get_settings()
    with _POLICY_LOCK:
        try:
            stat = path.stat()
            stamp: tuple[str, int, int] | None = (str(path), stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = None
        if _POLICY_CACHE is not None and stamp == _POLICY_STAMP:
            return RateLimitPolicy(**_POLICY_CACHE), {
                "source": _POLICY_SOURCE,
                "error": _POLICY_ERROR,
            }
        document: dict[str, Any] = dict(DEFAULT_POLICY)
        document["enabled"] = bool(document["enabled"] and getattr(settings, "mcp_rate_limit_enabled", True))
        source = "built-in defaults (no policy file)"
        error = ""
        if stamp is not None:
            source = str(path)
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                normalized = validate_policy_document(raw)
                document = normalized
                # An explicit policy file can disable limits, but only when true.
                if not getattr(settings, "mcp_rate_limit_enabled", True):
                    document["enabled"] = False
            except (OSError, ValueError, ValidationFailureError) as exc:
                error = f"invalid rate limit policy file: {type(exc).__name__}"
                logger.error("Rate limit policy file rejected; using safe defaults: %s", error)
        _POLICY_CACHE = document
        _POLICY_STAMP = stamp
        _POLICY_SOURCE = source
        _POLICY_ERROR = error
        return RateLimitPolicy(**document), {"source": source, "error": error}


def save_policy(data: dict[str, Any]) -> dict[str, Any]:
    """Atomically persist a validated admin policy document."""
    normalized = validate_policy_document(data)
    path = _policy_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(normalized, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    global _POLICY_CACHE, _POLICY_STAMP
    with _POLICY_LOCK:
        _POLICY_CACHE = None
        _POLICY_STAMP = None
    return normalized


# ---------------------------------------------------------------------------
# Trusted identity
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RequestIdentity:
    tenant_id: str
    actor_id: str
    actor_type: str
    user_id: str | None
    agent_id: str | None
    session_id: str
    tool: str
    credential_fingerprint: str = ""


def _fingerprint(raw_credential: str | None) -> str:
    if not raw_credential:
        return "local-stdio"
    return hashlib.sha256(raw_credential.encode("utf-8")).hexdigest()[:24]


def normalize_tool_name(tool: str | None) -> str:
    raw = (tool or "").strip().lower()
    if not raw:
        return "mcp.unknown"
    # Collapse whitespace/control chars so harmless spelling changes cannot create
    # unbounded distinct buckets; the actual tool name is still enforced.
    cleaned = "".join(ch if ch.isalnum() or ch in "._:-" else "_" for ch in raw)
    return cleaned[:128] or "mcp.unknown"


def resolve_trusted_identity(
    principal: Principal | None,
    *,
    tool: str = "",
    raw_credential: str | None = None,
) -> RequestIdentity:
    """Build a rate-limit identity strictly from the verified principal.

    No HTTP header, query parameter, or client JSON field is consulted here.
    """
    if principal is None:
        raise AuthenticationError("Rate limiting requires an authenticated principal.")
    if not principal.tenant_id or not principal.actor_id:
        raise AuthenticationError("Authenticated principal is missing tenant or actor identity.")
    actor_type = (principal.actor_type or "user").strip().lower()
    user_id = principal.actor_id if actor_type == "user" else None
    agent_id = principal.actor_id if actor_type == "agent" else None
    if principal.session_id:
        session_id = f"db-session:{principal.session_id}"
    else:
        session_id = f"credential:{_fingerprint(raw_credential)}"
    return RequestIdentity(
        tenant_id=principal.tenant_id,
        actor_id=principal.actor_id,
        actor_type=actor_type,
        user_id=user_id,
        agent_id=agent_id,
        session_id=session_id,
        tool=normalize_tool_name(tool),
        credential_fingerprint=_fingerprint(raw_credential),
    )


# ---------------------------------------------------------------------------
# Stores
# ---------------------------------------------------------------------------

# Atomic multi-dimension token bucket + concurrency lease acquisition.
# KEYS[i] is the bucket key for dimension i.
# ARGV[1]=now_ms ARGV[2]=member ARGV[3]=lease_ms ARGV[4]=dimension_count
# ARGV[5 + (i-1)*4] = kind ("rate"|"conc"), limit, burst_tokens, window_ms
_ACQUIRE_LUA = """
local now = tonumber(ARGV[1])
local member = ARGV[2]
local lease_ms = tonumber(ARGV[3])
local n = tonumber(ARGV[4])
local cursor = 5
local next_tokens = {}
for i = 1, n do
  local kind = ARGV[cursor]
  local limit = tonumber(ARGV[cursor + 1])
  local burst = tonumber(ARGV[cursor + 2])
  local window_ms = tonumber(ARGV[cursor + 3])
  cursor = cursor + 4
  local key = KEYS[i]
  if kind == 'rate' then
    local val = redis.call('HMGET', key, 'tokens', 'ts')
    local tokens = tonumber(val[1])
    local ts = tonumber(val[2])
    if tokens == nil or ts == nil then
      tokens = burst
      ts = now
    end
    if window_ms > 0 and limit > 0 then
      local elapsed = now - ts
      if elapsed > 0 then
        local refill = elapsed * limit / window_ms
        tokens = math.min(burst, tokens + refill)
      end
    end
    if tokens < 1 then
      local retry_ms = 1
      if limit > 0 and window_ms > 0 then
        retry_ms = math.ceil((1 - tokens) * window_ms / limit)
      end
      if retry_ms < 1 then retry_ms = 1 end
      return {0, retry_ms, key, i}
    end
    next_tokens[i] = tokens - 1
  else
    redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
    local count = redis.call('ZCARD', key)
    if count >= limit then
      local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
      local retry_ms = lease_ms
      if oldest[2] then
        retry_ms = tonumber(oldest[2]) - now
        if retry_ms < 1 then retry_ms = 1 end
      end
      return {0, retry_ms, key, i}
    end
  end
end
cursor = 5
for i = 1, n do
  local kind = ARGV[cursor]
  local window_ms = tonumber(ARGV[cursor + 3])
  cursor = cursor + 4
  local key = KEYS[i]
  if kind == 'rate' then
    redis.call('HSET', key, 'tokens', next_tokens[i], 'ts', now)
    redis.call('PEXPIRE', key, math.max(window_ms * 2, 60000))
  else
    redis.call('ZADD', key, now + lease_ms, member)
    redis.call('PEXPIRE', key, math.max(lease_ms * 2, 1000))
  end
end
return {1, 0, '', 0}
"""

_RELEASE_LUA = """
for i = 1, #KEYS do
  redis.call('ZREM', KEYS[i], ARGV[1])
end
return 1
"""


@dataclass
class StoreDecision:
    allowed: bool
    retry_after_seconds: int = 0
    denied_key: str = ""
    backend: str = "memory"
    distributed: bool = False
    degraded: bool = False
    reason: str = ""
    concurrency_keys: list[str] = field(default_factory=list)


class MemoryRateLimitStore:
    """Thread-safe process-local store (token buckets + concurrency leases)."""

    name = "memory"
    distributed = False

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, list[float]] = {}
        self._leases: dict[str, dict[str, int]] = {}

    def acquire(
        self,
        checks: list[tuple[str, str, int, float, int]],
        *,
        now_ms: int,
        member: str,
        lease_ms: int,
    ) -> StoreDecision:
        with self._lock:
            planned: list[tuple[str, str, float, int]] = []
            conc_keys: list[str] = []
            for key, kind, limit, burst, window_ms in checks:
                if kind == "rate":
                    bucket = self._buckets.get(key)
                    if bucket is None:
                        tokens, ts = burst, now_ms
                    else:
                        tokens, ts = bucket[0], bucket[1]
                        elapsed = now_ms - ts
                        if elapsed > 0 and limit > 0 and window_ms > 0:
                            tokens = min(burst, tokens + elapsed * limit / window_ms)
                    if tokens < 1:
                        retry_ms = 1
                        if limit > 0 and window_ms > 0:
                            retry_ms = int((1 - tokens) * window_ms / limit) + 1
                        return StoreDecision(
                            allowed=False,
                            retry_after_seconds=max(1, (retry_ms + 999) // 1000),
                            denied_key=key,
                            backend=self.name,
                        )
                    planned.append((key, "rate", tokens - 1, window_ms))
                else:
                    leases = self._leases.get(key, {})
                    expired = [m for m, exp in leases.items() if exp <= now_ms]
                    for m in expired:
                        leases.pop(m, None)
                    if len(leases) >= limit:
                        retry_ms = lease_ms
                        if leases:
                            retry_ms = max(1, min(leases.values()) - now_ms)
                        return StoreDecision(
                            allowed=False,
                            retry_after_seconds=max(1, (retry_ms + 999) // 1000),
                            denied_key=key,
                            backend=self.name,
                        )
                    conc_keys.append(key)
            for key, _kind, value, _window_ms in planned:
                self._buckets[key] = [value, float(now_ms)]
            for key in conc_keys:
                self._leases.setdefault(key, {})[member] = now_ms + lease_ms
            return StoreDecision(
                allowed=True,
                backend=self.name,
                concurrency_keys=conc_keys,
            )

    def release(self, concurrency_keys: list[str], member: str) -> None:
        with self._lock:
            for key in concurrency_keys:
                leases = self._leases.get(key)
                if leases:
                    leases.pop(member, None)
                    if not leases:
                        self._leases.pop(key, None)


class RedisRateLimitStore:
    """Redis/Valkey distributed store with an atomic Lua script."""

    name = "redis"
    distributed = True

    def __init__(self, redis_url: str) -> None:
        self._redis_url = redis_url
        self._client: Any = None
        self._available = False
        self._attempted = False
        self._last_error = ""

    @property
    def available(self) -> bool:
        return self._available

    @property
    def last_error(self) -> str:
        return self._last_error

    def connect(self) -> bool:
        self._attempted = True
        try:
            import redis

            url = self._redis_url.strip()
            if url.lower().startswith("valkey://"):
                url = "redis://" + url[len("valkey://") :]
            client = redis.Redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=2.0,
            )
            client.ping()
            self._client = client
            self._available = True
            self._last_error = ""
            return True
        except Exception as exc:  # noqa: BLE001 - backend availability is reported, not raised
            self._client = None
            self._available = False
            self._last_error = type(exc).__name__
            return False

    def acquire(
        self,
        checks: list[tuple[str, str, int, float, int]],
        *,
        now_ms: int,
        member: str,
        lease_ms: int,
    ) -> StoreDecision:
        if not self._available and not self.connect():
            raise ConnectionError(f"Redis/Valkey unavailable: {self._last_error}")
        keys = [item[0] for item in checks]
        args: list[Any] = [now_ms, member, lease_ms, len(checks)]
        for _key, kind, limit, burst, window_ms in checks:
            args.extend([kind, limit, int(burst), window_ms])
        try:
            raw = self._client.eval(_ACQUIRE_LUA, len(keys), *keys, *args)
        except Exception as exc:  # noqa: BLE001 - propagate for safe fallback handling
            self._available = False
            self._last_error = type(exc).__name__
            raise
        allowed = int(raw[0]) == 1
        if not allowed:
            retry_ms = int(raw[1])
            return StoreDecision(
                allowed=False,
                retry_after_seconds=max(1, (retry_ms + 999) // 1000),
                denied_key=str(raw[2]),
                backend=self.name,
                distributed=True,
            )
        return StoreDecision(
            allowed=True,
            backend=self.name,
            distributed=True,
            concurrency_keys=[k for k, check in zip(keys, checks, strict=False) if check[1] == "conc"],
        )

    def release(self, concurrency_keys: list[str], member: str) -> None:
        if not concurrency_keys or not self._available or self._client is None:
            return
        try:
            self._client.eval(_RELEASE_LUA, len(concurrency_keys), *concurrency_keys, member)
        except Exception as exc:  # noqa: BLE001 - lease expiry bounds the impact
            self._available = False
            self._last_error = type(exc).__name__
            logger.warning("Rate limit lease release failed: %s", self._last_error)


# ---------------------------------------------------------------------------
# Limiter
# ---------------------------------------------------------------------------


@dataclass
class RateLimitDecision:
    allowed: bool = True
    retry_after_seconds: int = 0
    reason: str = ""
    backend: str = "memory"
    distributed: bool = False
    degraded: bool = False
    denied_key: str = ""
    concurrency_keys: list[str] = field(default_factory=list)
    member: str = ""
    identity: dict[str, Any] = field(default_factory=dict)


def _dimensions(
    identity: RequestIdentity,
    policy: RateLimitPolicy,
    tools: list[str],
) -> list[tuple[str, int, str]]:
    """Return (key, limit, kind) tuples for every enforced dimension."""
    tenant = identity.tenant_id
    dims: list[tuple[str, int, str]] = []
    if identity.user_id:
        dims.append((f"mcp:user:{tenant}:{identity.user_id}", policy.per_user, "rate"))
    if identity.agent_id:
        dims.append((f"mcp:agent:{tenant}:{identity.agent_id}", policy.per_agent, "rate"))
    if not identity.user_id and not identity.agent_id:
        dims.append((f"mcp:principal:{tenant}:{identity.actor_id}", policy.per_user, "rate"))
    dims.append((f"mcp:session:{tenant}:{identity.session_id}", policy.per_session, "rate"))
    for tool in dict.fromkeys(tools or [identity.tool]):
        dims.append((f"mcp:tool:{tenant}:{tool}", policy.per_tool, "rate"))
    dims.append(("mcp:global", policy.global_limit, "rate"))
    # Concurrency leases are always scoped to the principal and the gateway.
    dims.append((f"mcp:conc:principal:{tenant}:{identity.actor_id}", policy.max_concurrent_per_user, "conc"))
    dims.append(("mcp:conc:global", policy.max_concurrent_global, "conc"))
    return dims


def _audit_denial(
    principal: Principal | None,
    identity: RequestIdentity | None,
    decision: RateLimitDecision,
    policy: RateLimitPolicy,
    *,
    tool: str = "",
) -> None:
    if not policy.audit_denials:
        return
    try:
        from execution.permissions.audit import record_security_event
        from storage.database import session_scope

        tenant_id = principal.tenant_id if principal else "unknown"
        actor_id = principal.actor_id if principal else ""
        with session_scope() as db:
            # Avoid FK failure for a tenant that does not exist in the local DB
            # (for example a request rejected before tenant provisioning).
            from storage.models import Tenant

            if db.get(Tenant, tenant_id) is None:
                return
            record_security_event(
                db,
                tenant_id=tenant_id,
                severity="medium",
                event_type="mcp_rate_limit_denied",
                actor_id=actor_id,
                target=tool or (identity.tool if identity else "mcp"),
                blocked=True,
                message="MCP gateway rate limit denied a request.",
                details={
                    "reason": decision.reason or "limit_exceeded",
                    "denied_key": decision.denied_key[:160],
                    "retry_after_seconds": decision.retry_after_seconds,
                    "backend": decision.backend,
                    "distributed": decision.distributed,
                    "degraded": decision.degraded,
                    "identity": decision.identity,
                },
            )
    except Exception as exc:  # noqa: BLE001 - audit failure must not hide a denial
        logger.warning("Rate limit denial audit failed: %s", type(exc).__name__)


class MCPRateLimiter:
    """Evaluates the configured policy and returns lease decisions."""

    def __init__(self, *, redis_url: str | None = None) -> None:
        settings = get_settings()
        url = (redis_url if redis_url is not None else settings.redis_url) or ""
        self._redis_url = url.strip()
        self._memory = MemoryRateLimitStore()
        self._redis: RedisRateLimitStore | None = (
            RedisRateLimitStore(self._redis_url) if self._redis_url else None
        )
        self._in_production = settings.is_production

    def backend_status(self) -> dict[str, Any]:
        redis_ok = False
        redis_error = ""
        if self._redis is not None:
            if not self._redis.available and not self._redis._attempted:
                self._redis.connect()
            redis_ok = self._redis.available
            redis_error = self._redis.last_error
        return {
            "configured": "redis" if self._redis is not None else "memory",
            "distributed": bool(redis_ok),
            "redis_available": redis_ok,
            "redis_url_configured": bool(self._redis_url),
            "redis_error": redis_error or None,
        }

    def _checks(
        self,
        identity: RequestIdentity,
        policy: RateLimitPolicy,
        tools: list[str],
    ) -> list[tuple[str, str, int, float, int]]:
        window_ms = int(policy.window_seconds) * 1000
        burst_mult = float(policy.burst_multiplier)
        checks: list[tuple[str, str, int, float, int]] = []
        for key, limit, kind in _dimensions(identity, policy, tools):
            if kind == "rate":
                burst = max(1.0, float(limit) * burst_mult)
                checks.append((key, "rate", int(limit), burst, window_ms))
            else:
                checks.append((key, "conc", int(limit), 0.0, window_ms))
        return checks

    def _store_acquire(
        self,
        checks: list[tuple[str, str, int, float, int]],
        *,
        now_ms: int,
        member: str,
        lease_ms: int,
        policy: RateLimitPolicy,
    ) -> StoreDecision:
        if self._redis is not None:
            try:
                return self._redis.acquire(checks, now_ms=now_ms, member=member, lease_ms=lease_ms)
            except Exception as exc:  # noqa: BLE001 - safe degraded behavior below
                logger.warning(
                    "Redis/Valkey rate limit backend unavailable (%s); policy fallback=%s production=%s",
                    type(exc).__name__,
                    policy.fallback_mode,
                    self._in_production,
                )
                if self._in_production or policy.fallback_mode == "fail_closed":
                    return StoreDecision(
                        allowed=False,
                        retry_after_seconds=1,
                        backend="redis_unavailable",
                        distributed=False,
                        degraded=True,
                        reason="rate_limiter_unavailable",
                        denied_key="backend_unavailable",
                    )
                decision = self._memory.acquire(
                    checks, now_ms=now_ms, member=member, lease_ms=lease_ms
                )
                decision.backend = "memory_fallback"
                decision.degraded = True
                if not decision.allowed and not decision.reason:
                    decision.reason = "limit_exceeded"
                return decision
        if self._in_production:
            # Production requires distributed coordination for multi-worker gateways.
            return StoreDecision(
                allowed=False,
                retry_after_seconds=1,
                backend="memory_unavailable",
                distributed=False,
                degraded=True,
                reason="distributed_backend_required",
                denied_key="backend_unavailable",
            )
        return self._memory.acquire(checks, now_ms=now_ms, member=member, lease_ms=lease_ms)

    def release(self, decision: RateLimitDecision) -> None:
        if not decision.concurrency_keys:
            return
        if decision.backend.startswith("memory"):
            self._memory.release(decision.concurrency_keys, decision.member)
        elif self._redis is not None:
            self._redis.release(decision.concurrency_keys, decision.member)

    def acquire(
        self,
        principal: Principal | None,
        *,
        tool: str = "",
        tools: list[str] | None = None,
        raw_credential: str | None = None,
    ) -> RateLimitDecision:
        policy, meta = load_policy()
        identity = resolve_trusted_identity(principal, tool=tool, raw_credential=raw_credential)
        identity_dict = {
            "tenant_id": identity.tenant_id,
            "actor_id": identity.actor_id,
            "actor_type": identity.actor_type,
            "user_id": identity.user_id,
            "agent_id": identity.agent_id,
            "session_id": identity.session_id,
            "tool": identity.tool,
        }
        if not policy.enabled:
            return RateLimitDecision(
                allowed=True,
                backend="disabled",
                distributed=False,
                identity=identity_dict,
                reason="disabled",
            )
        tool_list = [normalize_tool_name(t) for t in (tools or [tool or identity.tool])]
        checks = self._checks(identity, policy, tool_list)
        now_ms = int(time.time() * 1000)
        member = uuid.uuid4().hex
        lease_ms = int(policy.lease_seconds) * 1000
        decision = self._store_acquire(
            checks, now_ms=now_ms, member=member, lease_ms=lease_ms, policy=policy
        )
        decision.member = member
        decision.identity = identity_dict
        if not decision.allowed:
            if not decision.reason:
                decision.reason = "limit_exceeded"
            if policy.audit_denials:
                _audit_denial(principal, identity, decision, policy, tool=identity.tool)
            retry_after = decision.retry_after_seconds or 1
            raise RateLimitExceededError(
                f"MCP rate limit exceeded. Retry after {retry_after} seconds.",
                retry_after=retry_after,
                details={
                    "reason": decision.reason,
                    "denied_key": decision.denied_key,
                    "backend": decision.backend,
                    "distributed": decision.distributed,
                    "degraded": decision.degraded,
                    "identity": identity_dict,
                    "policy_error": meta.get("error", ""),
                },
            )
        logger.info(
            "mcp_rate_limit_allow",
            extra={
                "backend": decision.backend,
                "distributed": decision.distributed,
                "degraded": decision.degraded,
                "tenant_id": identity.tenant_id,
                "actor_id": identity.actor_id,
                "tool": identity.tool,
            },
        )
        return decision


_limiter: MCPRateLimiter | None = None
_limiter_lock = threading.Lock()


def get_mcp_rate_limiter() -> MCPRateLimiter:
    global _limiter
    with _limiter_lock:
        if _limiter is None:
            _limiter = MCPRateLimiter()
        return _limiter


def reset_mcp_rate_limiter() -> None:
    global _limiter
    with _limiter_lock:
        _limiter = None
        _POLICY_CACHE = None
        _POLICY_STAMP = None


# Context shared between the HTTP middleware and the per-tool wrapper so a
# single HTTP request is counted exactly once.
rate_limit_context: ContextVar[dict[str, Any] | None] = ContextVar(
    "mcp_rate_limit_context", default=None
)


def extract_mcp_request_targets(body: bytes | None) -> tuple[list[str], list[str]]:
    """Extract JSON-RPC methods and tool/resource names from a request body.

    Malformed bodies return no tools; the base user/agent/session/global limits
    still apply in the HTTP middleware.
    """
    if not body:
        return [], []
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return [], []
    messages = parsed if isinstance(parsed, list) else [parsed]
    methods: list[str] = []
    targets: list[str] = []
    for message in messages[:20]:
        if not isinstance(message, dict):
            continue
        method = str(message.get("method") or "")
        if not method:
            continue
        methods.append(method)
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if method == "tools/call":
            targets.append(normalize_tool_name(str(params.get("name") or "unknown")))
        elif method in {"resources/read", "resources/subscribe", "resources/templates/list"}:
            uri = str(params.get("uri") or "resource")
            targets.append(normalize_tool_name("resource." + uri[:100]))
        elif method.startswith("prompts/"):
            name = str(params.get("name") or "prompt")
            targets.append(normalize_tool_name("prompt." + name))
    return methods, targets
