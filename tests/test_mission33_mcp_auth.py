"""Mission 3.3 MCP HTTP authentication guard tests.

Real Streamable HTTP credential/session/isolation tests live in
``tests/test_mission33_mcp_http.py``. This file checks the fail-closed wiring
and rejects the old weak "any 4xx/5xx proves rejection" assertion.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.errors import AuthenticationError, SecurityViolationError
from integrations.mcp_server import _resolve_mcp_principal, create_mcp_server
from storage.database import session_scope


def test_mcp_http_cannot_disable_authentication_explicitly():
    with pytest.raises(SecurityViolationError, match="authentication cannot be disabled"):
        create_mcp_server(transport="streamable-http", require_auth=False)


def test_mcp_http_cannot_disable_authentication_by_setting(monkeypatch: pytest.MonkeyPatch):
    disabled = get_settings().model_copy(update={"mcp_http_require_auth": False})
    monkeypatch.setattr("integrations.mcp_server.get_settings", lambda: disabled)
    with pytest.raises(SecurityViolationError, match="authentication cannot be disabled"):
        create_mcp_server(transport="streamable-http", require_auth=True)


def test_mcp_http_anonymous_and_invalid_requests_return_401():
    server = create_mcp_server(transport="streamable-http", require_auth=True)
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "nexus_discover_tools", "arguments": {"query": ""}},
    }
    base_headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    with TestClient(server.streamable_http_app()) as client:
        for auth_headers in (
            {},
            {"Authorization": "Bearer nx_not-a-real-key"},
            {"Authorization": "Bearer not.a.valid.jwt"},
        ):
            response = client.post("/mcp", headers={**base_headers, **auth_headers}, json=payload)
            assert response.status_code == 401, (auth_headers, response.status_code, response.text)


def test_mcp_http_principal_resolution_has_no_anonymous_fallback(
    isolated_env, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("NEXUS_API_KEY", "nx_should_not_be_used_for_http")
    with session_scope() as db:
        with pytest.raises(AuthenticationError):
            _resolve_mcp_principal(db, require_http_auth=True)
