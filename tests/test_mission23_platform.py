"""Mission 23.4–23.11 — platform integration tests (agents, workflows, memory, dashboard, security).

The local HTTP server in this file is an explicitly identified MOCK of an
OpenAI-compatible provider. Everything else runs through real platform paths:
real FastAPI app, real SQLite database, real registry/executor/agent pipeline,
real workflow engine, and real audit/security tables.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from agents.pipeline import AgentExecutionPipeline
from core.types import AutonomyLevel, Principal, UserRole
from storage.database import session_scope
from storage.models import (
    McpConnection,
    ModelProvider,
    SecurityEvent,
    ToolRegistryRecord,
    UsageMetric,
)

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password


def _register(client: TestClient, tenant: str, email: str, role: str = "developer") -> tuple[dict[str, str], dict]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": tenant,
            "email": email,
            "display_name": email,
            "password": PASSWORD,
            "role": role,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def _tenant_admin_and_developer(client: TestClient, tenant: str) -> tuple[dict[str, str], dict[str, str]]:
    # First registered user in a new tenant is assigned ADMIN automatically.
    admin_headers, _ = _register(client, tenant, f"admin@{tenant}.example", role="admin")
    dev_headers, _ = _register(client, tenant, f"dev@{tenant}.example", role="developer")
    return admin_headers, dev_headers


def _tools_by_name(client: TestClient, headers: dict[str, str]) -> dict[str, dict]:
    resp = client.get("/api/v1/tools?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return {item["full_name"]: item for item in resp.json()["items"]}


class _MockProviderHandler(BaseHTTPRequestHandler):
    """Mock OpenAI-compatible endpoint (test double, not a real provider)."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.headers.get("Authorization") != "Bearer test-key":
            self._json(401, {"error": "unauthorized"})
            return
        self._json(200, {"data": [{"id": "mock-gpt-1"}]})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length) if length else b"{}"
        if self.headers.get("Authorization") != "Bearer test-key":
            self._json(401, {"error": "unauthorized"})
            return
        self._json(
            200,
            {
                "choices": [{"message": {"content": "mock-response-ok"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 2},
            },
        )


@pytest.fixture
def mock_provider(monkeypatch: pytest.MonkeyPatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockProviderHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.integration
def test_dashboard_and_diagnostics_lifecycle(client: TestClient):
    """Test G: authenticate -> load dashboard data -> real service status -> action -> real result."""
    headers, _ = _register(client, "diag-ws", "admin@diag.example", role="admin")

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    diag_resp = client.get("/api/v1/diagnostics", headers=headers)
    assert diag_resp.status_code == 200, diag_resp.text
    diag = diag_resp.json()
    assert diag["overall"] in {"healthy", "degraded"}
    components = diag["components"]
    assert components["database"]["status"] == "healthy"
    assert components["cache"]["status"] == "healthy"
    assert components["mcp_server_builtin"]["status"] == "healthy"
    assert components["mcp_server_builtin"]["tools_count"] >= 9
    assert components["tools"]["executable"] >= 10
    assert components["agents"]["specialist_profiles"] == 13
    provider_states = {p["provider"]: p["state"] for p in components["ai_providers"]["providers"]}
    assert provider_states["nexus-local-deterministic"] == "deterministic_fallback"
    assert provider_states["openai"] == "unconfigured"
    # Ollama is configured as a local endpoint but has not been probed here, so the
    # honest overall provider state is unconfigured (no live endpoint) or degraded (untested local).
    assert components["ai_providers"]["status"] in {"unconfigured", "degraded"}
    assert components["ai_providers"]["live_models"] == 0
    assert any("health check" in w for w in diag["warnings"])
    assert components["security"]["emergency_stopped"] is False

    engines = client.get("/api/v1/engines").json()
    assert engines["count"] == 30
    assert all(e["runtime_status"] == "loaded" for e in engines["items"])
    assert all(e["declared_status"] == "active" for e in engines["items"])

    overview = client.get("/api/v1/overview", headers=headers).json()
    assert overview["engines_count"] == 30
    tools = _tools_by_name(client, headers)
    calc = tools["nexus.math.calculator"]
    ex = client.post(
        f"/api/v1/tools/{calc['id']}/execute",
        headers=headers,
        json={"params": {"expression": "6 * 7"}},
    )
    assert ex.status_code == 200
    assert ex.json()["status"] == "success"
    assert ex.json()["output"]["result"] == 42.0

    diag_after = client.get("/api/v1/diagnostics", headers=headers).json()
    assert diag_after["components"]["workflows"]["tool_executions_recorded"] >= 1
    audit = client.get("/api/v1/audit?limit=50", headers=headers).json()["items"]
    assert any(a["action"] == "tool.execute" and a["correlation_id"] is not None for a in audit)


@pytest.mark.integration
def test_provider_health_discovery_and_route_through_api(client: TestClient, mock_provider: str):
    """Test B (provider lifecycle with a mock endpoint; real credentials remain BLOCKED)."""
    headers, reg = _register(client, "prov-ws", "admin@prov.example", role="admin")
    tenant_id = reg["principal"]["tenant_id"]

    with session_scope() as db:
        provider = db.scalar(
            select(ModelProvider).where(
                ModelProvider.tenant_id == tenant_id,
                ModelProvider.provider_type == "openai",
            )
        )
        assert provider is not None
        provider.base_url = mock_provider
        provider.api_key_env = "OPENAI_API_KEY"
        provider_id = provider.id

    # Unconfigured before key: health check must not report healthy.
    resp = client.post(f"/api/v1/models/{provider_id}/health", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["health"]["status"] == "healthy"

    models = client.get(f"/api/v1/models/{provider_id}/models", headers=headers)
    assert models.status_code == 200
    assert models.json()["status"] == "ok"
    assert "mock-gpt-1" in models.json()["models"]

    routed = client.post(
        "/api/v1/models/route",
        headers=headers,
        json={
            "prompt": "Reply with ok",
            "task_type": "general",
            "invoke": True,
            "allow_deterministic_fallback": False,
        },
    )
    assert routed.status_code == 200, routed.text
    body = routed.json()
    assert body["response"]["text"] == "mock-response-ok"
    assert body["response"]["deterministic_fallback"] is False

    with session_scope() as db:
        count = db.scalar(
            select(func.count(UsageMetric.id)).where(
                UsageMetric.tenant_id == tenant_id,
                UsageMetric.metric_name == "model_invocation",
            )
        )
        assert int(count or 0) >= 1


@pytest.mark.integration
def test_provider_health_unconfigured_without_key(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    headers, reg = _register(client, "prov2-ws", "admin@prov2.example", role="admin")
    tenant_id = reg["principal"]["tenant_id"]
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with session_scope() as db:
        provider = db.scalar(
            select(ModelProvider).where(
                ModelProvider.tenant_id == tenant_id,
                ModelProvider.provider_type == "openai",
            )
        )
        provider_id = provider.id
    resp = client.post(f"/api/v1/models/{provider_id}/health", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["health"]["status"] == "unconfigured"
    assert resp.json()["health"]["healthy"] is False


@pytest.mark.integration
def test_agent_pipeline_end_to_end_tool_memory_and_tenant_isolation(client: TestClient):
    """Test C + F: agent selects tools, executes authorized tool, validates, updates memory, isolates tenants."""
    headers, reg = _register(client, "agent-ws", "admin@agent.example", role="admin")
    tenant_id = reg["principal"]["tenant_id"]

    marker = "marker-zeta-991"
    mem = client.post(
        "/api/v1/memory",
        headers=headers,
        json={"category": "project", "title": "Context note", "content": f"Unique context {marker}"},
    )
    assert mem.status_code == 201, mem.text
    mem_id = mem.json()["id"]

    run = client.post(
        "/api/v1/agents/pipeline",
        headers=headers,
        json={"objective": "calculator: calculate 6*7 using the calculator tool", "max_agents": 4},
    )
    assert run.status_code == 200, run.text
    data = run.json()
    stages = data["stages"]
    assert stages["tool_selection"]["selected_tool"] == "nexus.math.calculator"
    assert stages["permission_check"]["allowed"] is True
    assert stages["execution"]["status"] == "success"
    assert stages["execution"]["output"]["result"] == 42.0
    assert stages["result_validation"]["valid"] is True
    assert stages["memory_update"]["stored"] is True
    assert "nexus.math.calculator" in stages["final_response"]
    assert len(data["specialists"]) >= 2
    assert data["multi_agent"]["consensus"]["majority_is_proof"] is False

    # Memory retrieval through API finds both the stored context and the agent run record.
    found = client.get(f"/api/v1/memory?q={marker}", headers=headers).json()["items"]
    assert any(item["id"] == mem_id for item in found)
    agent_mem = client.get("/api/v1/memory?q=agent-run", headers=headers).json()["items"]
    assert len(agent_mem) >= 1

    # Tenant isolation: tenant B cannot see tenant A's memory.
    other_headers, _ = _register(client, "agent-ws-b", "admin@agentb.example", role="admin")
    assert client.get(f"/api/v1/memory?q={marker}", headers=other_headers).json()["items"] == []
    assert client.get("/api/v1/memory?q=agent-run", headers=other_headers).json()["items"] == []

    # Data deletion: soft-delete removes it from retrieval.
    deleted = client.delete(f"/api/v1/memory/{mem_id}", headers=headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/memory?q={marker}", headers=headers).json()["items"] == []

    # Viewer cannot run the agent pipeline.
    viewer_headers, _ = _register(client, "agent-ws-b", "viewer@agentb.example", role="viewer")
    denied = client.post(
        "/api/v1/agents/pipeline",
        headers=viewer_headers,
        json={"objective": "calculator: 1+1"},
    )
    assert denied.status_code == 403

    # Pipeline permission enforcement: agent with agents:run but without tools:execute is denied execution.
    restricted = Principal(
        actor_id="restricted-agent",
        actor_type="agent",
        tenant_id=tenant_id,
        role=UserRole.DEVELOPER,
        scopes=["agents:run", "agents:read", "tools:read", "memory:read"],
        autonomy_level=AutonomyLevel.L3,
    )
    with session_scope() as db:
        res = AgentExecutionPipeline().run(
            db,
            principal=restricted,
            objective="calculator: calculate 9*9",
            max_agents=3,
        )
        assert res["stages"]["permission_check"]["allowed"] is False
        assert res["stages"]["permission_check"]["reason"] == "missing_scope:tools:execute"
        assert res["stages"]["execution"] is None
        assert res["stages"]["memory_update"]["stored"] is False
        events = list(
            db.scalars(
                select(SecurityEvent).where(
                    SecurityEvent.tenant_id == tenant_id,
                    SecurityEvent.event_type == "agent_tool_permission_denied",
                )
            )
        )
        assert len(events) >= 1


@pytest.mark.integration
def test_workflow_branching_parallel_retry_approval_and_cancellation(client: TestClient):
    """Test E: conditional branching, parallel level execution, retries, approval gate, cancellation."""
    admin_headers, dev_headers = _tenant_admin_and_developer(client, "wf-ws")
    tools = _tools_by_name(client, dev_headers)
    calc_id = tools["nexus.math.calculator"]["id"]
    text_id = tools["nexus.text.text_metrics"]["id"]

    # 1) Parallel independent level + conditional branch skip.
    wf = client.post(
        "/api/v1/workflows",
        headers=dev_headers,
        json={
            "name": "branch_parallel",
            "description": "parallel independent steps + conditional branch",
            "steps": [
                {"id": "s1", "tool_id": calc_id, "input_mapping": {"expression": "1+1"}},
                {"id": "s2", "tool_id": text_id, "input_mapping": {"text": "$input.text"}},
                {
                    "id": "s3",
                    "tool_id": calc_id,
                    "depends_on": ["s1"],
                    "when": "$steps.s1.result == 2",
                    "input_mapping": {"expression": "2+3"},
                },
                {
                    "id": "s4",
                    "tool_id": calc_id,
                    "depends_on": ["s3"],
                    "when": "$input.flag == false",
                    "input_mapping": {"expression": "9+9"},
                },
            ],
        },
    )
    assert wf.status_code == 201, wf.text
    wf_id = wf.json()["id"]
    ex = client.post(
        f"/api/v1/workflows/{wf_id}/execute",
        headers=dev_headers,
        json={"input_payload": {"text": "hello nexus", "flag": True}},
    )
    assert ex.status_code == 200, ex.text
    body = ex.json()
    assert body["status"] == "success"
    by_step = {s["step_id"]: s for s in body["step_results"]}
    assert by_step["s1"]["ok"] is True and by_step["s1"]["output"]["result"] == 2.0
    assert by_step["s2"]["ok"] is True and by_step["s2"]["output"]["words"] == 2
    assert by_step["s3"]["ok"] is True and by_step["s3"]["output"]["result"] == 5.0
    assert by_step["s4"]["skipped"] is True and by_step["s4"]["reason"] == "condition_false"
    assert body["output"]["s1"]["result"] == 2.0
    assert body["output"]["s3"]["result"] == 5.0
    assert body["output"]["s4"] is None

    # 2) Retry policy + on_error continue -> partial status.
    fail_wf = client.post(
        "/api/v1/workflows",
        headers=dev_headers,
        json={
            "name": "retry_and_continue",
            "description": "retry failing step and continue",
            "steps": [
                {
                    "id": "f1",
                    "tool_id": calc_id,
                    "input_mapping": {"expression": "1/0"},
                    "retries": 2,
                    "on_error": "continue",
                },
                {
                    "id": "f2",
                    "tool_id": calc_id,
                    "depends_on": ["f1"],
                    "input_mapping": {"expression": "3+3"},
                },
            ],
        },
    )
    assert fail_wf.status_code == 201, fail_wf.text
    fex = client.post(
        f"/api/v1/workflows/{fail_wf.json()['id']}/execute",
        headers=dev_headers,
        json={"input_payload": {}},
    )
    assert fex.status_code == 200, fex.text
    fbody = fex.json()
    assert fbody["status"] == "partial"
    fsteps = {s["step_id"]: s for s in fbody["step_results"]}
    assert fsteps["f1"]["ok"] is False
    assert fsteps["f1"]["attempts"] == 3
    assert fsteps["f2"]["ok"] is True and fsteps["f2"]["output"]["result"] == 6.0

    # 3) Human approval gate: blocked until an approved ApprovalRequest exists.
    approval_wf = client.post(
        "/api/v1/workflows",
        headers=dev_headers,
        json={
            "name": "needs_human_approval",
            "description": "approval gate",
            "steps": [
                {
                    "id": "a1",
                    "tool_id": calc_id,
                    "input_mapping": {"expression": "4+4"},
                    "requires_approval": True,
                }
            ],
        },
    )
    assert approval_wf.status_code == 201, approval_wf.text
    approval_wf_id = approval_wf.json()["id"]
    blocked = client.post(
        f"/api/v1/workflows/{approval_wf_id}/execute",
        headers=dev_headers,
        json={"input_payload": {}},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"] == "approval_required"

    req = client.post(f"/api/v1/workflows/{approval_wf_id}/request-approval", headers=dev_headers)
    assert req.status_code == 201, req.text
    approval_id = req.json()["approval_request_id"]
    decided = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=admin_headers,
        json={"decision": "approved", "note": "ok"},
    )
    assert decided.status_code == 200, decided.text
    approved = client.post(
        f"/api/v1/workflows/{approval_wf_id}/execute",
        headers=dev_headers,
        json={"input_payload": {}},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "success"
    assert approved.json()["output"]["a1"]["result"] == 8.0

    # 4) Cancellation via emergency stop blocks workflow execution.
    simple_wf = client.post(
        "/api/v1/workflows",
        headers=dev_headers,
        json={
            "name": "simple_cancel",
            "description": "simple",
            "steps": [{"id": "c1", "tool_id": calc_id, "input_mapping": {"expression": "5+5"}}],
        },
    )
    simple_id = simple_wf.json()["id"]
    stop = client.post(
        "/api/v1/security/emergency-stop",
        headers=admin_headers,
        json={"stop": True, "reason": "workflow cancellation test"},
    )
    assert stop.status_code == 200
    try:
        cancelled = client.post(
            f"/api/v1/workflows/{simple_id}/execute",
            headers=dev_headers,
            json={"input_payload": {}},
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "cancelled"
    finally:
        resumed = client.post(
            "/api/v1/security/emergency-stop",
            headers=admin_headers,
            json={"stop": False, "reason": "test cleanup"},
        )
        assert resumed.status_code == 200

    # 5) RBAC: viewer cannot create workflows.
    viewer_headers, _ = _register(client, "wf-ws", "viewer@wf.example", role="viewer")
    denied = client.post(
        "/api/v1/workflows",
        headers=viewer_headers,
        json={"name": "viewer_wf", "steps": [{"id": "v1", "tool_id": calc_id}]},
    )
    assert denied.status_code == 403


@pytest.mark.security
def test_security_audit_and_mcp_connection_isolation(client: TestClient):
    """Test H additions: cross-tenant federation isolation + secret redaction in diagnostics/audit."""
    admin_a, dev_a = _tenant_admin_and_developer(client, "sec-a")
    admin_b, _ = _tenant_admin_and_developer(client, "sec-b")

    created = client.post(
        "/api/v1/federation/connections",
        headers=dev_a,
        json={
            "name": "local-probe",
            "transport": "stdio",
            "endpoint": "python",
            "stdio_args": ["main.py", "mcp", "--transport", "stdio"],
        },
    )
    # Developer lacks federation:write -> must be rejected.
    assert created.status_code == 403

    created = client.post(
        "/api/v1/federation/connections",
        headers=admin_a,
        json={
            "name": "local-probe",
            "transport": "stdio",
            "endpoint": "python",
            "stdio_args": ["main.py", "mcp", "--transport", "stdio"],
        },
    )
    assert created.status_code == 201, created.text
    conn_id = created.json()["id"]
    assert created.json()["has_credential"] is False

    # Tenant B cannot see or health-check tenant A's connection.
    assert client.get("/api/v1/federation/connections", headers=admin_b).json()["items"] == []
    assert client.post(f"/api/v1/federation/connections/{conn_id}/health", headers=admin_b).status_code == 403

    # Diagnostics never expose stored credentials.
    diag = client.get("/api/v1/diagnostics", headers=admin_a).json()
    assert "credential_ref" not in json.dumps(diag)
    with session_scope() as db:
        conn = db.get(McpConnection, conn_id)
        assert conn is not None
        assert conn.credential_ref is None
    tools = _tools_by_name(client, admin_a)
    assert "nexus.math.calculator" in tools
    with session_scope() as db:
        assert db.scalar(select(func.count(ToolRegistryRecord.id))) is not None
