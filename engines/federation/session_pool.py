"""In-process MCP client session pool with bounded reconnect backoff (Engine #22 support).

Design notes (mission §5, PRESERVE-FIRST rule):
- Thin lifecycle layer over the official MCP v2 SDK client. It does NOT re-implement
  transport; it manages one transport context + ``ClientSession`` per connection,
  cached by connection id. The transport context managers are kept as live objects
  so sessions stay open across calls and are torn down explicitly on close/evict.
- Bounded backoff: on connect failure we retry up to ``max_attempts`` with a capped
  exponential delay; after that the failure is raised and the caller marks the
  connection unhealthy. The pool never loops forever.
- Process-local: a multi-worker deployment would need a shared broker; that is a
  documented production gap, not hidden here.
- Secrets never appear in pool state; only the connection id and transport do.
- SDK note (mcp 2.4.1, verified against installed package): ``streamable_http_client``
  does NOT accept ``headers``/``timeout`` kwargs. Auth headers + timeout are carried
  by an ``httpx.AsyncClient`` built via ``create_mcp_http_client``-compatible args and
  passed as ``http_client``. The pre-existing ``engines/federation/engine.py`` streamable
  path passed ``headers=`` directly and would raise TypeError — that bug is repaired
  by the engine now delegating transport to this pool.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

from core.errors import ExternalProviderError
from execution.permissions.credentials import decrypt_secret
from storage.models import McpConnection


class _PoolEntry:
    __slots__ = ("session", "session_ctx", "transport", "opened_at", "stdio_ctx", "http_ctx", "http_client")

    def __init__(
        self,
        session: ClientSession,
        transport: str,
        *,
        session_ctx: Any = None,
        stdio_ctx: Any = None,
        http_ctx: Any = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.session = session
        self.session_ctx = session_ctx
        self.transport = transport
        self.opened_at = time.time()
        self.stdio_ctx = stdio_ctx
        self.http_ctx = http_ctx
        self.http_client = http_client

    async def teardown(self) -> None:
        # Deliberate swallows: teardown runs on the error path and on shutdown; a
        # failing close here must never mask the real error or block process exit.
        # Context managers must be exited in the task that entered them, so exit
        # directly (no wait_for wrapper that would move the cancel scope to a new task).
        if self.session_ctx is not None:
            with suppress(Exception):
                await self.session_ctx.__aexit__(None, None, None)
        else:
            with suppress(Exception):
                await self.session.close()
        if self.http_ctx is not None:
            with suppress(Exception):
                await self.http_ctx.__aexit__(None, None, None)
        if self.stdio_ctx is not None:
            with suppress(Exception):
                await self.stdio_ctx.__aexit__(None, None, None)
        if self.http_client is not None:
            await self.http_client.aclose()


class McpSessionPool:
    """Manages live MCP client sessions for a tenant with bounded reconnect backoff."""

    def __init__(self, *, max_attempts: int = 3, base_delay_s: float = 0.5, max_delay_s: float = 8.0) -> None:
        self._entries: dict[str, _PoolEntry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._max_attempts = max_attempts
        self._base_delay = base_delay_s
        self._max_delay = max_delay_s

    def _lock(self, key: str) -> asyncio.Lock:
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    @staticmethod
    def _stdio_params(conn: McpConnection) -> StdioServerParameters:
        meta = conn.metadata_json or {}
        raw_env = meta.get("env") or {}
        if meta.get("env_encrypted"):
            env = {str(k): decrypt_secret(str(v)) for k, v in raw_env.items()}
        else:
            env = {str(k): str(v) for k, v in raw_env.items()}
        return StdioServerParameters(
            command=conn.endpoint,
            args=list(meta.get("args", [])),
            env=env or None,
        )

    @staticmethod
    def _http_headers(conn: McpConnection) -> dict[str, str]:
        secret = decrypt_secret(conn.credential_ref) if conn.credential_ref else ""
        if conn.auth_type == "bearer" and secret:
            return {"Authorization": f"Bearer {secret}"}
        return {}

    async def _connect_once(self, conn: McpConnection) -> _PoolEntry:
        """Open one transport + initialized session. Transport contexts stay entered."""
        if conn.transport == "stdio":
            params = self._stdio_params(conn)
            ctx = stdio_client(params)
            async_read, async_write = await ctx.__aenter__()
            session_ctx = ClientSession(async_read, async_write)
            try:
                session = await session_ctx.__aenter__()
                await session.initialize()
            except Exception:
                with suppress(Exception):
                    await session_ctx.__aexit__(None, None, None)
                with suppress(Exception):
                    await ctx.__aexit__(None, None, None)
                raise
            return _PoolEntry(session, "stdio", session_ctx=session_ctx, stdio_ctx=ctx)

        if conn.transport == "streamable-http":
            http = httpx.AsyncClient(headers=self._http_headers(conn), timeout=conn.timeout_seconds)
            ctx = streamable_http_client(conn.endpoint, http_client=http)
            streams = await ctx.__aenter__()
            read, write = streams[0], streams[1]
            session_ctx = ClientSession(read, write)
            try:
                session = await session_ctx.__aenter__()
                await session.initialize()
            except Exception:
                with suppress(Exception):
                    await session_ctx.__aexit__(None, None, None)
                with suppress(Exception):
                    await ctx.__aexit__(None, None, None)
                with suppress(Exception):
                    await http.aclose()
                raise
            return _PoolEntry(session, "streamable-http", session_ctx=session_ctx, http_ctx=ctx, http_client=http)

        raise ExternalProviderError(f"Unsupported transport '{conn.transport}' for pooled connection.")

    async def open(self, conn: McpConnection, *, force: bool = False) -> ClientSession:
        """Return a live initialized session, reusing the pool entry unless force-reopen.

        Retries with bounded exponential backoff; raises ExternalProviderError when
        every attempt fails (the caller is responsible for health bookkeeping).
        """
        key = conn.id
        async with self._lock(key):
            entry = self._entries.get(key)
            if entry is not None and not force:
                return entry.session
            if entry is not None:
                await entry.teardown()

            last_err: Exception | None = None
            for attempt in range(1, self._max_attempts + 1):
                try:
                    self._entries[key] = await self._connect_once(conn)
                    return self._entries[key].session
                except Exception as exc:  # noqa: BLE001 - bounded retry, then report
                    last_err = exc
                    if attempt < self._max_attempts:
                        await asyncio.sleep(min(self._max_delay, self._base_delay * (2 ** (attempt - 1))))
            raise ExternalProviderError(
                f"Failed to open MCP session for '{conn.name}' after {self._max_attempts} attempts: {last_err}"
            ) from last_err

    async def health_check(self, conn: McpConnection) -> dict[str, Any]:
        """Ping the pooled session; a ping round-trip is the connectivity proof."""
        session = await self.open(conn)
        await session.send_ping()
        return {"name": conn.name, "status": "healthy", "connectivity_proof": "ping_ok"}

    async def close(self, connection_id: str) -> None:
        async with self._lock(connection_id):
            entry = self._entries.pop(connection_id, None)
            if entry is not None:
                await entry.teardown()

    async def close_all(self) -> None:
        for key in list(self._entries):
            await self.close(key)

    @property
    def active_connections(self) -> list[str]:
        return list(self._entries)
