"""Mission 3.3 registry verification security tests.

These tests prove the security property directly:
- Client verdict fields are rejected by the Pydantic schema.
- Authenticated API requests still get a 422 schema rejection (not only a 401).
- Valid verification is server-authoritative and creates bound evidence.
- Missing, failed, stale, dependency-changed, or policy-changed evidence blocks publication.
- Only an authorized approver can publish or approve a Global promotion.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from api.schemas import RegistryVerifyRequest
from storage.database import session_scope
from storage.models import (
    SecurityFinding,
    TemporaryRegistry,
    ToolDependency,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
    VerificationRun,
)

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password

PASSING_TEST_CASES: list[dict[str, Any]] = [
    {
        "name": "echo_check",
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

REQUIRED_STAGES = ("manifest", "static_security", "sandbox_execution", "risk_policy", "final_verdict")


def _source(version: int = 1) -> str:
    return (
        "def run(params: dict) -> dict:\n"
        f"    return {{'ok': True, 'name': str(params.get('name', '')), 'v': {version}}}\n"
    )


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
    source_code: str | None = None,
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/tools/factory",
        headers=headers,
        json={
            "namespace": "mission33.registry",
            "name": name,
            "description": f"Mission 3.3 registry verification test tool {name}",
            "category": "productivity",
            "registry_scope": "personal",
            "source_code": source_code or _source(),
            "smoke_test_input": {"name": "smoke"},
            "force_create": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["tool"]


def _submit(
    client: TestClient,
    headers: dict[str, str],
    tool_id: str,
    *,
    status: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"tool_id": tool_id, "reason": "Mission 3.3 verification test"}
    if status is not None:
        payload["status"] = status
    resp = client.post("/api/v1/registries/temporary/submit", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _make_ready_tool(
    client: TestClient, admin: dict[str, str], dev: dict[str, str], name: str
) -> tuple[dict[str, Any], str]:
    tool = _make_tool(client, dev, name)
    submission = _submit(client, dev, tool["id"])
    sid = submission["submission_id"]
    verified = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"suite_name": f"mission33_{name}", "test_cases": PASSING_TEST_CASES},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "READY_FOR_PUBLICATION", verified.text
    return tool, sid


def _global_names(client: TestClient, headers: dict[str, str]) -> set[str]:
    resp = client.get("/api/v1/registries/global?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return {item["full_name"] for item in resp.json()["items"]}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("passed", True),
        ("outcome", "passed"),
        ("score", 1.0),
        ("critical_failure", True),
        ("suspicious", True),
        ("stages_completed", 22),
    ],
)
def test_registry_verify_request_schema_rejects_client_verdict_fields_directly(field: str, value: Any):
    """The schema itself rejects every client-controlled verification verdict field."""
    with pytest.raises(ValidationError) as exc_info:
        RegistryVerifyRequest(
            test_cases=PASSING_TEST_CASES,
            suite_name="independent_verification",
            **{field: value},
        )
    errors = exc_info.value.errors()
    assert any(
        error.get("loc", [])[-1] == field and error.get("type") == "extra_forbidden"
        for error in errors
    ), errors


def test_registry_verify_request_accepts_only_legitimate_fields():
    request = RegistryVerifyRequest(
        test_cases=PASSING_TEST_CASES,
        suite_name="independent_verification",
    )
    assert set(request.model_dump().keys()) == {"test_cases", "suite_name"}
    for forbidden in ("passed", "outcome", "score", "critical_failure", "suspicious"):
        assert not hasattr(request, forbidden)


def test_authenticated_api_rejects_client_verdict_fields_before_any_state_change(client: TestClient):
    """A valid authenticated request must still get a 422 schema rejection, not a 401."""
    admin, _ = _register(client, "m33-schema", "admin@m33-schema.example", role="admin")
    dev, dev_data = _register(client, "m33-schema", "dev@m33-schema.example", role="developer")
    assert dev_data["user"]["role"] != "admin"

    tool = _make_tool(client, dev, "schema_target")
    submission = _submit(client, dev, tool["id"])
    sid = submission["submission_id"]

    response = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={
            "test_cases": PASSING_TEST_CASES,
            "suite_name": "forged",
            "passed": True,
            "outcome": "passed",
            "score": 1.0,
            "critical_failure": False,
            "suspicious": False,
        },
    )
    assert response.status_code == 422, response.text
    detail = response.json().get("detail")
    assert isinstance(detail, list), response.text
    rejected_fields = {
        entry.get("loc", [])[-1]
        for entry in detail
        if entry.get("type") == "extra_forbidden"
    }
    assert {"passed", "outcome", "score", "critical_failure", "suspicious"} <= rejected_fields

    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        row = db.get(TemporaryRegistry, sid)
        assert tool_row is not None and tool_row.registry_scope == "temporary"
        assert row is not None and row.status == "PENDING_VERIFICATION"
        assert db.scalar(select(VerificationRun).where(VerificationRun.tool_id == tool["id"])) is None


def test_server_side_verification_creates_bound_trusted_evidence(client: TestClient):
    admin, _ = _register(client, "m33-evidence", "admin@m33-evidence.example", role="admin")
    dev, dev_data = _register(client, "m33-evidence", "dev@m33-evidence.example", role="developer")
    source = _source(7)
    tool = _make_tool(client, dev, "evidence_tool", source_code=source)
    submission = _submit(client, dev, tool["id"])
    sid = submission["submission_id"]

    response = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"suite_name": "mission33_evidence", "test_cases": PASSING_TEST_CASES},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "READY_FOR_PUBLICATION"
    assert body["registry"] == "temporary"

    with session_scope() as db:
        version = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tool["id"], ToolVersion.is_active.is_(True)
            )
        )
        assert version is not None and version.source_code
        source_hash = hashlib.sha256(version.source_code.encode("utf-8")).hexdigest()
        run = db.scalar(
            select(VerificationRun)
            .where(VerificationRun.tool_id == tool["id"])
            .order_by(VerificationRun.started_at.desc())
        )
        assert run is not None
        assert run.passed is True
        assert run.status == "passed"
        assert run.eligible_for_registration is True
        assert run.source_code_hash == source_hash
        assert run.created_by == dev_data["user"]["id"]

        stages = {stage["stage"]: stage["status"] for stage in run.stages}
        for stage_name in REQUIRED_STAGES:
            assert stages.get(stage_name) == "passed", stages

        security = run.security_summary
        assert security["blocking_findings"] == 0
        assert security["secret_detected"] is False
        assert security["suspicious_markers"] == []
        assert security["static_analysis_passed"] is True
        assert security["dependency_policy_ok"] is True
        assert security["sandbox_mode"] == "isolated_subprocess_ast_sandbox"

        findings = list(
            db.scalars(select(SecurityFinding).where(SecurityFinding.verification_run_id == run.id))
        )
        assert findings == []

        test_row = db.scalar(
            select(ToolTest).where(
                ToolTest.tool_id == tool["id"],
                ToolTest.version == tool["version"],
                ToolTest.test_suite == "mission33_evidence",
            )
        )
        assert test_row is not None and test_row.status == "passed"
        details = dict(test_row.details or {})
        assert details.get("verification_run_id") == run.id
        binding = details.get("evidence_binding")
        assert isinstance(binding, dict)
        assert binding["version"] == tool["version"]
        assert binding["source_code_hash"] == source_hash
        assert binding["required_stages"] == list(REQUIRED_STAGES)
        assert isinstance(binding["dependencies_hash"], str) and binding["dependencies_hash"]
        assert isinstance(binding["policy_hash"], str) and binding["policy_hash"]
        assert binding["sandbox"]["backend"] == "isolated_subprocess_ast_sandbox"
        assert binding["sandbox"]["hardened"] is False
        assert run.report.get("evidence_binding") == binding

        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.trust_status == "VERIFIED"
        assert tool_row.test_status == "passed"
        assert tool_row.security_status == "verified"


def test_missing_verification_evidence_blocks_global_publication(client: TestClient):
    admin, _ = _register(client, "m33-missing", "admin@m33-missing.example", role="admin")
    dev, _ = _register(client, "m33-missing", "dev@m33-missing.example", role="developer")
    tool = _make_tool(client, dev, "missing_evidence_tool")
    _submit(client, dev, tool["id"])

    # Forge all visible status flags without creating server verification evidence.
    with session_scope() as db:
        row = db.get(ToolRegistryRecord, tool["id"])
        assert row is not None
        row.trust_status = "VERIFIED"
        row.test_status = "passed"
        row.security_status = "verified"
        db.flush()
    forged_ready = _submit(client, dev, tool["id"], status="READY_FOR_PUBLICATION")
    sid = forged_ready["submission_id"]

    publish = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "should be blocked without evidence"},
    )
    assert publish.status_code == 422, publish.text
    assert "verification evidence" in publish.text.lower()
    assert tool["full_name"] not in _global_names(client, admin)


def test_failed_verification_evidence_blocks_global_publication(client: TestClient):
    admin, _ = _register(client, "m33-failed", "admin@m33-failed.example", role="admin")
    dev, _ = _register(client, "m33-failed", "dev@m33-failed.example", role="developer")
    tool = _make_tool(client, dev, "failed_verify_tool")
    sid = _submit(client, dev, tool["id"])["submission_id"]

    failed = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"suite_name": "mission33_failed", "test_cases": FAILING_TEST_CASES},
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["registry"] == "quarantine"
    with session_scope() as db:
        run = db.scalar(select(VerificationRun).where(VerificationRun.tool_id == tool["id"]))
        assert run is not None and run.passed is False and run.status == "failed"

    publish = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "must not publish a failed verification"},
    )
    assert publish.status_code in {403, 422}, publish.text
    assert tool["full_name"] not in _global_names(client, admin)


def test_source_hash_change_invalidates_previous_verification_evidence(client: TestClient):
    admin, _ = _register(client, "m33-source", "admin@m33-source.example", role="admin")
    dev, _ = _register(client, "m33-source", "dev@m33-source.example", role="developer")
    tool, sid = _make_ready_tool(client, admin, dev, "source_changed_tool")

    new_source = _source(99)
    new_hash = hashlib.sha256(new_source.encode("utf-8")).hexdigest()
    with session_scope() as db:
        version = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tool["id"], ToolVersion.is_active.is_(True)
            )
        )
        assert version is not None
        version.source_code = new_source
        # Simulate a source update that also refreshed stored integrity hashes.
        version.code_hash = new_hash
        version.integrity_hash = new_hash
        db.flush()

    publish = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "source changed after verification"},
    )
    assert publish.status_code == 422, publish.text
    assert "stale" in publish.text.lower() or "source" in publish.text.lower()
    assert tool["full_name"] not in _global_names(client, admin)


def test_dependency_change_invalidates_previous_verification_evidence(client: TestClient):
    admin, _ = _register(client, "m33-deps", "admin@m33-deps.example", role="admin")
    dev, _ = _register(client, "m33-deps", "dev@m33-deps.example", role="developer")
    tool, sid = _make_ready_tool(client, admin, dev, "dependency_changed_tool")

    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        db.add(
            ToolDependency(
                tenant_id=tool_row.tenant_id,
                tool_id=tool_row.id,
                package_name="requests",
                version_spec=">=2.0",
                dep_type="runtime",
            )
        )
        db.flush()

    publish = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "dependency changed after verification"},
    )
    assert publish.status_code == 422, publish.text
    assert "dependencies changed" in publish.text.lower()
    assert tool["full_name"] not in _global_names(client, admin)


def test_policy_change_invalidates_previous_verification_evidence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    admin, _ = _register(client, "m33-policy", "admin@m33-policy.example", role="admin")
    dev, _ = _register(client, "m33-policy", "dev@m33-policy.example", role="developer")
    tool, sid = _make_ready_tool(client, admin, dev, "policy_changed_tool")

    from core.config import get_settings

    current = get_settings()
    changed_policy = current.model_copy(update={"tool_allow_external_dependencies": not current.tool_allow_external_dependencies})
    monkeypatch.setattr("registry.registries.get_settings", lambda: changed_policy)

    publish = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "policy changed after verification"},
    )
    assert publish.status_code == 422, publish.text
    assert "policy changed" in publish.text.lower()
    assert tool["full_name"] not in _global_names(client, admin)


def test_only_authorized_approver_can_publish_or_approve_global_publication(client: TestClient):
    admin, _ = _register(client, "m33-role", "admin@m33-role.example", role="admin")
    dev, _ = _register(client, "m33-role", "dev@m33-role.example", role="developer")
    member, _ = _register(client, "m33-role", "member@m33-role.example", role="member")
    viewer, _ = _register(client, "m33-role", "viewer@m33-role.example", role="viewer")
    other_admin, _ = _register(client, "m33-role-other", "admin@m33-role-other.example", role="admin")

    tool, sid = _make_ready_tool(client, admin, dev, "role_gate_tool")
    for headers in (dev, member, viewer):
        denied = client.post(
            f"/api/v1/registries/temporary/{sid}/publish",
            headers=headers,
            json={"note": "not authorized"},
        )
        assert denied.status_code == 403, denied.text
    cross_tenant = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=other_admin,
        json={"note": "wrong tenant"},
    )
    assert cross_tenant.status_code == 404, cross_tenant.text
    assert tool["full_name"] not in _global_names(client, admin)

    published = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "authorized admin publication"},
    )
    assert published.status_code == 200, published.text
    assert published.json()["registry"] == "global"
    assert tool["full_name"] in _global_names(client, admin)

    # Approval path: developer may request promotion, but only an approver may decide.
    tool2, sid2 = _make_ready_tool(client, admin, dev, "approval_gate_tool")
    promoted = client.post(f"/api/v1/tools/{tool2['id']}/promote", headers=dev)
    assert promoted.status_code == 200, promoted.text
    approval_id = promoted.json()["approval_request_id"]
    denied_decision = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=dev,
        json={"decision": "approved", "note": "developer cannot self-approve"},
    )
    assert denied_decision.status_code == 403, denied_decision.text
    assert tool2["full_name"] not in _global_names(client, admin)
    approved_decision = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=admin,
        json={"decision": "approved", "note": "authorized admin approval"},
    )
    assert approved_decision.status_code == 200, approved_decision.text
    assert tool2["full_name"] in _global_names(client, admin)
