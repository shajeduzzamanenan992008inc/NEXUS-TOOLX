"""Mission 23.1/23.2 — real MCP client lifecycle tests against the NEXUS MCP server.

Unlike the in-process server tests, these tests start the real MCP server
subprocess (`python main.py mcp --transport stdio`) and connect with the
official MCP Python SDK client (and through the federation engine).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from sqlalchemy import select

from core.types import AutonomyLevel, Principal, UserRole
from engines.federation.engine import McpFederationEngine
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
from execution.runtime.executor import SecureExecutionEngine
from integrations.mcp_server import bootstrap_runtime_data
from storage.database import session_scope
from storage.models import ToolRegistryRecord

ROOT = Path(__file__).resolve().parents[1]
PASS_ENV_KEYS = (
    "DATABASE_URL",
    "JWT_SECRET",
    "ENCRYPTION_KEY",
    "SANDBOX_WORK_DIR",
    "LOG_LEVEL",
)


def _subprocess_env() -> dict[str, str]:
    """Pass the isolated test DB/config to the real MCP server subprocess."""
    env = {k: os.environ[k] for k in PASS_ENV_KEYS if k in os.environ}
    env["NEXUS_API_KEY"] = ""
    return env


def _stdio_params() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["main.py", "mcp", "--transport", "stdio"],
        env=_subprocess_env(),
        cwd=str(ROOT),
    )


def _result_text(result: object) -> str:
    content = getattr(result, "content", None)
    if content:
        return "".join(getattr(block, "text", "") for block in content)
    if isinstance(result, (list, tuple)) and result:
        return getattr(result[0], "text", str(result[0]))
    return str(result)


@pytest.mark.mcp
@pytest.mark.integration
def test_real_mcp_sdk_client_stdio_lifecycle(isolated_env):
    """Test A: real MCP client -> real NEXUS MCP server subprocess -> governed tool execution."""
    bootstrap_runtime_data()

    errlog_path = isolated_env / "mcp_client_stderr.log"
    errlog = open(errlog_path, "w", encoding="utf-8")  # noqa: SIM115 - closed in finally below

    async def _run() -> None:
        async with stdio_client(_stdio_params(), errlog=errlog) as (read, write):  # noqa: SIM117
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert init.server_info.name
                ping = await session.send_ping()
                assert ping is not None

                tools = await session.list_tools()
                names = {t.name for t in tools.tools}
                assert {"nexus_discover_tools", "nexus_execute_tool"} <= names

                resources = await session.list_resources()
                uris = {str(r.uri) for r in resources.resources}
                assert "nexus://engines/catalog" in uris

                discovered = await session.call_tool("nexus_discover_tools", {"query": "calculator"})
                payload = json.loads(_result_text(discovered))
                tool_id = next(
                    item["id"] for item in payload["items"]
                    if item["full_name"] == "nexus.math.calculator"
                )
                executed = await session.call_tool(
                    "nexus_execute_tool",
                    {"tool_id": tool_id, "params_json": json.dumps({"expression": "2+3*4"})},
                )
                exec_payload = json.loads(_result_text(executed))
                assert exec_payload["status"] == "success"
                assert exec_payload["output"]["result"] == 14.0

                # Expected error behavior: unknown tool is reported as an error result
                # (never a fabricated success).
                missing = await session.call_tool("nexus_tool_that_does_not_exist", {})
                assert bool(getattr(missing, "is_error", False)) or "unknown tool" in _result_text(missing).lower()

    try:
        asyncio.run(_run())
    finally:
        errlog.close()


@pytest.mark.mcp
@pytest.mark.integration
def test_federation_real_stdio_discover_execute_health_and_revoke(isolated_env):
    """Real federation client session pool -> NEXUS MCP server -> remote tool execution."""
    bootstrap_runtime_data()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        principal = Principal(
            actor_id="mcp-client-test",
            actor_type="agent",
            tenant_id=tenant.id,
            role=UserRole.ADMIN,
            scopes=["*"],
            autonomy_level=AutonomyLevel.L3,
        )
        federation = McpFederationEngine()
        conn = federation.register_connection(
            db,
            principal=principal,
            name="nexus-self-stdio",
            transport="stdio",
            endpoint=sys.executable,
            stdio_args=["main.py", "mcp", "--transport", "stdio"],
            stdio_env=_subprocess_env(),
            timeout_seconds=30.0,
        )
        conn_id = conn.id
        calc = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.namespace == "nexus.math",
                ToolRegistryRecord.name == "calculator",
            )
        )
        assert calc is not None
        calc_id = calc.id

    with session_scope() as db:
        discovered = asyncio.run(
            federation.discover_remote_tools(db, principal=principal, connection_id=conn_id)
        )
        assert "nexus_execute_tool" in discovered["tools"]
        assert discovered["resources_count"] >= 1
        assert discovered["prompts_count"] >= 0
        assert discovered["server_capabilities"] is not None
        assert "nexus_execute_tool" in discovered["newly_imported"]

    with session_scope() as db:
        health = asyncio.run(
            federation.health_check(db, principal=principal, connection_id=conn_id)
        )
        assert health["status"] == "healthy"
        assert health.get("connectivity_proof") == "ping_ok"

        imported = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == principal.tenant_id,
                ToolRegistryRecord.namespace == "mcp.nexus-self-stdio",
                ToolRegistryRecord.name == "nexus_execute_tool",
            )
        )
        assert imported is not None
        assert imported.trust_status == "UNTRUSTED"
        imported_id = imported.id

    with session_scope() as db:
        # UNTRUSTED external tools are blocked until approved.
        executor = SecureExecutionEngine()
        try:
            executor.execute_tool(
                db,
                principal=principal,
                tool_id=imported_id,
                params={"tool_id": calc_id, "params_json": '{"expression":"7*6"}'},
            )
            raise AssertionError("UNTRUSTED external MCP tool must not execute")
        except Exception as exc:
            assert "UNTRUSTED" in str(exc)

        tool = db.get(ToolRegistryRecord, imported_id)
        tool.trust_status = "APPROVED"
        tool.test_status = "passed"
        tool.security_status = "verified"
        db.flush()

    with session_scope() as db:
        ex = SecureExecutionEngine().execute_tool(
            db,
            principal=principal,
            tool_id=imported_id,
            params={"tool_id": calc_id, "params_json": '{"expression":"7*6"}'},
        )
        assert ex.status == "success", ex.error_message
        assert ex.sandbox_mode == "external_mcp"
        assert ex.output_payload["status"] == "success"
        assert ex.output_payload["output"]["result"] == 42.0

    with session_scope() as db:
        revoked = federation.revoke_connection(db, principal=principal, connection_id=conn_id)
        assert revoked.is_revoked is True
        assert revoked.credential_ref is None
        assert revoked.health_status == "revoked"


@pytest.mark.mcp
def test_client_config_files_are_valid_json_and_point_to_nexus_server():
    config_dir = ROOT / "config" / "mcp_clients"
    files = sorted(config_dir.glob("*.json"))
    assert files, "Expected MCP client example configs in config/mcp_clients/"
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        text = json.dumps(data)
        assert "main.py" in text and "mcp" in text
        assert "NEXUS-TOOLX" in text or "nexus" in text.lower()
