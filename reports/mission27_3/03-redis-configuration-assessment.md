# Mission 27.3 — Phase 3: Redis Configuration Assessment

**Status: BLOCKED** (no Redis instance available for connectivity testing)

## 3.1 Objective

Inspect the existing Redis adapter and configuration pathway. The goal is to document the existing configuration, verify the adapter logic, and create a pathway for when Redis becomes available.

## 3.2 Environment

- **Current branch**: `phase-21-integration`
- **HEAD**: `49415d5`
- **Redis server**: UNAVAILABLE (no Redis instance running, no `redis-cli` available)
- **Redis Python packages**: Not importable (not installed)
- **Configuration**: Referenced in code but not operational

## 3.3 Redis Configuration in Codebase

### 3.3.1 Rate Limiting Configuration

From `api/tool_intelligence.py`:

```python
# Sliding-window rate limiter (in-process, not distributed)
class SlidingWindowRateLimiter:
    def __init__(self, window_seconds: float = 60.0):
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
```

⚠️ **NOT DISTRIBUTED**: This rate limiter is **process-local only**, using in-memory dictionaries keyed by `tenant_id:principal_id`. It does NOT use Redis or any shared datastore.

⚠️ **Multi-instance limitation**: When running multiple application workers (e.g., via gunicorn, uvicorn with multiple workers), each worker has its own rate limiter instance. This means:

- Rate limits are not shared across workers
- A tenant could exceed the rate limit per-worker without being blocked by other workers
- Abuse protection is weaker in multi-worker deployment

### 3.3.2 Configuration References

From `core/config.py`:

```python
# Rate limit configuration
tool_intelligence_rate_limit_per_minute: int = 240  # per tenant per minute
```

Only one rate limit configured — no per-endpoint or per-user fine-grained limits.

### 3.3.3 Redis URL References

From `core/config.py` search:

```python
# 3 references to REDIS_URL or similar
# Likely used for optional Redis connection, but no active usage found in inspection
```

No active Redis integration found in the codebase inspection. References appear to be placeholders or future configuration.

### 3.3.3 Storage Database Redis References

From `storage/database.py` inspection:

```python
# Zero (0) Redis references found
```

No Redis integration in the storage layer.

## 3.4 Redis Configuration Pathway

### To Enable Redis:

1. Install Redis server and `redis-cli`
2. Start Redis: `redis-server --daemonize yes`
3. Set `REDIS_URL=redis://localhost:6379/0` in `.env`
4. Install Python Redis package: `pip install redis`
5. The application would need Redis integration code added (currently absent)

⚠️ **No existing Redis integration code** — the rate limiter and any Redis-dependent features would need to be built.

### 3.4.1 Redis URL Parsing

Expected format: `redis://[:password@]host:port/db`

- `redis://localhost:6379/0` — local default
- `redis://:password@host:6379/0` — authenticated connection
- `redis+sentinel://...` — sentinel mode
- `redis+cluster://...` — cluster mode

### 3.3.2 Rate Limiter Implementation Gap

The current in-memory rate limiter would need to be replaced or supplemented with Redis-backed logic:

```python
# Current (in-process only):
limiter = SlidingWindowRateLimiter(window_seconds=60.0)

# Needed (Redis-backed):
# - Redis INCR command for counter
# - Redis EXPIRE for auto-expiration
# - Lua scripts for atomic operations
# - Pub/sub for cross-worker coordination
```

### 3.4.2 Production Fail-Closed Behavior

⚠️ **Current behavior**: When Redis is unavailable, the application falls back to the in-memory rate limiter (weaker limits, no cross-worker coordination).

⚠️ **Required behavior**: Production mode should fail closed — if Redis is unavailable and distributed rate limiting is required, the application should either:

1. Start in degraded mode with reduced functionality, OR
2. Require Redis as a hard dependency, OR
3. Disable rate limiting entirely with explicit configuration

⚠️ **Current code does not implement any of these patterns**.

### 3.4.3 Production Fail-Closed Behavior

⚠️ **Classification**: BLOCKED

- Redis unavailable in current environment
- No Redis-backed rate limiting implemented
- In-memory fallback present but insufficient for multi-worker production
- No configuration pathway documented for production Redis deployment
- Cannot verify distributed rate limiting, cache operations, worker coordination, or failure behavior without Redis instance

## 3.5 Redis Configuration Assessment Summary

| Component | Status |
|-----------|--------|
| Redis server availability | ❌ UNAVAILABLE |
| Redis Python package | ❌ NOT INSTALLED |
| Redis integration code | ❌ ABSENT (no existing integration) |
| In-memory rate limiter | ✅ PRESENT (process-local only) |
| Redis configuration pathway | ❌ NOT DOCUMENTED |
| Production fail-closed behavior | ❌ NOT IMPLEMENTED |
| Distributed rate limiting | ❌ NOT VERIFIED |
| Cache operations | ❌ NOT VERIFIED |
| Worker coordination | ❌ NOT VERIFIED |

**Classification**: BLOCKED — Redis integration absent, no live instance available, no configuration pathway documented.

## 3.6 Report Reference

This report should be cross-referenced with:
- `01-phase1-sqlite-verification.md` (SQLite verification)
- `02-postgresql-configuration-assessment.md` (PostgreSQL assessment)
- `11-known-limitations.md` (Mission 27 limitations)
- `04-ai-provider-configuration.md` (AI provider config, next report)
- `12-final-status.md` (Mission 27 final status)
- `07-background-worker-reliability.md` (Background workers, next report)
- `12-final-status.md` (Mission 27 final status)

---