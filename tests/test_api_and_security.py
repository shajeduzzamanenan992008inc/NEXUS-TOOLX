"""Integration and security tests for FastAPI gateway, auth, RBAC, tenant isolation, factory, DAGs, and RE guardrails."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def _auth_header(client: TestClient, tenant: str, email: str, password: str = "StrongPass123!") -> tuple[dict[str, str], dict]:  # noqa: S107
    resp = client.post(
        "/api/v1/auth/register",
        json={"tenant_slug": tenant, "email": email, "display_name": email, "password": password},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


@pytest.mark.security
@pytest.mark.integration
def test_auth_required_and_tenant_isolation(client: TestClient):
    assert client.get("/api/v1/tools").status_code == 401
    assert client.get("/api/v1/memory").status_code == 401

    h_a, _ = _auth_header(client, "tenant-a", "alice@a.example")
    h_b, _ = _auth_header(client, "tenant-b", "bob@b.example")

    # Tenant A stores private memory
    m = client.post(
        "/api/v1/memory",
        headers=h_a,
        json={"category": "project", "title": "Secret roadmap A", "content": "Internal alpha plan for Tenant A only"},
    )
    assert m.status_code == 201
    mem_id = m.json()["id"]

    # Tenant B cannot read or delete Tenant A's memory
    b_list = client.get("/api/v1/memory", headers=h_b).json()["items"]
    assert all(item["id"] != mem_id for item in b_list)
    assert client.delete(f"/api/v1/memory/{mem_id}", headers=h_b).status_code == 403

    # Secret storage in ordinary memory is blocked
    bad_mem = client.post(
        "/api/v1/memory",
        headers=h_a,
        json={"category": "semantic", "title": "Oops key", "content": "token sk-1234567890abcdefghijklmnop"},
    )
    assert bad_mem.status_code == 403


@pytest.mark.integration
def test_native_tools_verification_and_workflow_composition(client: TestClient):
    headers, _ = _auth_header(client, "default", "admin@nexus.example")

    tools = client.get("/api/v1/tools", headers=headers).json()["items"]
    by_name = {t["full_name"]: t for t in tools}
    assert "nexus.math.calculator" in by_name
    assert "nexus.text.text_metrics" in by_name
    assert "nexus.security.digest_hash" in by_name

    # Execute math tool
    calc_id = by_name["nexus.math.calculator"]["id"]
    ex = client.post(f"/api/v1/tools/{calc_id}/execute", headers=headers, json={"params": {"expression": "sqrt(144) + 8"}})
    assert ex.status_code == 200
    assert ex.json()["output"]["result"] == 20.0

    # Verify tool suite
    ver = client.post(
        f"/api/v1/tools/{calc_id}/verify",
        headers=headers,
        json={"test_cases": [{"input": {"expression": "2 + 3 * 4"}, "expect_equals": {"result": 14.0}}]},
    )
    assert ver.status_code == 200
    assert ver.json()["status"] == "passed"

    # Build and execute composed DAG workflow
    wf = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "name": "metrics_and_hash",
            "description": "Compute metrics and SHA-256 digest",
            "steps": [
                {"id": "s1", "tool_id": by_name["nexus.text.text_metrics"]["id"], "input_mapping": {"text": "$input.text"}},
                {"id": "s2", "tool_id": by_name["nexus.security.digest_hash"]["id"], "depends_on": ["s1"], "input_mapping": {"content": "$input.text"}},
            ],
        },
    )
    assert wf.status_code == 201
    wf_id = wf.json()["id"]
    wex = client.post(f"/api/v1/workflows/{wf_id}/execute", headers=headers, json={"input_payload": {"text": "hello nexus"}})
    assert wex.status_code == 200
    assert wex.json()["status"] == "success"
    assert wex.json()["output"]["s1"]["words"] == 2
    assert len(wex.json()["output"]["s2"]["digest"]) == 64

    # Cycle detection blocks cyclic DAG
    cyc = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "name": "cyclic_bad",
            "steps": [
                {"id": "a", "tool_id": calc_id, "depends_on": ["b"]},
                {"id": "b", "tool_id": calc_id, "depends_on": ["a"]},
            ],
        },
    )
    assert cyc.status_code == 422


@pytest.mark.security
@pytest.mark.integration
def test_factory_import_ssrf_and_reverse_engineering_guardrails(client: TestClient):
    headers, _ = _auth_header(client, "sec-ws", "sec@nexus.example")

    # Factory creates safe sandbox-tested tool
    safe_tool = client.post(
        "/api/v1/tools/factory",
        headers=headers,
        json={
            "namespace": "custom.math",
            "name": "double_sum",
            "description": "Double the sum of provided numbers",
            "category": "mathematics",
            "source_code": "def run(params: dict) -> dict:\n    return {'total': sum(params.get('nums', [])) * 2}\n",
            "smoke_test_input": {"nums": [2, 3, 5]},
            "force_create": True,
        },
    )
    assert safe_tool.status_code == 201, safe_tool.text
    assert safe_tool.json()["smoke_test"]["passed"] is True
    assert safe_tool.json()["smoke_test"]["output"] == {"total": 20}
    assert safe_tool.json()["tool"]["trust_status"] == "TESTED"
    assert safe_tool.json()["tool"]["registry_scope"] == "personal"

    # Factory blocks unsafe code importing os
    unsafe = client.post(
        "/api/v1/tools/factory",
        headers=headers,
        json={
            "namespace": "evil.ns",
            "name": "steal_env",
            "description": "Unsafe tool",
            "category": "custom_ai_tools",
            "source_code": "import os\ndef run(params):\n    return dict(os.environ)\n",
            "force_create": True,
        },
    )
    assert unsafe.status_code == 403

    # Reverse engineering blocks bypass/DRM requests
    blocked_re = client.post(
        "/api/v1/reverse-engineering/format",
        headers=headers,
        json={"header_hex": "4d5a", "objective": "bypass license check and crack software"},
    )
    assert blocked_re.status_code == 403

    # Legitimate RE format check works
    ok_re = client.post(
        "/api/v1/reverse-engineering/format",
        headers=headers,
        json={"header_hex": "89504e470d0a", "objective": "authorized format inspection"},
    )
    assert ok_re.status_code == 200
    assert ok_re.json()["format"] == "PNG Image"

    # Federation blocks cloud metadata SSRF endpoint
    ssrf = client.post(
        "/api/v1/federation/connections",
        headers=headers,
        json={"name": "meta", "transport": "streamable-http", "endpoint": "http://169.254.169.254/latest/meta-data"},
    )
    assert ssrf.status_code == 403

    # Security events were logged
    posture = client.get("/api/v1/security/posture", headers=headers).json()
    assert posture["summary"]["blocked_events_total"] >= 3


@pytest.mark.integration
def test_model_router_honesty_and_orchestrator(client: TestClient):
    headers, _ = _auth_header(client, "default", "ops@nexus.example")

    models = client.get("/api/v1/models", headers=headers).json()
    by_name = {p["name"]: p for p in models["providers"]}
    assert by_name["openai"]["configured"] is False
    assert by_name["anthropic"]["configured"] is False
    assert by_name["nexus-local-deterministic"]["configured"] is True

    # Route and invoke deterministic fallback
    routed = client.post(
        "/api/v1/models/route",
        headers=headers,
        json={"prompt": "Evaluate index choices", "invoke": True, "allow_deterministic_fallback": True},
    )
    assert routed.status_code == 200
    assert "local-deterministic" in routed.json()["response"]["text"]

    # Orchestrator integrates layers cleanly
    orch = client.post(
        "/api/v1/orchestrate",
        headers=headers,
        json={"objective": "Plan a secure data pipeline with verification tests", "max_agents": 4},
    )
    assert orch.status_code == 200
    data = orch.json()
    assert len(data["plan"]["phases"]) == 5
    assert data["multi_agent"]["consensus"]["majority_is_proof"] is False
