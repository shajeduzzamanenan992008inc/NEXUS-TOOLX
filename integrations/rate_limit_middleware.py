"""HTTP and MCP server middleware enforcing the gateway rate limit policy."""

from __future__ import annotations

import json
import logging
from typing import Any

from core.errors import RateLimitExceededError
from core.types import Principal
from integrations.rate_limit import (
    MCPRateLimiter,
    extract_mcp_request_targets,
    get_mcp_rate_limiter,
    normalize_tool_name,
    rate_limit_context,
)

logger = logging.getLogger(__name__)


def _principal_from_access_token(access_token: Any) -> Principal | None:
    if access_token is None:
        return None
    claims = getattr(access_token, "claims", None) or {}
    raw = claims.get("nexus_principal")
    if not isinstance(raw, dict):
        return None
    try:
        principal = Principal.model_validate(raw)
    except Exception:  # noqa: BLE001 - invalid claims fall through to SDK auth rejection
        return None
    if access_token.subject and access_token.subject != principal.actor_id:
        return None
    return principal


class MCPRateLimitMiddleware:
    """ASGI middleware that enforces rate limits on every MCP HTTP request.

    Returns HTTP 429 with a numeric ``Retry-After`` header. Invalid or missing
    credentials pass through so the MCP SDK authentication layer returns 401.
    """

    def __init__(
        self,
        app: Any,
        *,
        verifier: Any,
        limiter_getter: Any = get_mcp_rate_limiter,
    ) -> None:
        self.app = app
        self.verifier = verifier
        self.limiter_getter = limiter_getter

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers: dict[str, str] = {}
        for raw_key, raw_value in scope.get("headers") or []:
            try:
                headers[raw_key.decode("latin-1").lower()] = raw_value.decode("latin-1")
            except Exception:  # noqa: BLE001, S112 - drop malformed header bytes
                continue
        authorization = headers.get("authorization", "")
        raw_token = ""
        if authorization.lower().startswith("bearer "):
            raw_token = authorization[7:].strip()
        principal: Principal | None = None
        if raw_token:
            try:
                access_token = await self.verifier.verify_token(raw_token)
            except Exception:  # noqa: BLE001 - auth layer decides rejection
                access_token = None
            principal = _principal_from_access_token(access_token)
        if principal is None:
            # Authentication rejection (401) is handled by the MCP SDK.
            await self.app(scope, receive, send)
            return

        body = b""
        replay_messages: list[dict[str, Any]] = []
        if scope.get("method") in {"POST", "PUT", "PATCH"}:
            more = True
            while more:
                message = await receive()
                if message.get("type") == "http.request":
                    body += message.get("body", b"") or b""
                    more = bool(message.get("more_body", False))
                else:
                    replay_messages.append(message)
                    more = False
        methods, tools = extract_mcp_request_targets(body)
        effective_tools = tools or [f"mcp.rpc.{normalize_tool_name(methods[0] if methods else 'request')}"]

        limiter: MCPRateLimiter = self.limiter_getter()
        try:
            decision = limiter.acquire(
                principal,
                tools=effective_tools,
                raw_credential=raw_token,
            )
        except RateLimitExceededError as exc:
            payload = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32029,
                    "message": exc.message,
                    "data": {"error": exc.error_code, **exc.details},
                },
            }
            raw = json.dumps(payload, default=str).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"retry-after", str(exc.retry_after).encode("latin-1")),
                        (b"content-length", str(len(raw)).encode("latin-1")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": raw})
            return

        body_delivered = False

        async def replay_receive() -> dict[str, Any]:
            nonlocal body_delivered
            if replay_messages:
                return replay_messages.pop(0)
            if scope.get("method") in {"POST", "PUT", "PATCH"} and not body_delivered:
                body_delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        token = rate_limit_context.set(
            {
                "http_enforced": True,
                "principal": principal,
                "raw_credential": raw_token,
                "checked_tools": set(effective_tools),
                "methods": methods,
            }
        )
        try:
            await self.app(scope, replay_receive, send)
        finally:
            limiter.release(decision)
            rate_limit_context.reset(token)


class MCPRateLimitServerMiddleware:
    """MCP protocol middleware covering stdio and direct in-process tool calls.

    HTTP requests already counted by ``MCPRateLimitMiddleware`` are skipped.
    """

    def __init__(
        self,
        *,
        principal_resolver: Any,
        limiter_getter: Any = get_mcp_rate_limiter,
    ) -> None:
        self.principal_resolver = principal_resolver
        self.limiter_getter = limiter_getter

    @staticmethod
    def _target(ctx: Any) -> tuple[str, str]:
        method = str(getattr(ctx, "method", "") or "")
        params = getattr(ctx, "params", None)
        if isinstance(params, dict):
            data = params
        else:
            data = {
                "name": getattr(params, "name", None),
                "uri": getattr(params, "uri", None),
            }
        if method == "tools/call":
            return method, normalize_tool_name(str(data.get("name") or "unknown"))
        if method in {"resources/read", "resources/subscribe"}:
            return method, normalize_tool_name("resource." + str(data.get("uri") or "resource")[:100])
        return method, normalize_tool_name(f"mcp.rpc.{method or 'message'}")

    async def __call__(self, ctx: Any, call_next: Any) -> Any:
        if getattr(ctx, "request_id", None) is None:
            return await call_next(ctx)
        method, target = self._target(ctx)
        if method == "tools/call":
            # Tool calls are enforced inside the wrapped server.call_tool, which
            # covers protocol, stdio, and direct in-process execution exactly once.
            return await call_next(ctx)
        context = rate_limit_context.get()
        if context is not None and context.get("http_enforced") and (
            method != "tools/call" or target in context.get("checked_tools", set())
        ):
            return await call_next(ctx)
        if context is not None and context.get("principal") is not None:
            principal = context.get("principal")
            raw_credential = context.get("raw_credential")
        else:
            principal, raw_credential = self.principal_resolver()
        limiter: MCPRateLimiter = self.limiter_getter()
        decision = limiter.acquire(principal, tool=target, raw_credential=raw_credential)
        try:
            if context is not None:
                context.setdefault("checked_tools", set()).add(target)
            return await call_next(ctx)
        finally:
            limiter.release(decision)
