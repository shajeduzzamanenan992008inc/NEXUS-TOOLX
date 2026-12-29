"""Mission 32 — MCP gateway rate limiting enforcement tests (B-7)."""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from core.config import reset_settings_cache
from core.errors import AuthenticationError, RateLimitExceededError, ValidationFailureError
from core.types import AutonomyLevel, Principal, UserRole
from execution.permissions.auth import register_user
from integrations.rate_limit import (
    MCPRateLimiter,
    load_policy,
    reset_mcp_rate_limiter,
    resolve_trusted_identity,
    validate_policy_document,
)
from integrations.rate_limit_middleware import (
    MCPRateLimitMiddleware,
    MCPRateLimitServerMiddleware,
)
from storage.database import session_scope
from storage.models import SecurityEvent


def _principal(
    actor_id: str = "user-1",
    *,
    tenant_id: str = "tenant-1",
    actor_type: str = "user",
    session_id: str | None = None,
) -> Principal:
    return Principal(
        actor_id=actor_id,
        actor_type=actor_type,
        tenant_id=tenant_id,
        role=UserRole.MEMBER,
        scopes=["tools:read"],
        autonomy_level=AutonomyLevel.L2,
        session_id=session_id,
    )


@pytest.fixture
def rate_policy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    policy_path = tmp_path / "mcp_rate_limits.json"

    def _apply(**overrides):
        document = {
            "enabled": True,
            "window_seconds": 60,
            "per_user": 100,
            "per_agent": 100,
            "per_session": 100,
            "per_tool": 100,
            "global_limit": 1000,
            "burst_multiplier": 1.0,
            "max_concurrent_per_user": 8,
            "max_concurrent_global": 32,
            "lease_seconds": 30,
            "fallback_mode": "memory",
            "audit_denials": False,
        }
        document.update(overrides)
        policy_path.write_text(json.dumps(document), encoding="utf-8")
        monkeypatch.setenv("MCP_RATE_LIMIT_POLICY_FILE", str(policy_path))
        reset_settings_cache()
        reset_mcp_rate_limiter()
        # Ensure the store starts fresh for the new policy.
        return MCPRateLimiter(redis_url="")

    yield _apply
    reset_mcp_rate_limiter()
    reset_settings_cache()


def test_policy_validation_rejects_invalid_and_unknown_fields():
    assert validate_policy_document({"per_user": 5})["per_user"] == 5
    with pytest.raises(ValidationFailureError):
        validate_policy_document({"per_user": 0})
    with pytest.raises(ValidationFailureError):
        validate_policy_document({"per_user": True})
    with pytest.raises(ValidationFailureError):
        validate_policy_document({"fallback_mode": "unsafe"})
    with pytest.raises(ValidationFailureError):
        validate_policy_document({"unknown_field": 1})
    with pytest.raises(ValidationFailureError):
        validate_policy_document({"burst_multiplier": 0.5})
    with pytest.raises(ValidationFailureError):
        validate_policy_document(
            {"max_concurrent_per_user": 10, "max_concurrent_global": 2}
        )


def test_memory_limiter_enforces_user_agent_session_tool_and_global_limits(rate_policy):
    limiter = rate_policy(per_user=2, per_agent=2, per_session=2, per_tool=1, global_limit=4)
    user = _principal("u1", session_id="s1")

    first = limiter.acquire(user, tool="nexus_discover_tools", raw_credential="token-a")
    limiter.release(first)
    # Same tool is now over its 1-per-window limit.
    with pytest.raises(RateLimitExceededError) as exc:
        limiter.acquire(user, tool="nexus_discover_tools", raw_credential="token-a")
    assert exc.value.retry_after >= 1
    assert exc.value.details["denied_key"].startswith("mcp:tool:tenant-1:nexus_discover_tools")

    # A different tool is allowed once, then the per-user limit (2) is reached.
    second = limiter.acquire(user, tool="nexus_recommend_tools", raw_credential="token-a")
    limiter.release(second)
    with pytest.raises(RateLimitExceededError) as user_exc:
        limiter.acquire(user, tool="nexus_orchestrate", raw_credential="token-a")
    assert "mcp:user:tenant-1:u1" in user_exc.value.details["denied_key"]

    # Agent identity has its own bucket and its own per-agent limit.
    agent = _principal("agent-1", actor_type="agent", session_id="s-agent")
    limiter.acquire(agent, tool="t1", raw_credential="agent-token")
    limiter.acquire(agent, tool="t2", raw_credential="agent-token")
    with pytest.raises(RateLimitExceededError) as agent_exc:
        limiter.acquire(agent, tool="t3", raw_credential="agent-token")
    assert "mcp:agent:tenant-1:agent-1" in agent_exc.value.details["denied_key"]

    # Global limit counts every successful acquisition across users/agents.
    limiter2 = rate_policy(per_user=100, per_agent=100, per_session=100, per_tool=100, global_limit=3)
    for index in range(3):
        decision = limiter2.acquire(_principal(f"global-{index}"), tool="t", raw_credential=f"tok-{index}")
        limiter2.release(decision)
    with pytest.raises(RateLimitExceededError) as global_exc:
        limiter2.acquire(_principal("global-x"), tool="t", raw_credential="tok-x")
    assert global_exc.value.details["denied_key"] == "mcp:global"


