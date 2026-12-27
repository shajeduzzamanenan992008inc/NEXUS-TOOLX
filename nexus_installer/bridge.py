"""Lightweight local MCP bridge: reuses the existing NEXUS MCP v2 server.

- stdio is the default transport (one on-demand process, owned by the client).
- streamable-http binds to loopback only and requires NEXUS_API_KEY.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from nexus_installer.agents import LOOPBACK_HOSTS

BRIDGE_TOOLS_TIMEOUT = 45.0


def run_bridge(
    *, transport: str = "stdio", host: str = "127.0.0.1", port: int | None = None
) -> int:
    if transport not in {"stdio", "streamable-http"}:
        print(
            f"Error: unsupported bridge transport '{transport}'. Use stdio or streamable-http.",
            file=sys.stderr,
        )
        return 2
    if transport == "streamable-http":
        normalized = (host or "").strip().lower()
        if normalized not in LOOPBACK_HOSTS:
            print(
                "Error: the HTTP bridge binds to loopback only (127.0.0.1, localhost or ::1) "
                "to prevent unauthorized network exposure.",
                file=sys.stderr,
            )
            return 2
        if not os.getenv("NEXUS_API_KEY", "").strip():
            print(
                "Error: NEXUS_API_KEY is required to start the HTTP bridge. "
                "Set a scoped API key in the environment first.",
                file=sys.stderr,
            )
            return 2
        host = "127.0.0.1" if normalized == "localhost" else normalized

    from integrations.mcp_server import run_mcp_server

    try:
        run_mcp_server(transport, host=host, port=port)
    except KeyboardInterrupt:
        return 130
    return 0


def verify_local_bridge(
    root: Path,
    *,
    env: dict[str, str] | None = None,
    timeout: float = BRIDGE_TOOLS_TIMEOUT,
) -> dict[str, Any]:
    """Start the real bridge over stdio, run the official MCP handshake, list tools."""
    main_py = root / "main.py"
    if not main_py.exists():
        return {"ok": False, "error": f"main.py not found at {main_py}"}

    child_env = os.environ.copy()
    if env:
        child_env.update(env)

    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(main_py), "bridge", "--transport", "stdio"],
        env=child_env,
        cwd=str(root),
    )

    async def _run() -> dict[str, Any]:
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as errlog:
            async with (
                stdio_client(params, errlog=errlog) as (read, write),
                ClientSession(read, write) as session,
            ):
                info = await asyncio.wait_for(session.initialize(), timeout)
                tools = await asyncio.wait_for(session.list_tools(), timeout)
                return {
                    "ok": True,
                    "server_name": info.server_info.name,
                    "server_version": info.server_info.version,
                    "tools_count": len(tools.tools),
                    "tools": [tool.name for tool in tools.tools],
                }

    try:
        return asyncio.run(_run())
    except TimeoutError:
        return {"ok": False, "error": f"MCP bridge did not respond within {timeout:.0f} seconds."}
    except Exception as exc:  # noqa: BLE001 - report every startup failure honestly
        message = str(exc).strip().splitlines()[0][:240] if str(exc).strip() else ""
        return {"ok": False, "error": f"{type(exc).__name__}: {message}" if message else type(exc).__name__}
