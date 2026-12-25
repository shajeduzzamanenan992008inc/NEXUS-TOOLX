"""Regression tests for the mission-21 integration verification backbone."""

from __future__ import annotations

import json

import pytest

from integrations.audit import run_integration_audit, run_integration_health, run_integration_test


@pytest.mark.integration
def test_audit_reports_all_checks_passed(isolated_env):
    report = run_integration_audit()
    assert report["overall"] == "PASS"
    assert report["failed_checks"] == []
    for name, check in report["checks"].items():
        assert check["status"] != "FAIL", f"check {name} failed: {check}"
    # Deterministic provider must never be mislabeled as a real model.
    provider_states = {p["provider"]: p["state"] for p in report["checks"]["providers"]["providers"]}
    assert provider_states.get("nexus-local-deterministic") == "DETERMINISTIC_FALLBACK"


@pytest.mark.integration
def test_health_summary_shape(isolated_env):
    report = run_integration_health()
    assert report["overall"] == "PASS"
    for key in ("database", "module_graph", "tool_registry", "ai_providers", "mcp_server",
                "agent_orchestrator", "api_gateway", "security_boundaries"):
        assert key in report["components"], f"missing component {key}"
    assert report["components"]["mcp_server"]["status"] == "PASS"
    assert report["components"]["api_gateway"]["routes"] >= 30


@pytest.mark.integration
def test_e2e_workflow_stages(isolated_env):
    report = run_integration_test()
    by_stage = {s["stage"]: s for s in report["stages"]}
    # Mandatory stages must pass.
    for name in ("auth_jwt", "mcp_e2e_discover_and_execute", "secure_execution_governance",
                 "multi_agent_collaboration", "security_isolation"):
        assert by_stage[name]["status"] == "PASS", f"{name}: {by_stage[name]}"
    # MCP e2e actually discovered and executed the native calculator through the official SDK server.
    assert "nexus_discover_tools" in by_stage["mcp_e2e_discover_and_execute"]["evidence"]["mcp_tools"]
    executed = by_stage["mcp_e2e_discover_and_execute"]["evidence"]["executed_tool"]
    assert executed["status"] == "success"
    assert executed["output"]["result"] == 14.0  # 2+3*4
    # Security stage: untrusted tool blocked and tenants isolated.
    sec = by_stage["security_isolation"]["evidence"]
    assert sec["untrusted_execution_blocked"] is True
    assert sec["cross_tenant_isolated"] is True
    # Without credentials the provider stage must be BLOCKED, never PASSED/FAILED.
    assert by_stage["real_provider_e2e"]["status"] == "BLOCKED"
    assert report["overall"] == "PASS"


@pytest.mark.integration
def test_e2e_report_serializes_to_json(isolated_env):
    report = run_integration_test()
    text = json.dumps(report, default=str)
    assert "nexus.math.calculator" in text or "calculator" in text