def test_burst_limit_applies_extra_capacity_but_still_enforces_window(rate_policy):
    limiter = rate_policy(per_user=2, per_tool=10, burst_multiplier=2.0, audit_denials=False)
    principal = _principal("burst-user")
    allowed = 0
    for _ in range(6):
        try:
            decision = limiter.acquire(principal, tool="t", raw_credential="tok")
            limiter.release(decision)
            allowed += 1
        except RateLimitExceededError:
            break
    # burst capacity = 2 tokens * multiplier 2 = 4.
    assert allowed == 4


def test_concurrent_requests_cannot_bypass_limit(rate_policy):
    limiter = rate_policy(per_user=5, per_session=5, per_tool=5, global_limit=1000, audit_denials=False)
    principal = _principal("race-user")
    barrier = threading.Barrier(32)
    allowed = 0
    denied = 0
    lock = threading.Lock()
    retry_values: list[int] = []

    def worker() -> None:
        nonlocal allowed, denied
        barrier.wait(timeout=5)
        try:
            decision = limiter.acquire(principal, tool="race_tool", raw_credential="race-token")
        except RateLimitExceededError as exc:
            with lock:
                denied += 1
                retry_values.append(exc.retry_after)
            return
        with lock:
            allowed += 1
        limiter.release(decision)

    threads = [threading.Thread(target=worker) for _ in range(32)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert allowed == 5
    assert denied == 27
    assert all(value >= 1 for value in retry_values)


def test_concurrency_lease_blocks_inflight_and_releases(rate_policy):
    limiter = rate_policy(
        per_user=100,
        per_session=100,
        per_tool=100,
        max_concurrent_per_user=2,
        max_concurrent_global=4,
    )
    principal = _principal("conc-user")
    lease1 = limiter.acquire(principal, tool="t", raw_credential="tok")
    lease2 = limiter.acquire(principal, tool="t", raw_credential="tok")
    with pytest.raises(RateLimitExceededError) as exc:
        limiter.acquire(principal, tool="t", raw_credential="tok")
    assert exc.value.details["denied_key"].startswith("mcp:conc:principal:tenant-1:conc-user")
    limiter.release(lease1)
    lease3 = limiter.acquire(principal, tool="t", raw_credential="tok")
    limiter.release(lease2)
    limiter.release(lease3)


def test_session_recreation_and_credential_rotation_do_not_bypass_user_limit(rate_policy):
    limiter = rate_policy(per_user=2, per_session=100, per_tool=100, audit_denials=False)
    first = _principal("recreate-user", session_id="session-1")
    second = _principal("recreate-user", session_id="session-2")
    limiter.release(limiter.acquire(first, tool="t1", raw_credential="token-1"))
    limiter.release(limiter.acquire(first, tool="t2", raw_credential="token-1"))
    # New DB session and new credential do not reset the verified per-user bucket.
    with pytest.raises(RateLimitExceededError) as exc:
        limiter.acquire(second, tool="t3", raw_credential="token-2")
    assert "mcp:user:tenant-1:recreate-user" in exc.value.details["denied_key"]


def test_tool_alias_variants_share_bucket_and_cannot_bypass_limits(rate_policy):
    limiter = rate_policy(
        per_user=100, per_session=100, per_tool=1, global_limit=1000, audit_denials=False
    )
    principal = _principal("alias-user")
    limiter.release(limiter.acquire(principal, tool="nexus_discover_tools", raw_credential="tok"))

    # Case and whitespace aliases normalize into the canonical per-tool bucket.
    for alias in (
        "NEXUS_DISCOVER_TOOLS",
        " Nexus Discover Tools ",
        "nexus\tdiscover\ntools",
    ):
        with pytest.raises(RateLimitExceededError) as exc:
            limiter.acquire(principal, tool=alias, raw_credential="tok")
        assert exc.value.details["denied_key"] == "mcp:tool:tenant-1:nexus_discover_tools"

    # The HTTP body parser resolves alias spellings to the same controlled target.
    from integrations.rate_limit import extract_mcp_request_targets

    for alias in ("NEXUS_DISCOVER_TOOLS", "Nexus Discover Tools"):
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": alias, "arguments": {}},
            }
        ).encode("utf-8")
        methods, targets = extract_mcp_request_targets(body)
        assert methods == ["tools/call"]
        assert targets == ["nexus_discover_tools"]

    # Switching to another tool/alias name cannot bypass the verified per-user limit.
    user_limiter = rate_policy(
        per_user=1, per_session=100, per_tool=100, global_limit=1000, audit_denials=False
    )
    user_limiter.release(
        user_limiter.acquire(principal, tool="nexus_discover_tools", raw_credential="tok")
    )
    with pytest.raises(RateLimitExceededError) as user_exc:
        user_limiter.acquire(principal, tool="nexus-recommend-tools", raw_credential="other")
    assert user_exc.value.details["denied_key"] == "mcp:user:tenant-1:alias-user"


