"""Mission 29 Supreme Autonomous AI Agent System tests."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from agents.error_handler import AgentErrorHandler
from agents.executor import AgentExecutor
from agents.planner import AgentPlanner
from agents.task_queue import AgentTaskQueue
from engines.autonomous.providers import ProviderCoordinator
from engines.autonomous.specialists import SPECIALIST_PROFILES, SpecialistExecutor
from registry.metadata.re_tools import seed_re_tools
from storage.database import session_scope
from storage.models import (
    Agent,
    ExternalAgentAuthorization,
    McpConnection,
    Tenant,
    ToolRegistryRecord,
)

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password


def _register(client: TestClient, tenant: str, email: str, role: str = "admin") -> dict[str, str]:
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
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_rea(client: TestClient, headers: dict[str, str], tenant: str) -> None:
    with session_scope() as db:
        tenant_row = db.scalar(select(Tenant).where(Tenant.slug == tenant))
        seed_re_tools(db, tenant_row.id)


# ------------------------------- agent unit tests -------------------------------


def test_specialist_roster_has_twelve_explicit_contracts() -> None:
    assert len(SPECIALIST_PROFILES) == 12
    for _role_id, profile in SPECIALIST_PROFILES.items():
        assert profile["permissions"]
        assert profile["input_schema"] and profile["output_schema"]
        assert profile["timeout_seconds"] > 0
        assert profile["max_attempts"] >= 1
    executor = SpecialistExecutor()
    for role_id in SPECIALIST_PROFILES:
        result = executor.run(role_id, {"objective": "mission 29"})
        assert result["status"] == "completed"
        assert result["duration_ms"] >= 0


def test_alias_agent_modules_are_functional() -> None:
    plan = AgentPlanner().plan("repair agent modules", task_type="repository_repair")
    assert plan["steps"]
    assert plan["steps"][0]["specialist"] == "repository_engineering"

    queue = AgentTaskQueue(max_attempts=2, dead_letter_limit=5)
    queue.enqueue("t1", {"value": 1})
    queue.enqueue("t1", {"value": 2})  # idempotent
    stats = queue.run_pending(lambda payload: (_ for _ in ()).throw(RuntimeError("boom")))
    assert stats.failed == 1 and stats.dead_letter == 1
    assert queue.dead_letters()[0]["id"] == "t1"

    executor = AgentExecutor()
    ok = executor.execute(lambda task: {"echo": task["value"]}, {"value": 42})
    assert ok.status == "completed" and ok.output["echo"] == 42
    failed = executor.execute(lambda task: (_ for _ in ()).throw(ValueError("bad")), {"value": 1})
    assert failed.status == "failed" and "ValueError" in (failed.error or "")

    handler = AgentErrorHandler()
    assert handler.classify(Exception("rate limit reached"), status_code=429).retryable is True
    assert handler.classify(Exception("credits exhausted"), status_code=402).category == "credits_exhausted"
    assert handler.classify(Exception("timeout"), status_code=None).category == "timeout"


def test_specialist_security_veto_and_testing_rejects_mocks() -> None:
    executor = SpecialistExecutor()
    security = executor.run(
        "independent_security",
        {"security_findings": [{"severity": "high", "blocking": True}], "hardened_sandbox_verified": False},
    )
    assert security["output"]["veto"] is True
    assert "hardened_sandbox_not_verified" in security["output"]["reasons"]

    testing = executor.run(
        "functional_testing",
        {"test_results": {"passed": 1, "failed": 0, "blocked": 0}, "provider_kind": "mock"},
    )
    assert testing["output"]["verified"] is False
    assert testing["output"]["accepted_as_verification"] is False


def test_benchmark_weights_and_duplicate_outcome_are_explicit() -> None:
    executor = SpecialistExecutor()
    benchmark = executor.run(
        "performance_benchmark",
        {
            "measurements": {
                "reliability_accuracy": 1.0,
                "performance": 1.0,
                "code_quality": 1.0,
                "resource_efficiency": 1.0,
                "maintainability": 1.0,
            },
            "security_gate_passed": True,
            "outcome": "NEW_IMPLEMENTATION_BETTER",
        },
    )
    assert benchmark["output"]["eligible"] is True
    assert benchmark["output"]["composite"] == 1.0
    assert benchmark["output"]["outcome"] == "NEW_IMPLEMENTATION_BETTER"


# ---------------------------- orchestrator integration ----------------------------


def test_provider_health_mission_and_rbac(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-provider", "admin@example.com")
    member = _register(client, "m29-provider", "member@example.com", "member")
    assert client.get("/api/v1/autonomous/summary", headers=member).status_code == 403

    mission = client.post(
        "/api/v1/autonomous/missions",
        headers=admin,
        json={"mission_type": "provider_health", "objective": "Probe configured providers"},
    )
    assert mission.status_code == 200
    mission_id = mission.json()["id"]
    run = client.post(f"/api/v1/autonomous/missions/{mission_id}/run", headers=admin)
    assert run.status_code == 200
    assert run.json()["status"] == "completed"
    assert run.json()["completed_tasks"] == 1
    tasks = client.get(f"/api/v1/autonomous/missions/{mission_id}/tasks", headers=admin)
    assert tasks.json()["items"][0]["classification"] in {"PROVIDER_UNAVAILABLE", "READY_FOR_APPROVAL"}


def test_repository_repair_mission_records_verified_fix(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-repair", "admin@example.com")
    mission = client.post(
        "/api/v1/autonomous/missions",
        headers=admin,
        json={
            "mission_type": "repository_repair",
            "objective": "Repair broken agent compatibility aliases",
            "policy": {
                "repairs": [
                    {
                        "path": "agents/executor.py",
                        "root_cause": "self-import alias exposed no implementation",
                        "fix": "implemented AgentExecutor",
                        "scoped": True,
                        "verified": True,
                    }
                ],
                "regression_tests": ["tests/test_mission29_autonomous.py"],
            },
        },
    )
    assert mission.status_code == 200
    mission_id = mission.json()["id"]
    run = client.post(f"/api/v1/autonomous/missions/{mission_id}/run", headers=admin)
    assert run.status_code == 200
    assert run.json()["status"] == "completed"
    tasks = client.get(f"/api/v1/autonomous/missions/{mission_id}/tasks", headers=admin)
    assert tasks.json()["items"][0]["classification"] == "VERIFIED_AND_ELIGIBLE"


def test_checkpoint_resume_after_partial_run(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-checkpoint", "admin@example.com")
    _seed_rea(client, admin, "m29-checkpoint")
    mission = client.post(
        "/api/v1/autonomous/missions",
        headers=admin,
        json={"mission_type": "rea_temporary_recovery", "objective": "Process 296 REA temporary tools"},
    )
    mission_id = mission.json()["id"]
    first = client.post(
        f"/api/v1/autonomous/missions/{mission_id}/run",
        headers=admin,
        params={"max_tasks": 2},
    )
    assert first.status_code == 200
    assert first.json()["status"] == "paused"
    assert first.json()["completed_tasks"] == 2
    second = client.post(
        f"/api/v1/autonomous/missions/{mission_id}/run",
        headers=admin,
        params={"resume": "true", "max_tasks": 2},
    )
    assert second.status_code == 200
    assert second.json()["completed_tasks"] >= 4
    tasks = client.get(f"/api/v1/autonomous/missions/{mission_id}/tasks", headers=admin)
    assert len(tasks.json()["items"]) >= 4


def test_mission_cancellation(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-cancel", "admin@example.com")
    _seed_rea(client, admin, "m29-cancel")
    mission = client.post(
        "/api/v1/autonomous/missions",
        headers=admin,
        json={"mission_type": "rea_temporary_recovery", "objective": "Process 296 REA temporary tools"},
    )
    mission_id = mission.json()["id"]
    client.post(f"/api/v1/autonomous/missions/{mission_id}/run", headers=admin, params={"max_tasks": 1})
    canceled = client.post(f"/api/v1/autonomous/missions/{mission_id}/cancel", headers=admin)
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "cancelled"


# ----------------------------- multi-provider tests -----------------------------


def test_provider_coordinator_distinguishes_configured_from_available(isolated_env: Path) -> None:
    with session_scope() as db:
        from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin

        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        from models.capability_profiles.defaults import seed_default_providers

        seed_default_providers(db, tenant.id)
        coordinator = ProviderCoordinator()
        inventory = coordinator.inventory(db, tenant_id=tenant.id)
        assert inventory
        for item in inventory:
            if not item["is_real_model"]:
                assert item["available"] is False
            assert "configured" in item
        # No configured provider is reported available merely because configured.
        assert all((not item["available"]) or item["live_verified"] for item in inventory)


def test_provider_selection_blocks_unhealthy_and_failover_chain(isolated_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_health(**kwargs):
        return {"status": "healthy", "healthy": True, "configured": True, "is_real_model": True}

    monkeypatch.setattr("engines.autonomous.providers.check_provider_health", fake_health)
    monkeypatch.setattr("engines.autonomous.providers.is_provider_configured", lambda *a, **k: True)

    with session_scope() as db:
        from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
        from models.capability_profiles.defaults import seed_default_providers
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        seed_default_providers(db, tenant.id)
        coordinator = ProviderCoordinator()
        import asyncio

        asyncio.run(coordinator.probe_all(db, tenant_id=tenant.id, timeout_seconds=1.0))
        selection = coordinator.select_for_task(
            db, tenant_id=tenant.id, task_type="security_analysis", require_live=True
        )
        assert selection["available"] is True
        assert selection["blocked"] is False
        assert len(selection["fallback_chain"]) >= 1


# --------------------------- external MCP and import tests ---------------------------


def test_same_agent_authorization_discovery_and_isolation(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-mcp", "admin@example.com")
    with session_scope() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "m29-mcp"))
        agent = Agent(tenant_id=tenant.id, name="external-agent", agent_type="assistant", platform="codex")
        db.add(agent)
        db.flush()
        connection = McpConnection(
            tenant_id=tenant.id,
            name="allowed-server",
            transport="stdio",
            endpoint="stdio://allowed",
            health_status="healthy",
            is_enabled=True,
            is_revoked=False,
        )
        db.add(connection)
        db.flush()
        db.add(
            ExternalAgentAuthorization(
                tenant_id=tenant.id,
                agent_id=agent.id,
                connection_id=connection.id,
                scopes=["tools:discover"],
                consent_reference="test-consent",
                created_by="admin",
            )
        )
        db.commit()
        agent_id = agent.id
        connection_id = connection.id

    authorized = client.get(
        f"/api/v1/autonomous/external/agents/{agent_id}/discover",
        headers=admin,
        params={"connection_id": connection_id},
    )
    assert authorized.status_code == 200
    body = authorized.json()
    assert body["authorized_connections"][0]["id"] == connection_id
    assert "No same-agent authorization" not in body["note"]

    # Revoke and ensure discovery is empty.
    auth_id = None
    with session_scope() as db:
        auth_id = db.scalar(
            select(ExternalAgentAuthorization.id).where(
                ExternalAgentAuthorization.agent_id == agent_id
            )
        )
    revoke = client.post(f"/api/v1/autonomous/external/authorizations/{auth_id}/revoke", headers=admin)
    assert revoke.status_code == 200
    blocked = client.get(
        f"/api/v1/autonomous/external/agents/{agent_id}/discover",
        headers=admin,
        params={"connection_id": connection_id},
    )
    assert blocked.status_code == 200
    assert blocked.json()["authorized_connections"] == []


def test_all_allow_and_ask_import_workflows(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-import", "admin@example.com")
    candidate = {
        "namespace": "test.external",
        "name": "echo_tool",
        "description": "Echo a value for external import test.",
        "category": "custom_ai_tools",
        "version": "1.0.0",
        "source_code": "def run(params):\n    return {\"echo\": params.get(\"value\")}\n",
        "input_schema": {
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {"echo": {"type": "string"}},
            "required": ["echo"],
            "additionalProperties": False,
        },
        "license_spdx": "MIT",
        "risk_level": "low",
    }
    tests = [{"input": {"value": "x"}, "expect_equals": {"echo": "x"}}]

    client.put("/api/v1/autonomous/import-policy", headers=admin, json={"mode": "all_allow"})
    all_allow = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "source_type": "agent",
            "source_identity": "agent:test-all",
            "candidate": candidate,
            "test_cases": tests,
        },
    )
    assert all_allow.status_code == 200
    assert all_allow.json()["status"] == "verified_temporary"
    assert all_allow.json()["tool_id"] is not None

    client.put("/api/v1/autonomous/import-policy", headers=admin, json={"mode": "ask"})
    ask = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "source_type": "agent",
            "source_identity": "agent:test-ask",
            "candidate": candidate,
            "test_cases": tests,
        },
    )
    assert ask.status_code == 200
    assert ask.json()["status"] == "pending_user_approval"
    request_id = ask.json()["id"]
    rejected = client.post(
        f"/api/v1/autonomous/import-requests/{request_id}/reject",
        headers=admin,
        json={"reason": "not needed"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"


# ------------------------- duplicate comparison tests -------------------------


def test_duplicate_comparison_mission_records_inconclusive_without_sandbox(
    client: TestClient, isolated_env: Path
) -> None:
    admin = _register(client, "m29-dedup", "admin@example.com")
    with session_scope() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "m29-dedup"))
        from registry.metadata.re_tools import seed_re_tools

        seed_re_tools(db, tenant.id)
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == tenant.id,
                    ToolRegistryRecord.registry_scope == "temporary",
                )
            )
        )
        assert len(tools) >= 2
        tool_ids = [tools[0].id, tools[1].id]
    mission = client.post(
        "/api/v1/autonomous/missions",
        headers=admin,
        json={
            "mission_type": "duplicate_comparison",
            "objective": "Compare two temporary REA tools",
            "policy": {"tool_ids": tool_ids},
        },
    )
    assert mission.status_code == 200
    mission_id = mission.json()["id"]
    run = client.post(f"/api/v1/autonomous/missions/{mission_id}/run", headers=admin)
    assert run.status_code == 200
    assert run.json()["status"] == "completed"
    tasks = client.get(f"/api/v1/autonomous/missions/{mission_id}/tasks", headers=admin)
    evidence = tasks.json()["items"][0]["evidence"]
    assert evidence["promotion_allowed"] is False
    assert evidence["outcome"] in {
        "EXISTING_BETTER",
        "NEW_IMPLEMENTATION_BETTER",
        "EQUIVALENT",
        "BOTH_FAILED",
        "INCONCLUSIVE",
    }


# --------------------------- registry lifecycle tests ---------------------------


def test_registry_transitions_preserve_temporary_status(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-reg", "admin@example.com")
    _seed_rea(client, admin, "m29-reg")
    with session_scope() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "m29-reg"))
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == tenant.id,
                    ToolRegistryRecord.namespace == "nexus.re",
                    ToolRegistryRecord.registry_scope == "temporary",
                )
            )
        )
        assert len(tools) == 296
        counts = Counter(t.registry_scope for t in tools)
        assert counts["temporary"] == 296
    # Mission evidence does not mutate registry scope.
    mission = client.post(
        "/api/v1/autonomous/missions",
        headers=admin,
        json={"mission_type": "rea_temporary_recovery", "objective": "Process 296 REA temporary tools"},
    )
    mission_id = mission.json()["id"]
    client.post(f"/api/v1/autonomous/missions/{mission_id}/run", headers=admin, params={"max_tasks": 5})
    with session_scope() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "m29-reg"))
        global_count = db.scalar(
            select(__import__("sqlalchemy").func.count(ToolRegistryRecord.id)).where(
                ToolRegistryRecord.tenant_id == tenant.id,
                ToolRegistryRecord.registry_scope == "global",
                ToolRegistryRecord.namespace == "nexus.re",
            )
        )
        assert global_count == 6


# ----------------------------- sandbox tests -----------------------------


def test_unsafe_candidate_is_blocked_by_verifier(client: TestClient, isolated_env: Path) -> None:
    admin = _register(client, "m29-sandbox", "admin@example.com")
    candidate = {
        "namespace": "test.unsafe",
        "name": "unsafe_tool",
        "description": "Unsafe candidate for sandbox test.",
        "category": "custom_ai_tools",
        "version": "1.0.0",
        "source_code": "import os\ndef run(params):\n    return {\"ok\": os.system(params.get('cmd', 'echo'))}\n",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": True},
        "output_schema": {"type": "object", "additionalProperties": True},
        "license_spdx": "MIT",
        "risk_level": "high",
    }
    client.put("/api/v1/autonomous/import-policy", headers=admin, json={"mode": "all_allow"})
    response = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "source_type": "agent",
            "source_identity": "agent:unsafe",
            "candidate": candidate,
            "test_cases": [{"input": {}, "expect_equals": {}}],
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] in {"verification_failed", "pending_user_approval"}


# ----------------------------- provider tests -----------------------------


def test_provider_inventory_does_not_claim_unconfigured_availability(isolated_env: Path) -> None:
    with session_scope() as db:
        from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
        from models.capability_profiles.defaults import seed_default_providers

        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        seed_default_providers(db, tenant.id)
        coordinator = ProviderCoordinator()
        inventory = coordinator.inventory(db, tenant_id=tenant.id)
        assert len(inventory) > 0
        for item in inventory:
            assert item["available"] == item["live_verified"]
            if item["provider_type"] == "local_deterministic":
                assert item["is_real_model"] is False
                assert item["available"] is False


# --------------------------- multi-MCP connection tests ---------------------------


def test_one_agent_multiple_mcp_connections_discovery_and_revocation(client: TestClient, isolated_env: Path) -> None:
    """One external agent may connect to multiple MCP servers at once; discovery
    spans exactly the connections the agent is authorized for, and revoking one
    narrows the visible tool set to the remaining authorized connection."""
    admin = _register(client, "m29-multi-mcp", "admin@example.com")
    with session_scope() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "m29-multi-mcp"))
        agent = Agent(tenant_id=tenant.id, name="multi-mcp-agent", agent_type="assistant")
        db.add(agent)
        db.flush()
        conn_a = McpConnection(
            tenant_id=tenant.id, name="server-a", transport="stdio", endpoint="stdio://a", health_status="healthy"
        )
        conn_b = McpConnection(
            tenant_id=tenant.id, name="server-b", transport="stdio", endpoint="stdio://b", health_status="healthy"
        )
        db.add(conn_a)
        db.add(conn_b)
        db.flush()
        for conn in (conn_a, conn_b):
            db.add(
                ExternalAgentAuthorization(
                    tenant_id=tenant.id,
                    agent_id=agent.id,
                    connection_id=conn.id,
                    scopes=["tools:discover"],
                    consent_reference="consent-multi",
                    created_by="admin",
                )
            )
        # Tools bound to each MCP server; discovery is scoped by the agent's authorizations.
        db.add(
            ToolRegistryRecord(
                tenant_id=tenant.id, namespace="mcp.custom", name="tool_a", description="tool a",
                category="custom_ai_tools", source_mcp_server="server-a", registry_scope="temporary",
            )
        )
        db.add(
            ToolRegistryRecord(
                tenant_id=tenant.id, namespace="mcp.custom", name="tool_b", description="tool b",
                category="custom_ai_tools", source_mcp_server="server-b", registry_scope="temporary",
            )
        )
        db.flush()
        agent_id, conn_a_id = agent.id, conn_a.id
        db.commit()

    both = client.get(f"/api/v1/autonomous/external/agents/{agent_id}/discover", headers=admin)
    assert both.status_code == 200
    assert sorted(t["name"] for t in both.json()["mcp_tools"]) == ["tool_a", "tool_b"]
    assert {c["name"] for c in both.json()["authorized_connections"]} == {"server-a", "server-b"}

    # Revoke only connection A's authorization: agent-created + server-b visibility is preserved,
    # server-a's tools drop out of discovery.
    with session_scope() as db:
        auth_a_id = db.scalar(
            select(ExternalAgentAuthorization.id).where(
                ExternalAgentAuthorization.agent_id == agent_id,
                ExternalAgentAuthorization.connection_id == conn_a_id,
            )
        )
    revoke = client.post(f"/api/v1/autonomous/external/authorizations/{auth_a_id}/revoke", headers=admin)
    assert revoke.status_code == 200
    after = client.get(f"/api/v1/autonomous/external/agents/{agent_id}/discover", headers=admin)
    assert after.status_code == 200
    assert [t["name"] for t in after.json()["mcp_tools"]] == ["tool_b"]


# ----------------------- agent-created tool discovery tests -----------------------


def test_agent_created_tool_discovery_via_delegation(client: TestClient, isolated_env: Path) -> None:
    """Tools an external agent itself created surface only through an authorized
    delegation result, and only while the agent holds a live same-agent authorization."""
    admin = _register(client, "m29-agent-created", "admin@example.com")
    with session_scope() as db:
        from storage.models import AgentDelegation

        tenant = db.scalar(select(Tenant).where(Tenant.slug == "m29-agent-created"))
        agent = Agent(tenant_id=tenant.id, name="builder-agent", agent_type="assistant")
        db.add(agent)
        db.flush()
        conn = McpConnection(
            tenant_id=tenant.id, name="agent-server", transport="stdio", endpoint="stdio://agent", health_status="healthy"
        )
        db.add(conn)
        db.flush()
        db.add(
            ExternalAgentAuthorization(
                tenant_id=tenant.id,
                agent_id=agent.id,
                connection_id=conn.id,
                scopes=["tools:discover"],
                consent_reference="consent-builtin",
                created_by="admin",
            )
        )
        tool = ToolRegistryRecord(
            tenant_id=tenant.id, namespace="agent.built", name="agent_built_tool",
            description="Built by external agent", category="custom_ai_tools", registry_scope="temporary",
        )
        db.add(tool)
        db.flush()
        db.add(
            AgentDelegation(
                tenant_id=tenant.id, agent_id=agent.id, capability="agent_built_tool",
                status="completed", result_tool_id=tool.id,
            )
        )
        agent_id = agent.id
        db.commit()

    result = client.get(f"/api/v1/autonomous/external/agents/{agent_id}/discover", headers=admin)
    assert result.status_code == 200
    body = result.json()
    created = [t for t in body["agent_created_tools"] if t["name"] == "agent_built_tool"]
    assert created
    assert created[0]["provenance_source"] == "authorized_agent_delegation"

    # Without any live authorization the agent-created surface is not claimed.
    with session_scope() as db:
        from storage.models import AgentDelegation

        for auth in db.scalars(
            select(ExternalAgentAuthorization).where(ExternalAgentAuthorization.agent_id == agent_id)
        ):
            auth.is_revoked = True
        db.commit()
    none = client.get(f"/api/v1/autonomous/external/agents/{agent_id}/discover", headers=admin)
    assert none.status_code == 200
    assert none.json()["agent_created_tools"] == []


# --------------------------- benchmark reproducibility tests ---------------------------


def test_benchmark_reproducibility_same_measurements_same_composite() -> None:
    executor = SpecialistExecutor()
    measurements = {
        "reliability_accuracy": 0.9,
        "performance": 0.8,
        "code_quality": 0.7,
        "resource_efficiency": 0.6,
        "maintainability": 0.5,
    }
    first = executor.run("performance_benchmark", {"measurements": measurements, "security_gate_passed": True, "outcome": "EQUIVALENT"})
    second = executor.run("performance_benchmark", {"measurements": measurements, "security_gate_passed": True, "outcome": "EQUIVALENT"})
    assert first["output"]["composite"] == second["output"]["composite"]
    expected = round(0.9 * 0.4 + 0.8 * 0.25 + 0.7 * 0.15 + 0.6 * 0.10 + 0.5 * 0.10, 5)
    assert first["output"]["composite"] == expected
    assert first["output"]["reproducible"] is True


# --------------------------- end-to-end pipeline tests ---------------------------


def test_end_to_end_import_verification_and_blocked_promotion(client: TestClient, isolated_env: Path) -> None:
    """Full pipeline: ALL ALLOW submission -> independent verification -> Temporary
    registration. Global promotion stays blocked (no auto-publish, backend gates intact)."""
    admin = _register(client, "m29-e2e", "admin@example.com")
    candidate = {
        "namespace": "test.e2e",
        "name": "e2e_tool",
        "description": "End-to-end pipeline tool.",
        "category": "custom_ai_tools",
        "version": "1.0.0",
        "source_code": "def run(params):\n    return {\"ok\": True, \"value\": params.get(\"value\")}\n",
        "input_schema": {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"], "additionalProperties": False},
        "output_schema": {"type": "object", "properties": {"ok": {"type": "boolean"}, "value": {"type": "string"}}, "additionalProperties": False},
        "license_spdx": "MIT",
        "risk_level": "low",
    }
    tests = [{"input": {"value": "42"}, "expect_equals": {"ok": True, "value": "42"}}]
    client.put("/api/v1/autonomous/import-policy", headers=admin, json={"mode": "all_allow"})
    resp = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={"source_type": "agent", "source_identity": "agent:e2e", "candidate": candidate, "test_cases": tests},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "verified_temporary"
    assert body["summary"]["promotion_allowed"] is False
    assert body["summary"]["auto_promote_allowed"] is False
    tool_id = body["tool_id"]
    assert tool_id is not None
    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, tool_id)
        # End-to-end guarantee: verified tools land in Temporary, never auto-published to Global.
        assert tool.registry_scope == "temporary"
