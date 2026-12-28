"""Tests for the final three-registry structure: Global, Temporary, and Quarantine."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.types import Principal
from registry.service import ToolRegistryService
from storage.database import session_scope
from storage.models import (
    ApprovalRequest,
    EvaluationRun,
    SecurityFinding,
    TemporaryRegistry,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
    VerificationRun,
)

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password

PASSING_TEST_CASES: list[dict[str, Any]] = [
    {
        "name": "name_echo",
        "input": {"name": "sentinel"},
        "expect_keys": ["ok", "name"],
        "expect_equals": {"ok": True, "name": "sentinel"},
    }
]
FAILING_TEST_CASES: list[dict[str, Any]] = [
    {
        "name": "deliberate_mismatch",
        "input": {"name": "actual"},
        "expect_equals": {"name": "different"},
    }
]


def _register(
    client: TestClient, tenant: str, email: str, role: str = "developer"
) -> tuple[dict[str, str], dict[str, Any]]:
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


def _make_tool(
    client: TestClient,
    headers: dict[str, str],
    name: str,
    *,
    namespace: str = "custom.registry",
    registry_scope: str = "personal",
    source_code: str | None = None,
) -> dict[str, Any]:
    code = source_code or (
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )
    resp = client.post(
        "/api/v1/tools/factory",
        headers=headers,
        json={
            "namespace": namespace,
            "name": name,
            "description": f"Registry test tool {name}",
            "category": "productivity",
            "registry_scope": registry_scope,
            "source_code": code,
            "smoke_test_input": {"name": "smoke"},
            "force_create": True,
        },
    )
    assert resp.status_code == 201, resp.text
    tool = resp.json()["tool"]
    assert tool["registry_scope"] == "personal"
    return tool


def _tool_row(tool_id: str) -> dict[str, Any]:
    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, tool_id)
        assert tool is not None
        return {
            "id": tool.id,
            "tenant_id": tool.tenant_id,
            "registry_scope": tool.registry_scope,
            "trust_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "version": tool.version,
            "is_revoked": tool.is_revoked,
        }


def _set_tool(tool_id: str, **fields: Any) -> None:
    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, tool_id)
        assert tool is not None
        for key, value in fields.items():
            setattr(tool, key, value)
        db.flush()


def _global_names(client: TestClient, headers: dict[str, str]) -> dict[str, dict[str, Any]]:
    resp = client.get("/api/v1/registries/global?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return {item["full_name"]: item for item in resp.json()["items"]}


def _temp_entry(
    client: TestClient, headers: dict[str, str], name: str
) -> dict[str, Any] | None:
    resp = client.get("/api/v1/registries/temporary?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return next((item for item in resp.json()["items"] if item["name"] == name), None)


def _quarantine_entry(
    client: TestClient, headers: dict[str, str], name: str
) -> dict[str, Any] | None:
    resp = client.get("/api/v1/registries/quarantine?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return next((item for item in resp.json()["items"] if item["name"] == name), None)


def _submit(
    client: TestClient,
    headers: dict[str, str],
    tool_id: str,
    **extra: Any,
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/registries/temporary/submit",
        headers=headers,
        json={"tool_id": tool_id, **extra},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _promote_ready_tool(
    client: TestClient, admin: dict[str, str], dev: dict[str, str], name: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    tool = _make_tool(client, dev, name)
    sid = _submit(client, dev, tool["id"])["submission_id"]
    verified = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"suite_name": "promotion_flow", "test_cases": PASSING_TEST_CASES},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "READY_FOR_PUBLICATION", verified.text
    promoted = client.post(f"/api/v1/tools/{tool['id']}/promote", headers=dev)
    assert promoted.status_code == 200, promoted.text
    return tool, promoted.json()


@pytest.mark.integration
def test_global_registry_contains_only_verified_approved_public_tools(client: TestClient):
    admin, _ = _register(client, "reg-global", "admin@reg-global.example", role="admin")
    assert client.get("/api/v1/registries/global").status_code == 401

    global_resp = client.get("/api/v1/registries/global?page_size=100", headers=admin)
    assert global_resp.status_code == 200, global_resp.text
    body = global_resp.json()
    assert body["registry"] == "global"
    assert body["criteria"] == ["Verified", "Approved", "Publicly Available"]
    by_name = {item["full_name"]: item for item in body["items"]}
    assert "nexus.math.calculator" in by_name
    for item in body["items"]:
        assert item["registry"] == "global"
        assert item["visibility"] == "public"
        assert item["registry_scope"] == "global"
        assert item["trust_status"] == "APPROVED"
        assert item["test_status"] in {"passed", "approved"}
        assert item["security_status"] not in {"failed", "quarantined", "suspicious", "blocked", "rejected"}
        assert item["execution_status"] == "enabled"
        assert item["lifecycle_status"] == "active"

    # Direct registration can never publish into the Global/Temporary registries.
    direct_global = _make_tool(client, admin, "direct_global", registry_scope="global")
    direct_temp = _make_tool(client, admin, "direct_temp", registry_scope="temporary")
    assert _tool_row(direct_global["id"])["registry_scope"] == "personal"
    assert _tool_row(direct_temp["id"])["registry_scope"] == "personal"
    assert direct_global["full_name"] not in _global_names(client, admin)

    # Another tenant can read the public Global Registry, but not Temporary/Quarantine lists.
    other_admin, _ = _register(client, "reg-global-other", "admin@reg-global-other.example", role="admin")
    other_member, _ = _register(client, "reg-global-other", "member@reg-global-other.example", role="member")
    other_global = client.get("/api/v1/registries/global?page_size=100", headers=other_member)
    assert other_global.status_code == 200, other_global.text
    assert "nexus.math.calculator" in {i["full_name"] for i in other_global.json()["items"]}
    assert client.get("/api/v1/registries/temporary", headers=other_member).status_code == 403
    assert client.get("/api/v1/registries/quarantine", headers=other_member).status_code == 403
    assert client.get("/api/v1/registries/temporary", headers=other_admin).json()["total"] == 0

    # A tool that tampers with eligibility flags disappears from the public registry and discovery.
    calc_id = by_name["nexus.math.calculator"]["id"]
    _set_tool(calc_id, trust_status="UNTRUSTED")
    assert "nexus.math.calculator" not in _global_names(client, admin)
    discovered = client.get("/api/v1/tools?page_size=200", headers=admin).json()["items"]
    assert "nexus.math.calculator" not in {i["full_name"] for i in discovered}
    _set_tool(calc_id, trust_status="APPROVED")
    assert "nexus.math.calculator" in _global_names(client, admin)

    # Summary hides Temporary/Quarantine data from non-approvers and reports public totals.
    admin_summary = client.get("/api/v1/registries/summary", headers=admin)
    assert admin_summary.status_code == 200, admin_summary.text
    summary = admin_summary.json()
    assert summary["global"]["total"] >= 9
    assert summary["global"]["visibility"] == "public"
    assert summary["temporary"]["total"] == 0
    assert summary["quarantine"]["total"] == 0
    dev, _ = _register(client, "reg-global", "dev@reg-global.example", role="developer")
    dev_summary = client.get("/api/v1/registries/summary", headers=dev).json()
    assert dev_summary["temporary"]["restricted"] is True
    assert dev_summary["quarantine"]["restricted"] is True
    assert dev_summary["temporary"]["total"] == 0


@pytest.mark.integration
def test_temporary_registry_pause_resume_verify_publish_lifecycle(client: TestClient):
    admin, _ = _register(client, "reg-flow", "admin@reg-flow.example", role="admin")
    dev, _ = _register(client, "reg-flow", "dev@reg-flow.example", role="developer")
    other_admin, _ = _register(client, "reg-flow-other", "admin@reg-flow-other.example", role="admin")
    other_member, _ = _register(client, "reg-flow-other", "member@reg-flow-other.example", role="member")

    tool = _make_tool(client, dev, "flow_tool")
    assert tool["full_name"] not in _global_names(client, admin)

    # Incomplete submission enters Temporary Registry as Pending/Unverified.
    submitted = _submit(client, dev, tool["id"], reason="incomplete global submission")
    sid = submitted["submission_id"]
    assert submitted["registry"] == "temporary"
    assert submitted["status"] == "PENDING_VERIFICATION"
    assert submitted["status_label"] == "Pending"
    row = _tool_row(tool["id"])
    assert row["registry_scope"] == "temporary"
    assert row["execution_status"] == "not_verified"
    assert tool["full_name"] not in _global_names(client, admin)
    discovered = client.get("/api/v1/tools?page_size=200", headers=dev).json()["items"]
    assert tool["full_name"] not in {i["full_name"] for i in discovered}
    assert client.get("/api/v1/tools?scope=temporary", headers=dev).status_code == 403

    temp = client.get("/api/v1/registries/temporary", headers=admin)
    assert temp.status_code == 200, temp.text
    assert any(i["submission_id"] == sid for i in temp.json()["items"])
    assert client.get("/api/v1/registries/temporary", headers=dev).status_code == 403
    assert _temp_entry(client, other_admin, "flow_tool") is None

    # AI limit pause stores the checkpoint; resume returns to Pending.
    paused = client.post(
        f"/api/v1/registries/temporary/{sid}/pause",
        headers=admin,
        json={"reason": "AI provider limit reached", "provider_checkpoint": "openai:gpt-test"},
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["status"] == "AI_LIMIT_PAUSED"
    assert paused.json()["status_label"] == "AI Limit Paused"
    assert paused.json()["ai_provider_checkpoint"] == "openai:gpt-test"
    filtered = client.get("/api/v1/registries/temporary?status=AI_LIMIT_PAUSED", headers=admin).json()
    assert any(i["submission_id"] == sid for i in filtered["items"])
    resumed = client.post(f"/api/v1/registries/temporary/{sid}/resume", headers=admin)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "PENDING_VERIFICATION"
    assert resumed.json()["failure_reason"] is None

    unavailable = client.post(
        f"/api/v1/registries/temporary/{sid}/pause",
        headers=admin,
        json={"reason": "provider outage", "provider_checkpoint": "anthropic", "provider_unavailable": True},
    )
    assert unavailable.status_code == 200, unavailable.text
    assert unavailable.json()["status"] == "PROVIDER_UNAVAILABLE"
    assert unavailable.json()["status_label"] == "AI Limit Paused"
    assert client.post(f"/api/v1/registries/temporary/{sid}/resume", headers=admin).status_code == 200
    assert client.post(f"/api/v1/registries/temporary/{sid}/pause", headers=dev, json={}).status_code == 403

    # Unverified submissions cannot be published.
    early = client.post(
        f"/api/v1/registries/temporary/{sid}/publish", headers=admin, json={"note": "too early"}
    )
    assert early.status_code == 422, early.text
    assert tool["full_name"] not in _global_names(client, admin)

    # Passing registry verification makes it Ready for Approval.
    verified = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"suite_name": "registry_lifecycle", "test_cases": PASSING_TEST_CASES},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "READY_FOR_PUBLICATION"
    assert verified.json()["status_label"] == "Ready for Approval"
    row = _tool_row(tool["id"])
    assert row["trust_status"] == "VERIFIED"
    assert row["test_status"] == "passed"
    with session_scope() as db:
        runs = list(db.scalars(select(VerificationRun).where(VerificationRun.tool_id == tool["id"])))
        assert len(runs) == 1
        assert runs[0].subject_type == "tool_registry"
        assert runs[0].passed is True
        findings = list(db.scalars(select(SecurityFinding).where(SecurityFinding.verification_run_id == runs[0].id)))
        assert findings == []
        tests = list(
            db.scalars(
                select(ToolTest).where(
                    ToolTest.tool_id == tool["id"], ToolTest.test_suite == "registry_lifecycle"
                )
            )
        )
        assert len(tests) == 1 and tests[0].status == "passed"
        evals = list(
            db.scalars(
                select(EvaluationRun).where(
                    EvaluationRun.target_id == tool["id"],
                    EvaluationRun.suite_name == "registry_lifecycle",
                )
            )
        )
        assert len(evals) == 1 and evals[0].status == "passed"

    # Only admins/operators of the owning tenant can publish.
    assert client.post(
        f"/api/v1/registries/temporary/{sid}/publish", headers=dev, json={"note": "nope"}
    ).status_code == 403
    assert client.post(
        f"/api/v1/registries/temporary/{sid}/publish", headers=other_admin, json={"note": "nope"}
    ).status_code == 404
    published = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "verified and approved"},
    )
    assert published.status_code == 200, published.text
    pbody = published.json()
    assert pbody["registry"] == "global"
    assert pbody["status"] == "APPROVED"
    assert pbody["status_label"] == "Approved"
    assert pbody["resolved_at"] is not None
    row = _tool_row(tool["id"])
    assert row["registry_scope"] == "global"
    assert row["trust_status"] == "APPROVED"
    assert row["execution_status"] == "enabled"
    assert row["test_status"] == "passed"
    assert _temp_entry(client, admin, "flow_tool") is None

    # Now it is public: visible in the Global Registry and in another tenant's discovery/execution.
    public = _global_names(client, other_member)
    assert tool["full_name"] in public
    assert public[tool["full_name"]]["registry"] == "global"
    other_tools = client.get("/api/v1/tools?q=flow_tool", headers=other_member).json()["items"]
    assert any(i["full_name"] == tool["full_name"] and i["registry"] == "global" for i in other_tools)
    # Approved public native tools execute across tenants; published external tools stay L3-gated.
    calc_id = public["nexus.math.calculator"]["id"]
    execution = client.post(
        f"/api/v1/tools/{calc_id}/execute",
        headers=other_admin,
        json={"params": {"expression": "6*7"}},
    )
    assert execution.status_code == 200, execution.text
    assert execution.json()["output"]["result"] == 42.0

    summary = client.get("/api/v1/registries/summary", headers=admin).json()
    assert summary["global"]["own_contributions"] >= 1
    assert summary["temporary"]["total"] == 0

    # A new version of a published tool goes back to Temporary Registry for full re-verification.
    with session_scope() as db:
        principal = Principal.model_validate(_principal_for_tool(tool["id"]))
        ToolRegistryService().add_version(
            db,
            principal=principal,
            tool_id=tool["id"],
            version="1.1.0",
            changelog="new version requiring verification",
            source_code="def run(params: dict) -> dict:\n    return {'ok': True, 'v': 2}\n",
        )
    row = _tool_row(tool["id"])
    assert row["registry_scope"] == "temporary"
    assert row["trust_status"] == "UNTRUSTED"
    assert row["test_status"] == "pending"
    assert row["execution_status"] == "not_verified"
    assert tool["full_name"] not in _global_names(client, admin)
    pending = _temp_entry(client, admin, "flow_tool")
    assert pending is not None
    assert pending["status"] == "PENDING_VERIFICATION"
    assert pending["version"] == "1.1.0"
    assert pending["failure_reason"] == "New version requires full verification before Global publication."


def _principal_for_tool(tool_id: str) -> dict[str, Any]:
    """Build a valid principal payload for the tool owner tenant (test helper)."""
    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, tool_id)
        assert tool is not None
        return {
            "actor_id": tool.creator,
            "actor_type": "user",
            "tenant_id": tool.tenant_id,
            "role": "admin",
            "scopes": ["*"],
        }


@pytest.mark.security
@pytest.mark.integration
def test_verification_failures_route_to_quarantine_and_release(client: TestClient):
    admin, _ = _register(client, "reg-quarantine", "admin@reg-quarantine.example", role="admin")
    dev, _ = _register(client, "reg-quarantine", "dev@reg-quarantine.example", role="developer")

    failed_tool = _make_tool(client, dev, "failed_tool")
    suspicious_source = (
        "# suspicious marker: powershell -enc AAAA\n"
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )
    suspicious_tool = _make_tool(client, dev, "suspicious_tool", source_code=suspicious_source)
    secret_literal = "sk-" + "0123456789abcdefghijklmnop"
    critical_source = (
        f"API_KEY = '{secret_literal}'\n"
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )
    critical_tool = _make_tool(client, dev, "critical_tool", source_code=critical_source)
    rejected_tool = _make_tool(client, dev, "rejected_tool")

    subs: dict[str, str] = {}
    for tool in (failed_tool, suspicious_tool, critical_tool, rejected_tool):
        subs[tool["name"]] = _submit(client, dev, tool["id"])["submission_id"]

    # Non-critical verification failure -> Quarantine / Failed.
    failed = client.post(
        f"/api/v1/registries/temporary/{subs['failed_tool']}/verify",
        headers=dev,
        json={"test_cases": FAILING_TEST_CASES},
    )
    assert failed.status_code == 200, failed.text
    fbody = failed.json()
    assert fbody["registry"] == "quarantine"
    assert fbody["quarantine_category"] == "failed"
    assert fbody["status_label"] == "Failed"
    assert fbody["status"] == "VERIFICATION_FAILED"
    assert _tool_row(failed_tool["id"])["trust_status"] == "QUARANTINED"
    assert _tool_row(failed_tool["id"])["execution_status"] == "disabled"
    assert _tool_row(failed_tool["id"])["registry_scope"] == "quarantine"
    assert failed_tool["full_name"] not in _global_names(client, admin)
    assert _temp_entry(client, admin, "failed_tool") is None

    # Suspicious finding -> Quarantine / Suspicious with SECURITY_FAILED.
    suspicious = client.post(
        f"/api/v1/registries/temporary/{subs['suspicious_tool']}/verify",
        headers=dev,
        json={"test_cases": PASSING_TEST_CASES},
    )
    assert suspicious.status_code == 200, suspicious.text
    assert suspicious.json()["registry"] == "quarantine"
    assert suspicious.json()["quarantine_category"] == "suspicious"
    assert suspicious.json()["status_label"] == "Suspicious"
    assert suspicious.json()["status"] == "SECURITY_FAILED"

    # Critical verification failure -> Quarantine / Blocked.
    critical = client.post(
        f"/api/v1/registries/temporary/{subs['critical_tool']}/verify",
        headers=dev,
        json={"test_cases": PASSING_TEST_CASES},
    )
    assert critical.status_code == 200, critical.text
    assert critical.json()["registry"] == "quarantine"
    assert critical.json()["quarantine_category"] == "blocked"
    assert critical.json()["status_label"] == "Blocked"
    assert critical.json()["status"] == "SECURITY_FAILED"

    # Rejected submission -> Quarantine / Blocked with REJECTED.
    rejected = client.post(
        f"/api/v1/registries/temporary/{subs['rejected_tool']}/reject",
        headers=admin,
        json={"reason": "Duplicate submission"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["registry"] == "quarantine"
    assert rejected.json()["quarantine_category"] == "blocked"
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["status_label"] == "Blocked"
    assert client.post(
        f"/api/v1/registries/temporary/{subs['rejected_tool']}/reject",
        headers=dev,
        json={"reason": "nope"},
    ).status_code == 403

    # Quarantine Registry listing + summary counters.
    q_list = client.get("/api/v1/registries/quarantine?page_size=100", headers=admin)
    assert q_list.status_code == 200, q_list.text
    q_names = {i["name"]: i for i in q_list.json()["items"]}
    assert q_names["failed_tool"]["quarantine_category"] == "failed"
    assert q_names["suspicious_tool"]["quarantine_category"] == "suspicious"
    assert q_names["critical_tool"]["quarantine_category"] == "blocked"
    assert q_names["rejected_tool"]["quarantine_category"] == "blocked"
    blocked_list = client.get("/api/v1/registries/quarantine?category=blocked", headers=admin).json()
    assert {i["name"] for i in blocked_list["items"]} == {"critical_tool", "rejected_tool"}
    summary = client.get("/api/v1/registries/summary", headers=admin).json()
    assert summary["quarantine"]["total"] == 4
    assert summary["quarantine"]["categories"]["failed"] == 1
    assert summary["quarantine"]["categories"]["suspicious"] == 1
    assert summary["quarantine"]["categories"]["blocked"] == 2
    assert summary["temporary"]["total"] == 0

    # Quarantined tools cannot execute or enter discovery.
    blocked_exec = client.post(
        f"/api/v1/tools/{failed_tool['id']}/execute", headers=dev, json={"params": {}}
    )
    assert blocked_exec.status_code == 403, blocked_exec.text
    discovered = client.get("/api/v1/tools?page_size=200", headers=dev).json()["items"]
    names = {i["full_name"] for i in discovered}
    assert failed_tool["full_name"] not in names
    assert suspicious_tool["full_name"] not in names
    assert client.get("/api/v1/registries/quarantine", headers=dev).status_code == 403

    # Release returns the tool to Temporary Pending for full re-verification (not directly to Global).
    assert client.post(
        f"/api/v1/registries/quarantine/{failed_tool['id']}/release", headers=dev, json={}
    ).status_code == 403
    released = client.post(
        f"/api/v1/registries/quarantine/{failed_tool['id']}/release",
        headers=admin,
        json={"note": "fixed by contributor; re-verify"},
    )
    assert released.status_code == 200, released.text
    rel = released.json()
    assert rel["registry"] == "temporary"
    assert rel["status"] == "PENDING_VERIFICATION"
    assert rel["status_label"] == "Pending"
    row = _tool_row(failed_tool["id"])
    assert row["registry_scope"] == "temporary"
    assert row["trust_status"] == "ANALYZED"
    assert row["test_status"] == "pending"
    assert row["execution_status"] == "not_verified"
    assert _quarantine_entry(client, admin, "failed_tool") is None
    assert _temp_entry(client, admin, "failed_tool") is not None

    # After release, re-verification and publication work; quarantine cannot be published directly.
    rel_sid = rel["submission_id"]
    assert client.post(
        f"/api/v1/registries/quarantine/{suspicious_tool['id']}/release", headers=admin, json={}
    ).status_code == 200
    check_pass = client.post(
        f"/api/v1/registries/temporary/{rel_sid}/verify",
        headers=dev,
        json={"test_cases": PASSING_TEST_CASES},
    )
    assert check_pass.status_code == 200, check_pass.text
    assert check_pass.json()["status"] == "READY_FOR_PUBLICATION"
    pub = client.post(
        f"/api/v1/registries/temporary/{rel_sid}/publish", headers=admin, json={"note": "re-verified"}
    )
    assert pub.status_code == 200, pub.text
    assert pub.json()["registry"] == "global"
    assert failed_tool["full_name"] in _global_names(client, admin)

    # Releasing a rejected submission returns it to Temporary Pending as well.
    reject_release = client.post(
        f"/api/v1/registries/quarantine/{rejected_tool['id']}/release", headers=admin, json={}
    )
    assert reject_release.status_code == 200, reject_release.text
    assert reject_release.json()["registry"] == "temporary"
    assert reject_release.json()["status"] == "PENDING_VERIFICATION"


@pytest.mark.security
@pytest.mark.integration
def test_manual_quarantine_and_release_of_global_and_private_tools(client: TestClient):
    admin, _ = _register(client, "reg-manual", "admin@reg-manual.example", role="admin")
    dev, _ = _register(client, "reg-manual", "dev@reg-manual.example", role="developer")

    # Publish a tenant-owned tool first so it is a real Global Registry entry.
    public_tool = _make_tool(client, dev, "manual_tool")
    calc_id = public_tool["id"]
    sid = _submit(client, dev, calc_id)["submission_id"]
    assert client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"test_cases": PASSING_TEST_CASES},
    ).status_code == 200
    assert client.post(
        f"/api/v1/registries/temporary/{sid}/publish", headers=admin, json={"note": "publish first"}
    ).status_code == 200
    assert public_tool["full_name"] in _global_names(client, admin)
    assert client.post(
        "/api/v1/registries/quarantine",
        headers=dev,
        json={"tool_id": calc_id, "category": "suspicious", "reason": "nope"},
    ).status_code == 403

    # Quarantine a public Global tool.
    quarantined = client.post(
        "/api/v1/registries/quarantine",
        headers=admin,
        json={"tool_id": calc_id, "category": "suspicious", "reason": "suspicious behavior detected"},
    )
    assert quarantined.status_code == 201, quarantined.text
    qbody = quarantined.json()
    assert qbody["registry"] == "quarantine"
    assert qbody["quarantine_category"] == "suspicious"
    assert qbody["status_label"] == "Suspicious"
    assert public_tool["full_name"] not in _global_names(client, admin)
    assert _quarantine_entry(client, admin, "manual_tool") is not None
    row = _tool_row(calc_id)
    assert row["registry_scope"] == "quarantine"
    assert row["trust_status"] == "QUARANTINED"
    assert row["execution_status"] == "disabled"
    blocked = client.post(
        f"/api/v1/tools/{calc_id}/execute", headers=admin, json={"params": {"name": "blocked"}}
    )
    assert blocked.status_code == 403, blocked.text
    assert client.post(
        "/api/v1/registries/quarantine",
        headers=admin,
        json={"tool_id": calc_id, "category": "failed", "reason": "again"},
    ).status_code == 409

    # Release returns it to Temporary; it must be re-verified and published again before public use.
    released = client.post(
        f"/api/v1/registries/quarantine/{calc_id}/release", headers=admin, json={"note": "false positive"}
    )
    assert released.status_code == 200, released.text
    assert released.json()["registry"] == "temporary"
    assert released.json()["status"] == "PENDING_VERIFICATION"
    assert public_tool["full_name"] not in _global_names(client, admin)
    row = _tool_row(calc_id)
    assert row["trust_status"] == "ANALYZED"
    assert row["test_status"] == "pending"
    assert row["execution_status"] == "not_verified"

    sid = released.json()["submission_id"]
    verified = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=admin,
        json={"test_cases": PASSING_TEST_CASES},
    )
    assert verified.status_code == 200, verified.text
    published = client.post(
        f"/api/v1/registries/temporary/{sid}/publish", headers=admin, json={"note": "restored"}
    )
    assert published.status_code == 200, published.text
    assert published.json()["registry"] == "global"
    assert public_tool["full_name"] in _global_names(client, admin)
    restored_row = _tool_row(calc_id)
    assert restored_row["registry_scope"] == "global"
    assert restored_row["trust_status"] == "APPROVED"
    assert restored_row["execution_status"] == "enabled"
    # Manual quarantine of a private tool restores the private scope on release.
    private_tool = _make_tool(client, dev, "private_tool")
    q_private = client.post(
        "/api/v1/registries/quarantine",
        headers=admin,
        json={"tool_id": private_tool["id"], "category": "failed", "reason": "critical verification failure"},
    )
    assert q_private.status_code == 201, q_private.text
    assert q_private.json()["status_label"] == "Failed"
    assert _temp_entry(client, admin, "private_tool") is None
    rel_private = client.post(
        f"/api/v1/registries/quarantine/{private_tool['id']}/release",
        headers=admin,
        json={"note": "cleared"},
    )
    assert rel_private.status_code == 200, rel_private.text
    assert rel_private.json()["registry"] == "private"
    assert _tool_row(private_tool["id"])["registry_scope"] == "personal"
    assert _quarantine_entry(client, admin, "private_tool") is None
    assert _temp_entry(client, admin, "private_tool") is None
    assert private_tool["full_name"] not in _global_names(client, admin)


@pytest.mark.security
@pytest.mark.integration
def test_approval_flow_bridges_temporary_to_global_and_rejection_to_quarantine(client: TestClient):
    admin, _ = _register(client, "reg-approval", "admin@reg-approval.example", role="admin")
    dev, _ = _register(client, "reg-approval", "dev@reg-approval.example", role="developer")

    # Verified + fully tested tool: promotion enters Temporary as READY_FOR_PUBLICATION, then approval publishes.
    ok_tool, ok_req = _promote_ready_tool(client, admin, dev, "promo_ok")
    assert _tool_row(ok_tool["id"])["registry_scope"] == "temporary"
    assert _temp_entry(client, admin, "promo_ok")["status"] == "READY_FOR_PUBLICATION"
    assert ok_tool["full_name"] not in _global_names(client, admin)
    approved = client.post(
        f"/api/v1/approvals/{ok_req['approval_request_id']}/decide",
        headers=admin,
        json={"decision": "approved", "note": "approved for global publication"},
    )
    assert approved.status_code == 200, approved.text
    row = _tool_row(ok_tool["id"])
    assert row["registry_scope"] == "global"
    assert row["trust_status"] == "APPROVED"
    assert row["execution_status"] == "enabled"
    assert ok_tool["full_name"] in _global_names(client, admin)
    assert _temp_entry(client, admin, "promo_ok") is None

    # Rejected promotion request routes the tool to Quarantine as Blocked.
    reject_tool, reject_req = _promote_ready_tool(client, admin, dev, "promo_reject")
    rejected = client.post(
        f"/api/v1/approvals/{reject_req['approval_request_id']}/decide",
        headers=admin,
        json={"decision": "rejected", "note": "did not meet publication criteria"},
    )
    assert rejected.status_code == 200, rejected.text
    row = _tool_row(reject_tool["id"])
    assert row["registry_scope"] == "quarantine"
    assert row["trust_status"] == "QUARANTINED"
    q_entry = _quarantine_entry(client, admin, "promo_reject")
    assert q_entry is not None
    assert q_entry["quarantine_category"] == "blocked"
    assert q_entry["status"] == "REJECTED"
    assert q_entry["status_label"] == "Blocked"

    # Unverified / untested tools cannot even request global promotion.
    untested = _make_tool(client, dev, "promo_untested")
    denied = client.post(f"/api/v1/tools/{untested['id']}/promote", headers=dev)
    assert denied.status_code == 422, denied.text
    _set_tool(untested["id"], trust_status="VERIFIED", test_status="pending", security_status="verified")
    denied_tests = client.post(f"/api/v1/tools/{untested['id']}/promote", headers=dev)
    assert denied_tests.status_code == 422, denied_tests.text
    assert not _global_names(client, admin).get(untested["full_name"])

    # Hard gate: a pending Temporary submission cannot be approved through the generic approval endpoint.
    gate_tool = _make_tool(client, dev, "promo_gate")
    _submit(client, dev, gate_tool["id"])
    tenant_id = _tool_row(gate_tool["id"])["tenant_id"]
    with session_scope() as db:
        db.add(
            ApprovalRequest(
                id="forced-approval-gate",
                tenant_id=tenant_id,
                requested_by="test",
                action_type="promote_tool_global",
                target_type="tool",
                target_id=gate_tool["id"],
                risk_level="medium",
                status="pending",
                summary="forced approval should fail hard gates",
                payload={"tool_id": gate_tool["id"]},
            )
        )
        db.flush()
    forced = client.post(
        "/api/v1/approvals/forced-approval-gate/decide",
        headers=admin,
        json={"decision": "approved", "note": "force"},
    )
    assert forced.status_code == 422, forced.text
    assert "READY_FOR_PUBLICATION" in forced.text or "Global Registry" in forced.text
    with session_scope() as db:
        req = db.get(ApprovalRequest, "forced-approval-gate")
        assert req is not None and req.status == "pending"
        temp_row = db.scalar(
            TemporaryRegistry.__table__.select().where(TemporaryRegistry.subject_id == gate_tool["id"])
        )
        assert temp_row is not None
    assert _tool_row(gate_tool["id"])["registry_scope"] == "temporary"
    assert gate_tool["full_name"] not in _global_names(client, admin)


@pytest.mark.integration
def test_lifecycle_and_revocation_sync_three_registries(client: TestClient):
    admin, _ = _register(client, "reg-life", "admin@reg-life.example", role="admin")
    dev, _ = _register(client, "reg-life", "dev@reg-life.example", role="developer")

    tool = _make_tool(client, dev, "life_tool")
    quarantined = client.post(
        f"/api/v1/tools/{tool['id']}/lifecycle",
        headers=admin,
        json={"target_status": "QUARANTINED", "note": "security review hold"},
    )
    assert quarantined.status_code == 200, quarantined.text
    assert quarantined.json()["registry"] == "quarantine"
    row = _tool_row(tool["id"])
    assert row["registry_scope"] == "quarantine"
    assert row["trust_status"] == "QUARANTINED"
    assert row["execution_status"] == "disabled"
    q_entry = _quarantine_entry(client, admin, "life_tool")
    assert q_entry is not None
    assert q_entry["quarantine_category"] == "failed"
    assert q_entry["status_label"] == "Failed"

    released = client.post(
        f"/api/v1/tools/{tool['id']}/lifecycle",
        headers=admin,
        json={"target_status": "ANALYZED", "note": "cleared to re-verify"},
    )
    assert released.status_code == 200, released.text
    assert released.json()["registry"] == "private"
    row = _tool_row(tool["id"])
    assert row["registry_scope"] == "personal"
    assert row["trust_status"] == "ANALYZED"
    assert row["test_status"] == "pending"
    assert row["execution_status"] == "not_verified"
    assert _quarantine_entry(client, admin, "life_tool") is None
    assert _temp_entry(client, admin, "life_tool") is None

    # Revoking a Temporary submission blocks it in Quarantine; revoked tools cannot be released.
    rev_tool = _make_tool(client, dev, "revoke_tool")
    _submit(client, dev, rev_tool["id"])
    revoked = client.post(
        f"/api/v1/tools/{rev_tool['id']}/lifecycle",
        headers=admin,
        json={"target_status": "REVOKED", "note": "policy violation"},
    )
    assert revoked.status_code == 200, revoked.text
    row = _tool_row(rev_tool["id"])
    assert row["registry_scope"] == "quarantine"
    assert row["trust_status"] == "REVOKED"
    assert row["is_revoked"] is True
    assert row["execution_status"] == "disabled"
    q_entry = _quarantine_entry(client, admin, "revoke_tool")
    assert q_entry is not None
    assert q_entry["status"] == "REJECTED"
    assert q_entry["status_label"] == "Blocked"
    rel = client.post(
        f"/api/v1/registries/quarantine/{rev_tool['id']}/release", headers=admin, json={}
    )
    assert rel.status_code in {403, 409}, rel.text
    assert _tool_row(rev_tool["id"])["registry_scope"] == "quarantine"

    # Lifecycle APPROVED on a READY_FOR_PUBLICATION Temporary submission publishes it to Global.
    pub_tool, _ = _promote_ready_tool(client, admin, dev, "life_publish")
    approved_life = client.post(
        f"/api/v1/tools/{pub_tool['id']}/lifecycle",
        headers=admin,
        json={"target_status": "APPROVED", "note": "approved via lifecycle"},
    )
    assert approved_life.status_code == 200, approved_life.text
    assert approved_life.json()["registry"] == "global"
    row = _tool_row(pub_tool["id"])
    assert row["registry_scope"] == "global"
    assert row["trust_status"] == "APPROVED"
    assert row["execution_status"] == "enabled"
    assert _temp_entry(client, admin, "life_publish") is None
    assert pub_tool["full_name"] in _global_names(client, admin)


@pytest.mark.security
@pytest.mark.integration
def test_temporary_and_ineligible_global_tools_never_execute(client: TestClient):
    """Execution gate: Temporary Registry and ineligible Global-scoped tools cannot run."""
    admin, _ = _register(client, "reg-exec", "admin@reg-exec.example", role="admin")
    dev, _ = _register(client, "reg-exec", "dev@reg-exec.example", role="developer")
    other_admin, _ = _register(client, "reg-exec-other", "admin@reg-exec-other.example", role="admin")

    tool = _make_tool(client, dev, "exec_gate_tool")
    tool_id = tool["id"]
    _set_tool(tool_id, trust_status="VERIFIED", test_status="passed", security_status="verified", execution_status="enabled")
    promoted = client.post(f"/api/v1/tools/{tool_id}/promote", headers=dev)
    assert promoted.status_code == 200, promoted.text
    row = _tool_row(tool_id)
    assert row["registry_scope"] == "temporary"
    assert row["execution_status"] == "not_verified"

    # Even an approved tool_execute approval cannot run a Temporary Registry tool.
    req = client.post(f"/api/v1/tools/{tool_id}/request-approval", headers=dev)
    assert req.status_code == 201, req.text
    approved = client.post(
        f"/api/v1/approvals/{req.json()['approval_request_id']}/decide",
        headers=admin,
        json={"decision": "approved", "note": "attempt to execute temporary tool"},
    )
    assert approved.status_code == 200, approved.text
    blocked = client.post(f"/api/v1/tools/{tool_id}/execute", headers=dev, json={"params": {}})
    assert blocked.status_code == 403, blocked.text
    assert "Temporary Registry" in blocked.text

    # A Global-scoped tool that fails a publication gate (disabled execution, archived, pending tests)
    # is not Global-eligible and must not execute, including across tenants.
    _set_tool(
        tool_id,
        registry_scope="global",
        trust_status="APPROVED",
        execution_status="disabled",
        lifecycle_status="archived",
        test_status="pending",
    )
    other_req = client.post(f"/api/v1/tools/{tool_id}/request-approval", headers=other_admin)
    assert other_req.status_code == 201, other_req.text
    client.post(
        f"/api/v1/approvals/{other_req.json()['approval_request_id']}/decide",
        headers=other_admin,
        json={"decision": "approved", "note": "attempt to execute ineligible global tool"},
    )
    blocked_other = client.post(f"/api/v1/tools/{tool_id}/execute", headers=other_admin, json={"params": {}})
    assert blocked_other.status_code == 403, blocked_other.text
    assert tool["full_name"] not in _global_names(client, other_admin)

    # Admin-only audit and job listings are not exposed to ordinary members.
    member, _ = _register(client, "reg-exec", "member@reg-exec.example", role="member")
    assert client.get("/api/v1/audit", headers=member).status_code == 403
    assert client.get("/api/v1/admin/jobs", headers=member).status_code == 403
    assert client.get("/api/v1/audit", headers=admin).status_code == 200