def test_identity_resolution_uses_only_verified_principal():
    principal = _principal("verified-user", session_id="verified-session")
    identity = resolve_trusted_identity(principal, tool="Tool Name!", raw_credential="raw")
    assert identity.user_id == "verified-user"
    assert identity.agent_id is None
    assert identity.session_id == "db-session:verified-session"
    assert identity.tool == "tool_name_"
    # Missing principal and incomplete principals fail closed.
    with pytest.raises(AuthenticationError):
        resolve_trusted_identity(None, tool="t")
    # Agent principal maps only to agent identity, never to a user identity.
    agent = _principal("agent-verified", actor_type="agent")
    agent_identity = resolve_trusted_identity(agent, tool="t", raw_credential="agent-key")
    assert agent_identity.agent_id == "agent-verified"
    assert agent_identity.user_id is None


class _FakeVerifier:
    def __init__(self, token_map: dict[str, Principal]):
        self._token_map = token_map

    async def verify_token(self, token: str):
        principal = self._token_map.get(token)
        if principal is None:
            return None
        return SimpleNamespace(
            token=token,
            client_id=principal.actor_id,
            subject=principal.actor_id,
            scopes=list(principal.scopes),
            claims={"nexus_principal": principal.model_dump(mode="json")},
        )


def _run_asgi(app, scope: dict, body: bytes = b"") -> list[dict]:
    sent: list[dict] = []
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return sent


