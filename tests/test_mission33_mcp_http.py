"""Mission 3.3 real Streamable HTTP MCP authentication and isolation tests.

Uses the installed MCP SDK 2.4.1 `MCPServer` Streamable HTTP app running in a
subprocess through the real CLI entrypoint. No invented SDK attributes.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password

SEED_SCRIPT = r'''
import json
from datetime import timedelta
from core.types import AutonomyLevel, MemoryCategory, Principal, RegistryScope, ToolSource, TrustStatus, UserRole, utc_now
from execution.permissions.auth import create_api_key, register_user, revoke_api_key
from execution.permissions.rbac import default_scopes_for_role
from memory.engine import PersistentMemoryEngine
from registry.service import ToolRegistryService
from storage.database import init_db, session_scope
from storage.models import Agent

init_db()
out = {}
with session_scope() as db:
    def make(tenant_slug, email):
        user, tenant = register_user(
            db,
            tenant_slug=tenant_slug,
            email=email,
            display_name=email,
            password="StrongPass123!",
            role=UserRole.ADMIN,
        )
        principal = Principal(
            actor_id=user.id,
            actor_type="user",
            tenant_id=tenant.id,
            role=UserRole.ADMIN,
            email=user.email,
            scopes=default_scopes_for_role(UserRole.ADMIN),
            autonomy_level=AutonomyLevel.L3,
        )
        return user, tenant, principal

    user_a, tenant_a, principal_a = make("m33-mcp-a", "admin@m33-mcp-a.example")
    agent_a = Agent(
        tenant_id=tenant_a.id,
        name="m33-mcp-agent-a",
        agent_type="custom",
        platform="mcp",
        role_summary="Mission 3.3 MCP tenant A test agent",
        autonomy_level="L3",
        scopes=default_scopes_for_role(UserRole.ADMIN),
        status="active",
    )
    db.add(agent_a)
    db.flush()
    valid_a, _ = create_api_key(db, principal=principal_a, name="m33-valid-a", agent_id=agent_a.id, scopes=["*"],)
    limited_user, _ = register_user(
        db,
        tenant_slug="m33-mcp-a",
        email="limited@m33-mcp-a.example",
        display_name="Limited Member",
        password="StrongPass123!",
        role=UserRole.DEVELOPER,
    )
    limited_principal = Principal(
        actor_id=limited_user.id,
        actor_type="user",
        tenant_id=tenant_a.id,
        role=UserRole.DEVELOPER,
        email=limited_user.email,
        scopes=["tools:read"],
        autonomy_level=AutonomyLevel.L2,
    )
    limited_a, _ = create_api_key(db, principal=limited_principal, name="m33-limited-a", scopes=["tools:read"])
    expired_a, expired_row = create_api_key(db, principal=principal_a, name="m33-expired-a", agent_id=agent_a.id, scopes=["*"], expires_days=1)
    expired_row.expires_at = utc_now() - timedelta(hours=1)
    revoked_a, revoked_row = create_api_key(db, principal=principal_a, name="m33-revoked-a", agent_id=agent_a.id, scopes=["*"])
    revoke_api_key(db, principal=principal_a, key_id=revoked_row.id)

    user_b, tenant_b, principal_b = make("m33-mcp-b", "admin@m33-mcp-b.example")
    agent_b = Agent(
        tenant_id=tenant_b.id,
        name="m33-mcp-agent-b",
        agent_type="custom",
        platform="mcp",
        role_summary="Mission 3.3 MCP tenant B test agent",
        autonomy_level="L3",
        scopes=default_scopes_for_role(UserRole.ADMIN),
        status="active",
    )
    db.add(agent_b)
    db.flush()
    valid_b, _ = create_api_key(db, principal=principal_b, name="m33-valid-b", agent_id=agent_b.id, scopes=["*"])

    source = "def run(params: dict) -> dict:\n    return {'ok': True, 'owner': 'tenant-a'}\n"
    tool = ToolRegistryService().register_tool(
        db,
        principal=principal_a,
        namespace="mission33.mcp",
        name="tenant_a_private",
        description="Tenant A private MCP isolation tool",
        category="productivity",
        registry_scope=RegistryScope.PERSONAL,
        source=ToolSource.IMPORTED,
        source_code=source,
        license_spdx="MIT",
        trust_status=TrustStatus.VERIFIED,
    )
    memory = PersistentMemoryEngine().create_memory(
        db,
        principal=principal_a,
        category=MemoryCategory.PROJECT,
        title="tenant-a-secret",
        content="tenant a private memory marker",
        source="mission33",
        confidence=0.9,
    )
    out.update(
        {
            "valid_a": valid_a,
            "limited_a": limited_a,
            "expired_a": expired_a,
            "revoked_a": revoked_a,
            "valid_b": valid_b,
            "tool_id": tool.id,
            "memory_id": memory.id,
        }
    )
print(json.dumps(out))
'''


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def mcp_http_server(tmp_path_factory: pytest.TempPathFactory):
    tmp = tmp_path_factory.mktemp("mcp33-http")
    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{(tmp / 'mcp33_http.db').as_posix()}",
            "SANDBOX_WORK_DIR": str(tmp / "sandbox"),
            "JWT_SECRET": "test-secret-key-at-least-32-chars-long-nexus!",
            "ENCRYPTION_KEY": "test-encryption-key-for-fernet-isolation-1234",
            "OPENAI_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
            "GEMINI_API_KEY": "",
            "MCP_HTTP_REQUIRE_AUTH": "true",
            "APP_ENV": "development",
        }
    )
    env.pop("NEXUS_API_KEY", None)
    seeded = subprocess.run(  # noqa: S603 - fixed local seed command with sys.executable
        [sys.executable, "-c", SEED_SCRIPT],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=90,
    )
    if seeded.returncode != 0:
        raise AssertionError(
            "MCP seed script failed:\n" + seeded.stderr[-3000:] + "\n" + seeded.stdout[-1000:]
        )
    seeded_data = json.loads(seeded.stdout.strip().splitlines()[-1])
    assert all(
        seeded_data[key].startswith("nx_")
        for key in ("valid_a", "limited_a", "expired_a", "revoked_a", "valid_b")
    )

    log_path = tmp / "mcp33_http_server.log"
    log_file = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(  # noqa: S603 - fixed local test server command
        [
            sys.executable,
            "main.py",
            "mcp",
            "--transport",
            "streamable-http",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        started = time.monotonic()
        while time.monotonic() - started < 45.0:
            if proc.poll() is not None:
                log_file.flush()
                raise AssertionError(
                    "MCP HTTP server exited early:\n"
                    + log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
                )
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            log_file.flush()
            raise AssertionError(
                "MCP HTTP server did not listen in time:\n"
                + log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            )
        yield {
            "url": f"http://127.0.0.1:{port}/mcp",
            "token_a": seeded_data["valid_a"],
            "token_limited": seeded_data["limited_a"],
            "token_expired": seeded_data["expired_a"],
            "token_revoked": seeded_data["revoked_a"],
            "token_b": seeded_data["valid_b"],
            "tool_id": seeded_data["tool_id"],
        }
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        log_file.close()


def _result_text(result: object) -> str:
    texts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            texts.append(str(text))
    return "\n".join(texts)


def _result_is_error(result: object) -> bool:
    return bool(getattr(result, "isError", False) or getattr(result, "is_error", False))


def _call_http_tool(url: str, token: str, tool_name: str, arguments: dict) -> tuple[bool, str]:
    """Open a real SDK Streamable HTTP session and return (is_error, text)."""

    async def _run() -> tuple[bool, str]:
        async with (
            httpx.AsyncClient(
                timeout=30.0, headers={"Authorization": f"Bearer {token}"}
            ) as http,
            streamable_http_client(url, http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            result = await session.call_tool(tool_name, arguments)
            return _result_is_error(result), _result_text(result)

    return asyncio.run(_run())


def _initialize_body(request_id: int = 1) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "m33-probe", "version": "1.0"},
        },
    }


def _post_raw(url: str, headers: dict[str, str], body: dict) -> httpx.Response:
    async def _run() -> httpx.Response:
        async with httpx.AsyncClient(timeout=20.0) as http:
            return await http.post(
                url,
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                    **headers,
                },
                json=body,
            )

    return asyncio.run(_run())


def test_mcp_http_rejects_missing_invalid_expired_and_revoked_credentials(mcp_http_server: dict):
    url = mcp_http_server["url"]
    body = _initialize_body()
    cases = [
        {},
        {"Authorization": "Bearer nx_not-a-real-key"},
        {"Authorization": "Bearer not.a.valid.jwt"},
        {"Authorization": f"Bearer {mcp_http_server['token_expired']}"},
        {"Authorization": f"Bearer {mcp_http_server['token_revoked']}"},
    ]
    for headers in cases:
        response = _post_raw(url, headers, body)
        assert response.status_code == 401, (headers, response.status_code, response.text)


def test_mcp_http_valid_key_executes_tools_and_enforces_tenant_isolation(mcp_http_server: dict):
    url = mcp_http_server["url"]
    token_a = mcp_http_server["token_a"]
    token_b = mcp_http_server["token_b"]
    tool_id = mcp_http_server["tool_id"]

    err, text = _call_http_tool(url, token_a, "nexus_discover_tools", {"query": "calculator"})
    assert err is False, text
    discovered = json.loads(text)
    assert discovered["total"] >= 1
    assert any(item["full_name"] == "nexus.math.calculator" for item in discovered["items"])

    err, text = _call_http_tool(
        url, token_a, "nexus_execute_tool", {"tool_id": tool_id, "params_json": "{}"}
    )
    assert err is False, text
    executed = json.loads(text)
    assert executed["status"] == "success", executed
    assert executed["output"]["owner"] == "tenant-a", executed

    # Tenant B must not execute Tenant A's private tool.
    err, text = _call_http_tool(
        url, token_b, "nexus_execute_tool", {"tool_id": tool_id, "params_json": "{}"}
    )
    assert err is True, text
    assert "success" not in text.lower(), text

    err, text = _call_http_tool(
        url, token_a, "nexus_memory_search", {"query": "tenant a private memory marker"}
    )
    assert err is False, text
    tenant_a_search = json.loads(text)
    assert isinstance(tenant_a_search, list), tenant_a_search
    assert any(item.get("title") == "tenant-a-secret" for item in tenant_a_search), tenant_a_search

    err, text = _call_http_tool(
        url, token_b, "nexus_memory_search", {"query": "tenant a private memory marker"}
    )
    assert err is False, text
    tenant_b_search = json.loads(text)
    assert isinstance(tenant_b_search, list), tenant_b_search
    assert not any(item.get("title") == "tenant-a-secret" for item in tenant_b_search), tenant_b_search


def test_mcp_http_tool_execution_requires_scopes(mcp_http_server: dict):
    url = mcp_http_server["url"]
    limited = mcp_http_server["token_limited"]
    tool_id = mcp_http_server["tool_id"]

    err, text = _call_http_tool(
        url, limited, "nexus_execute_tool", {"tool_id": tool_id, "params_json": "{}"}
    )
    assert err is True, text

    err, text = _call_http_tool(
        url,
        limited,
        "nexus_memory_store",
        {"category": "project", "title": "limited-write", "content": "must be denied"},
    )
    assert err is True, text

    # The same limited key does hold tools:read, so discovery is allowed.
    err, text = _call_http_tool(url, limited, "nexus_discover_tools", {"query": "calculator"})
    assert err is False, text


def test_mcp_http_session_reuse_is_rejected_for_other_principal(mcp_http_server: dict):
    url = mcp_http_server["url"]
    token_a = mcp_http_server["token_a"]
    token_b = mcp_http_server["token_b"]

    async def _run() -> None:
        async with httpx.AsyncClient(timeout=20.0) as http:
            init = await http.post(
                url,
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {token_a}",
                },
                json=_initialize_body(),
            )
            assert init.status_code == 200, init.text
            session_id = init.headers.get("mcp-session-id")
            assert session_id, "MCP initialize did not return a session id"
            base_headers = {
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "mcp-session-id": session_id,
                "mcp-protocol-version": "2025-06-18",
            }
            notif = await http.post(
                url,
                headers={**base_headers, "Authorization": f"Bearer {token_a}"},
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )
            assert notif.status_code in {200, 202, 204}, notif.text

            same_owner = await http.post(
                url,
                headers={**base_headers, "Authorization": f"Bearer {token_a}"},
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            )
            assert same_owner.status_code == 200, same_owner.text

            other_principal = await http.post(
                url,
                headers={**base_headers, "Authorization": f"Bearer {token_b}"},
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            )
            assert other_principal.status_code == 404, other_principal.text

            anonymous = await http.post(
                url,
                headers=base_headers,
                json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"},
            )
            assert anonymous.status_code == 401, anonymous.text

    asyncio.run(_run())


def test_mcp_http_rejects_bad_origin_and_host(mcp_http_server: dict):
    url = mcp_http_server["url"]
    body = _initialize_body()
    auth = {"Authorization": f"Bearer {mcp_http_server['token_a']}"}

    bad_origin = _post_raw(url, {**auth, "Origin": "http://evil.example"}, body)
    assert bad_origin.status_code in {400, 403, 421}, bad_origin.text

    bad_host = _post_raw(url, {**auth, "Host": "evil.example"}, body)
    assert bad_host.status_code in {400, 403, 421}, bad_host.text
