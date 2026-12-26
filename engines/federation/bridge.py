"""Bridge from the unified tool executor to external MCP servers (Engine #22).

Imports are kept minimal to avoid circular dependencies with the registry.
Only connections owned by the caller's tenant are reachable.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import (
    ExternalProviderError,
    NotFoundError,
    SecurityViolationError,
    ValidationFailureError,
)
from engines.federation.session_pool import McpSessionPool
from storage.models import McpConnection


def _run_async(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _origin_connection_name(origin_ref: str) -> str:
    raw = (origin_ref or "").strip()
    if not raw.startswith("mcp://"):
        raise ValidationFailureError("External MCP tool has no valid mcp:// origin_ref.")
    rest = raw.removeprefix("mcp://")
    if "/" not in rest:
        raise ValidationFailureError("External MCP tool origin_ref must be mcp://<connection>/<tool>.")
    return rest.split("/", 1)[0]


_MAX_RESULT_BYTES = 256_000
_MAX_RESULT_DEPTH = 16


def _ensure_bounded(payload: Any, depth: int = 0) -> None:
    """Reject oversized or excessively nested remote MCP payloads (DoS guard)."""
    if depth > _MAX_RESULT_DEPTH:
        raise ExternalProviderError("External MCP tool response exceeds the maximum nesting depth.")
    if isinstance(payload, dict):
        for key, value in payload.items():
            if len(str(key)) > 1024:
                raise ExternalProviderError("External MCP tool response contains an oversized key.")
            _ensure_bounded(value, depth + 1)
    elif isinstance(payload, (list, tuple)):
        if len(payload) > 10_000:
            raise ExternalProviderError("External MCP tool response contains too many items.")
        for item in payload:
            _ensure_bounded(item, depth + 1)
    try:
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        raise ExternalProviderError("External MCP tool response is not JSON-serializable.") from exc
    if len(serialized.encode("utf-8")) > _MAX_RESULT_BYTES:
        raise ExternalProviderError("External MCP tool response exceeds the maximum allowed size.")


def _normalize_call_result(result: Any) -> dict[str, Any]:
    is_error = bool(getattr(result, "isError", False))
    texts: list[str] = []
    content = getattr(result, "content", None)
    if content:
        for block in content:
            text = getattr(block, "text", None)
            if text is not None:
                texts.append(str(text))
    elif isinstance(result, dict):
        _ensure_bounded(result)
        return result
    elif isinstance(result, (list, tuple)):
        for block in result:
            text = getattr(block, "text", None)
            if text is not None:
                texts.append(str(text))
    text = "\n".join(texts).strip()
    if is_error:
        raise ExternalProviderError(f"External MCP tool returned an error: {text[:500]}")
    if not text:
        return {}
    if len(text.encode("utf-8")) > _MAX_RESULT_BYTES:
        raise ExternalProviderError("External MCP tool response exceeds the maximum allowed size.")
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return {"text": text[:8000]}
    _ensure_bounded(parsed)
    if isinstance(parsed, dict):
        return parsed
    return {"result": parsed}


def call_external_mcp_tool(
    db: Session,
    *,
    tenant_id: str,
    origin_ref: str,
    tool_name: str,
    arguments: dict[str, Any],
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
    """Invoke a tool on a registered external MCP server through the pooled SDK client."""
    conn_name = _origin_connection_name(origin_ref)
    conn = db.scalar(
        select(McpConnection).where(
            McpConnection.tenant_id == tenant_id,
            McpConnection.name == conn_name,
        )
    )
    if conn is None:
        raise NotFoundError(f"MCP connection '{conn_name}' not found for this tenant.")
    if conn.is_revoked or not conn.is_enabled:
        raise SecurityViolationError(f"MCP connection '{conn_name}' is disabled or revoked.")

    pool = McpSessionPool()

    async def _call() -> Any:
        session = await pool.open(conn)
        try:
            return await session.call_tool(
                tool_name,
                arguments=arguments,
                read_timeout_seconds=timeout_seconds or conn.timeout_seconds,
            )
        finally:
            await pool.close(conn.id)

    return _normalize_call_result(_run_async(_call()))