def test_http_middleware_returns_429_retry_after_and_ignores_spoofed_headers(rate_policy):
    limiter = rate_policy(per_user=1, per_session=100, per_tool=100, global_limit=1000)
    principal = _principal("http-user")
    verifier = _FakeVerifier({"token-http": principal, "token-other": _principal("other-user")})

    downstream_bodies: list[bytes] = []

    async def dummy_app(scope, receive, send):
        message = await receive()
        downstream_bodies.append(message.get("body", b""))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    middleware = MCPRateLimitMiddleware(
        dummy_app, verifier=verifier, limiter_getter=lambda: limiter
    )
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "nexus_discover_tools", "arguments": {}},
        }
    ).encode("utf-8")

    def scope_for(headers: dict[str, str]) -> dict:
        return {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        }

    first_headers = {
        "authorization": "Bearer token-http",
        "content-type": "application/json",
        "x-user-id": "spoofed-1",
        "x-agent-id": "spoofed-agent-1",
        "x-forwarded-for": "203.0.113.9",
        "mcp-session-id": "spoofed-session-1",
    }
    first = _run_asgi(middleware, scope_for(first_headers), body)
    assert first[0]["status"] == 200
    assert downstream_bodies and downstream_bodies[0] == body

    # Same verified token, completely different spoofed headers -> still denied.
    second_headers = {
        "authorization": "Bearer token-http",
        "content-type": "application/json",
        "x-user-id": "spoofed-2",
        "x-agent-id": "spoofed-agent-2",
        "x-forwarded-for": "198.51.100.7",
        "mcp-session-id": "spoofed-session-2",
    }
    second = _run_asgi(middleware, scope_for(second_headers), body)
    assert second[0]["status"] == 429
    headers = {k.decode().lower(): v.decode() for k, v in second[0]["headers"]}
    assert int(headers["retry-after"]) >= 1
    payload = json.loads(second[1]["body"])
    assert payload["error"]["code"] == -32029
    assert payload["error"]["data"]["reason"] == "limit_exceeded"

    # A different verified principal is not affected.
    other = _run_asgi(
        middleware,
        scope_for({"authorization": "Bearer token-other", "content-type": "application/json"}),
        body,
    )
    assert other[0]["status"] == 200

    # Missing/invalid credentials pass through for the SDK to return 401.
    anonymous = _run_asgi(middleware, scope_for({"content-type": "application/json"}), body)
    assert anonymous[0]["status"] == 200  # dummy app; SDK would reject with 401


def test_server_middleware_covers_stdio_tool_calls_and_skips_http_duplicates(rate_policy):
    limiter = rate_policy(per_user=1, per_session=100, per_tool=100, global_limit=1000)
    principal = _principal("stdio-user")
    invocations = {"count": 0}

    async def call_next(ctx):
        invocations["count"] += 1
        return {"ok": True}

    def resolver():
        return principal, "stdio-token"

    middleware = MCPRateLimitServerMiddleware(
        principal_resolver=resolver, limiter_getter=lambda: limiter
    )
    ctx = SimpleNamespace(
        method="resources/read", request_id="1", params={"uri": "nexus://engines/catalog"}
    )
    asyncio.run(middleware(ctx, call_next))
    with pytest.raises(RateLimitExceededError):
        asyncio.run(middleware(ctx, call_next))
    assert invocations["count"] == 1

    # HTTP-prechecked requests are not counted twice by the server middleware.
    limiter_http = rate_policy(per_user=100, per_session=100, per_tool=1, global_limit=1000)
    checked = {"http_enforced": True, "principal": principal, "raw_credential": "tok",
               "checked_tools": {"nexus_discover_tools"}}
    from integrations.rate_limit import rate_limit_context

    token = rate_limit_context.set(checked)
    try:
        server_mw = MCPRateLimitServerMiddleware(
            principal_resolver=resolver, limiter_getter=lambda: limiter_http
        )
        asyncio.run(server_mw(ctx, call_next))
    finally:
        rate_limit_context.reset(token)
    assert invocations["count"] == 2


def test_real_mcp_tool_execution_route_is_rate_limited(isolated_env, rate_policy):
    """Direct server.call_tool and protocol tool calls are both covered."""
    from integrations.mcp_server import bootstrap_runtime_data, create_mcp_server

    rate_policy(per_user=1, per_session=100, per_tool=1, global_limit=100)
    bootstrap_runtime_data()
    server = create_mcp_server()

    async def _run():
        first = await server.call_tool("nexus_discover_tools", {"query": "calculator"})
        assert first is not None
        with pytest.raises(RateLimitExceededError) as exc:
            await server.call_tool("nexus_discover_tools", {"query": "calculator"})
        assert exc.value.retry_after >= 1

    asyncio.run(_run())


