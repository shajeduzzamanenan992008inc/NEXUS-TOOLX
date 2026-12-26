"""Mission 24 — real Streamable HTTP MCP server + official SDK client + federation HTTP round-trip."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from storage.database import session_scope
from storage.models import ToolRegistryRecord

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password


def _result_text(result: object) -> str:
    texts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            texts.append(str(text))
    return "\n".join(texts)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def mcp_http_server(tmp_path_factory: pytest.TempPathFactory):
    tmp = tmp_path_factory.mktemp("mcp-http")
    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{(tmp / 'mcp_http.db').as_posix()}",
            "SANDBOX_WORK_DIR": str(tmp / "sandbox"),
            "JWT_SECRET": "test-secret-key-at-least-32-chars-long-nexus!",
            "ENCRYPTION_KEY": "test-encryption-key-for-fernet-isolation-1234",
            "OPENAI_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
            "GEMINI_API_KEY": "",
        }
    )
    env.pop("NEXUS_API_KEY", None)
    log_path = tmp / "mcp_http_server.log"
    log_file = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(  # noqa: S603 - fixed local test command with sys.executable
        [sys.executable, "main.py", "mcp", "--transport", "streamable-http", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        import time

        started = time.monotonic()
        while time.monotonic() - started < 45.0:
            if proc.poll() is not None:
                log_file.flush()
                raise AssertionError("MCP HTTP server exited early:\n" + log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            log_file.flush()
            raise AssertionError("MCP HTTP server did not listen in time:\n" + log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
        yield {"url": f"http://127.0.0.1:{port}/mcp", "port": port, "proc": proc, "log_path": log_path}
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        log_file.close()


def _run_http_client_call(url: str, tool_name: str, arguments: dict) -> dict:
    """Open a real Streamable HTTP SDK session, call one NEXUS MCP tool, return parsed JSON."""

    async def _run() -> dict:
        async with httpx.AsyncClient(timeout=30.0) as http:
            ctx = streamable_http_client(url, http_client=http)
            streams = await ctx.__aenter__()
            read, write = streams[0], streams[1]
            session_ctx = ClientSession(read, write)
            try:
                session = await session_ctx.__aenter__()
                try:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments)
                    return json.loads(_result_text(result))
                finally:
                    with suppress(Exception):
                        await session_ctx.__aexit__(None, None, None)
            finally:
                with suppress(Exception):
                    await ctx.__aexit__(None, None, None)

    return asyncio.run(_run())


@pytest.mark.mcp
@pytest.mark.integration
def test_streamable_http_real_client_lifecycle_and_errors(mcp_http_server: dict):
    url = mcp_http_server["url"]
    assert mcp_http_server["proc"].poll() is None

    async def _run() -> None:
        async with httpx.AsyncClient(timeout=30.0) as http:  # noqa: SIM117
            async with streamable_http_client(url, http_client=http) as streams:  # noqa: SIM117
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    assert init.server_info.name == "nexus-toolx"
                    tools = await session.list_tools()
                    names = {t.name for t in tools.tools}
                    assert {"nexus_discover_tools", "nexus_execute_tool"} <= names
                    assert len(names) == 9

                    discovered = await session.call_tool("nexus_discover_tools", {"query": "calculator", "page_size": 20})
                    payload = json.loads(_result_text(discovered))
                    calc_id = next(i["id"] for i in payload["items"] if i["full_name"] == "nexus.math.calculator")

                    executed = await session.call_tool(
                        "nexus_execute_tool",
                        {"tool_id": calc_id, "params_json": json.dumps({"expression": "6*7"})},
                    )
                    out = json.loads(_result_text(executed))
                    assert out["status"] == "success"
                    assert out["output"]["result"] == 42.0

                    # Unknown tool is reported as an error result, never fabricated success.
                    missing = await session.call_tool("nexus_tool_that_does_not_exist", {})
                    assert bool(getattr(missing, "is_error", False)) or "unknown tool" in _result_text(missing).lower()

        # Reconnect: a fresh transport + session against the same running server.
        async with httpx.AsyncClient(timeout=30.0) as http2:  # noqa: SIM117
            async with streamable_http_client(url, http_client=http2) as streams2:
                async with ClientSession(streams2[0], streams2[1]) as session2:
                    init2 = await session2.initialize()
                    assert init2.server_info.name == "nexus-toolx"
                    ping = await session2.send_ping()
                    assert ping is not None

    asyncio.run(_run())


@pytest.mark.mcp
@pytest.mark.integration
def test_federation_streamable_http_discover_health_approval_and_remote_execute(client: TestClient, mcp_http_server: dict):
    url = mcp_http_server["url"]

    def _register(tenant: str, email: str, role: str) -> dict[str, str]:
        resp = client.post(
            "/api/v1/auth/register",
            json={"tenant_slug": tenant, "email": email, "display_name": email, "password": PASSWORD, "role": role},
        )
        assert resp.status_code == 201, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    admin = _register("http-fed", "admin@http-fed.example", "admin")
    dev = _register("http-fed", "dev@http-fed.example", "developer")

    created = client.post(
        "/api/v1/federation/connections",
        headers=admin,
        json={"name": "nexus-self-http", "transport": "streamable-http", "endpoint": url, "timeout_seconds": 30.0},
    )
    assert created.status_code == 201, created.text
    conn_id = created.json()["id"]

    # Real ping round-trip over Streamable HTTP.
    health = client.post(f"/api/v1/federation/connections/{conn_id}/health", headers=admin)
    assert health.status_code == 200, health.text
    assert health.json()["status"] == "healthy"
    assert health.json().get("connectivity_proof") == "ping_ok"

    # Real discovery over Streamable HTTP.
    discovered = client.post(f"/api/v1/federation/connections/{conn_id}/discover", headers=admin)
    assert discovered.status_code == 200, discovered.text
    dbody = discovered.json()
    assert "nexus_execute_tool" in dbody["tools"]
    assert dbody["resources_count"] >= 1
    assert dbody["server_capabilities"] is not None
    assert "nexus_execute_tool" in dbody["newly_imported"]

    with session_scope() as db:
        imported = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.namespace == "mcp.nexus-self-http",
                ToolRegistryRecord.name == "nexus_execute_tool",
            )
        )
        assert imported is not None
        assert imported.trust_status == "UNTRUSTED"
        imported_id = imported.id
        imported.tenant_id = imported.tenant_id  # same tenant as creator; no-op for clarity
        # Simulated administrator trust approval after review (test setup only).
        imported.trust_status = "APPROVED"
        imported.test_status = "passed"
        imported.security_status = "verified"
        db.flush()
        tenant_id = imported.tenant_id
        assert tenant_id

    remote_calc = _run_http_client_call(url, "nexus_discover_tools", {"query": "calculator", "page_size": 20})
    remote_calc_id = next(i["id"] for i in remote_calc["items"] if i["full_name"] == "nexus.math.calculator")

    # Remote tool execution requires a real approved ApprovalRequest for the caller.
    blocked = client.post(
        f"/api/v1/tools/{imported_id}/execute",
        headers=dev,
        json={"params": {"tool_id": remote_calc_id, "params_json": json.dumps({"expression": "8*8"})}, "has_approval": True},
    )
    assert blocked.status_code in {403, 409}, blocked.text
    assert blocked.json()["error"] in {"approval_required", "security_violation", "authorization_error"} or blocked.status_code == 409

    req = client.post(f"/api/v1/tools/{imported_id}/request-approval", headers=dev)
    assert req.status_code == 201, req.text
    approval_id = req.json()["approval_request_id"]
    # Dev cannot approve; admin approves.
    assert client.post(f"/api/v1/approvals/{approval_id}/decide", headers=dev, json={"decision": "approved"}).status_code == 403
    assert client.post(f"/api/v1/approvals/{approval_id}/decide", headers=admin, json={"decision": "approved"}).status_code == 200

    executed = client.post(
        f"/api/v1/tools/{imported_id}/execute",
        headers=dev,
        json={"params": {"tool_id": remote_calc_id, "params_json": json.dumps({"expression": "8*8"})}},
    )
    assert executed.status_code == 200, executed.text
    ebody = executed.json()
    assert ebody["status"] == "success", ebody
    assert ebody["sandbox_mode"] == "external_mcp"
    assert ebody["output"]["status"] == "success"
    assert ebody["output"]["output"]["result"] == 64.0

    revoked = client.post(f"/api/v1/federation/connections/{conn_id}/revoke", headers=admin)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["is_revoked"] is True
    assert revoked.json()["health_status"] == "revoked"