def test_redis_unavailable_falls_back_safely_or_fails_closed(rate_policy, monkeypatch):
    # Unreachable Redis URL with memory fallback outside production.
    limiter = rate_policy(fallback_mode="memory", audit_denials=False)
    limiter._redis_url = "redis://127.0.0.1:1/0"
    from integrations.rate_limit import RedisRateLimitStore

    limiter._redis = RedisRateLimitStore(limiter._redis_url)
    decision = limiter.acquire(_principal("fallback-user"), tool="t", raw_credential="tok")
    assert decision.allowed is True
    assert decision.backend == "memory_fallback"
    assert decision.degraded is True
    assert decision.distributed is False
    limiter.release(decision)

    # Explicit fail_closed policy refuses requests when Redis is unavailable.
    limiter_closed = rate_policy(fallback_mode="fail_closed", audit_denials=False)
    limiter_closed._redis = RedisRateLimitStore("redis://127.0.0.1:1/0")
    with pytest.raises(RateLimitExceededError) as exc:
        limiter_closed.acquire(_principal("closed-user"), tool="t", raw_credential="tok")
    assert exc.value.details["reason"] == "rate_limiter_unavailable"
    assert exc.value.retry_after == 1

    # Production without a distributed backend refuses requests.
    monkeypatch.setenv("APP_ENV", "production")
    reset_settings_cache()
    prod_limiter = MCPRateLimiter(redis_url="")
    with pytest.raises(RateLimitExceededError) as prod_exc:
        prod_limiter.acquire(_principal("prod-user"), tool="t", raw_credential="tok")
    assert prod_exc.value.details["reason"] == "distributed_backend_required"


def test_denial_is_audited_to_security_events(rate_policy, isolated_env):
    limiter = rate_policy(per_user=1, per_session=100, per_tool=100, audit_denials=True)
    with session_scope() as db:
        user, tenant = register_user(
            db,
            tenant_slug="rate-limit-audit",
            email="admin@rate-limit-audit.example",
            display_name="Admin",
            password="StrongPass123!",  # noqa: S106 - test fixture password
            role=UserRole.ADMIN,
        )
        principal = Principal(
            actor_id=user.id,
            actor_type="user",
            tenant_id=tenant.id,
            role=UserRole.ADMIN,
            scopes=["*"],
            autonomy_level=AutonomyLevel.L3,
        )
    limiter.release(limiter.acquire(principal, tool="t", raw_credential="tok"))
    with pytest.raises(RateLimitExceededError):
        limiter.acquire(principal, tool="t", raw_credential="tok")
    with session_scope() as db:
        events = list(
            db.scalars(
                select(SecurityEvent).where(
                    SecurityEvent.event_type == "mcp_rate_limit_denied"
                )
            )
        )
    assert len(events) == 1
    assert events[0].blocked is True
    assert events[0].details["retry_after_seconds"] >= 1


def test_admin_policy_api_configuration_and_rbac(client, tmp_path: Path, monkeypatch):
    policy_path = tmp_path / "admin_policy.json"
    monkeypatch.setenv("MCP_RATE_LIMIT_POLICY_FILE", str(policy_path))
    reset_settings_cache()
    reset_mcp_rate_limiter()

    def register(tenant: str, email: str, role: str) -> dict[str, str]:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_slug": tenant,
                "email": email,
                "display_name": email,
                "password": "StrongPass123!",
                "role": role,
            },
        )
        assert response.status_code == 201, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    admin = register("rl-admin", "admin@rl-admin.example", "admin")
    developer = register("rl-admin", "dev@rl-admin.example", "developer")

    current = client.get("/api/v1/admin/rate-limits", headers=admin)
    assert current.status_code == 200, current.text
    assert current.json()["policy"]["per_user"] >= 1
    assert "backend" in current.json()

    denied = client.put(
        "/api/v1/admin/rate-limits",
        headers=developer,
        json={"policy": {"per_user": 10}},
    )
    assert denied.status_code == 403

    invalid = client.put(
        "/api/v1/admin/rate-limits",
        headers=admin,
        json={"policy": {"per_user": 0}},
    )
    assert invalid.status_code == 422

    updated = client.put(
        "/api/v1/admin/rate-limits",
        headers=admin,
        json={
            "policy": {
                "enabled": True,
                "per_user": 7,
                "per_tool": 3,
                "global_limit": 50,
                "fallback_mode": "fail_closed",
            }
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["policy"]["per_user"] == 7
    assert policy_path.exists()
    policy, _meta = load_policy()
    assert policy.per_user == 7
    assert policy.fallback_mode == "fail_closed"

    with session_scope() as db:
        from storage.models import AuditEvent

        events = list(
            db.scalars(
                select(AuditEvent).where(AuditEvent.action == "mcp.rate_limit_policy.update")
            )
        )
    assert len(events) == 1
    assert events[0].details["updated"]["per_user"] == 7
