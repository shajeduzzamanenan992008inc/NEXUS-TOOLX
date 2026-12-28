"""Mission 3.2 - server-authoritative registry verification regression tests."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from storage.database import session_scope
from storage.models import (
    EvaluationRun,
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
    source_code: str,
    smoke_test_input: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/tools/factory",
        headers=headers,
        json={
            "namespace": "mission32.registry",
            "name": name,
            "description": f"Mission 3.2 registry verification test tool {name}",
            "category": "productivity",
            "registry_scope": "personal",
            "source_code": source_code,
            "smoke_test_input": smoke_test_input or {"name": "smoke"},
            "force_create": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["tool"]


def _submit(client: TestClient, headers: dict[str, str], tool_id: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/registries/temporary/submit",
        headers=headers,
        json={"tool_id": tool_id, "reason": "Mission 3.2 verification test"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _default_source() -> str:
    return (
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )


@pytest.mark.security
def test_forged_client_attestation_fields_are_rejected_and_state_is_unchanged(client: TestClient):
    admin, _ = _register(client, "m32-forge", "admin@m32-forge.example", role="admin")
    dev, _ = _register(client, "m32-forge", "dev@m32-forge.example", role="developer")

    tool = _make_tool(client, dev, "forge_target", source_code=_default_source())
    submission = _submit(client, dev, tool["id"])
    sid = submission["submission_id"]

    forged_payloads = [
        {"passed": True},
        {"passed": True, "score": 0.99, "stages_completed": 22, "reason": "self-attested"},
        {"passed": False, "critical_failure": False, "suspicious": False, "reason": "self-attested"},
        {"passed": True, "critical_failure": True, "reason": "contradictory"},
        {"test_cases": PASSING_TEST_CASES, "passed": True},
        {"test_cases": PASSING_TEST_CASES, "critical_failure": False, "suspicious": False},
        {"test_cases": []},
    ]
    for payload in forged_payloads:
        resp = client.post(
            f"/api/v1/registries/temporary/{sid}/verify",
            headers=dev,
            json=payload,
        )
        assert resp.status_code == 422, f"payload should be rejected: {payload} -> {resp.text}"

    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
        assert tool_row.trust_status == "TESTED"
        assert tool_row.test_status == "passed"
        row = db.get(TemporaryRegistry, sid)
        assert row is not None
        assert row.status == "PENDING_VERIFICATION"
        assert db.scalar(select(VerificationRun).where(VerificationRun.tool_id == tool["id"])) is None

    assert client.post(
        f"/api/v1/registries/temporary/{sid}/publish", headers=admin, json={"note": "too early"}
    ).status_code == 422


@pytest.mark.security
def test_tampered_or_missing_active_version_routes_to_blocked_quarantine(client: TestClient):
    admin, _ = _register(client, "m32-integrity", "admin@m32-integrity.example", role="admin")
    dev, _ = _register(client, "m32-integrity", "dev@m32-integrity.example", role="developer")

    tampered_tool = _make_tool(client, dev, "tampered_tool", source_code=_default_source())
    missing_version_tool = _make_tool(client, dev, "missing_version_tool", source_code=_default_source())
    tampered_sub = _submit(client, dev, tampered_tool["id"])
    missing_sub = _submit(client, dev, missing_version_tool["id"])

    with session_scope() as db:
        version = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tampered_tool["id"], ToolVersion.is_active.is_(True)
            )
        )
        assert version is not None
        version.source_code = (version.source_code or "") + "\n# tampered after registration\n"
        old_version = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == missing_version_tool["id"], ToolVersion.is_active.is_(True)
            )
        )
        assert old_version is not None
        old_version.is_active = False
        db.flush()

    for tool, sid in ((tampered_tool, tampered_sub["submission_id"]), (missing_version_tool, missing_sub["submission_id"])):
        resp = client.post(
            f"/api/v1/registries/temporary/{sid}/verify",
            headers=dev,
            json={"test_cases": PASSING_TEST_CASES},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["registry"] == "quarantine"
        assert body["quarantine_category"] == "blocked"
        assert body["status"] == "SECURITY_FAILED"
        assert body["status_label"] == "Blocked"
        with session_scope() as db:
            tool_row = db.get(ToolRegistryRecord, tool["id"])
            assert tool_row is not None
            assert tool_row.registry_scope == "quarantine"
            assert tool_row.trust_status == "QUARANTINED"
            assert tool_row.execution_status == "disabled"
            run = db.scalar(
                select(VerificationRun)
                .where(VerificationRun.tool_id == tool["id"])
                .order_by(VerificationRun.started_at.desc())
            )
            assert run is not None and run.passed is False and run.status == "failed"
            finding = db.scalar(
                select(SecurityFinding).where(
                    SecurityFinding.verification_run_id == run.id,
                    SecurityFinding.rule == "source_integrity_failed",
                )
            )
            assert finding is not None and finding.blocking is True and finding.severity == "critical"
            tests = [
                t
                for t in db.scalars(select(ToolTest).where(ToolTest.tool_id == tool["id"]))
                if (t.details or {}).get("verification_run_id") == run.id
            ]
            assert tests and all(t.status == "failed" for t in tests)
            evals = list(db.scalars(select(EvaluationRun).where(EvaluationRun.target_id == tool["id"])))
            assert evals and all(e.status == "failed" for e in evals)

    assert client.post(
        f"/api/v1/registries/temporary/{tampered_sub['submission_id']}/publish",
        headers=admin,
        json={"note": "must not publish"},
    ).status_code in {403, 422}


@pytest.mark.integration
def test_stdlib_dependencies_are_not_flagged_but_external_dependencies_are_blocked(client: TestClient):
    admin, _ = _register(client, "m32-deps", "admin@m32-deps.example", role="admin")
    dev, _ = _register(client, "m32-deps", "dev@m32-deps.example", role="developer")

    stdlib_source = (
        "import math\n"
        "def run(params: dict) -> dict:\n"
        "    return {'value': round(math.sqrt(float(params.get('value', 0))), 2)}\n"
    )
    stdlib_tool = _make_tool(
        client, dev, "stdlib_tool", source_code=stdlib_source, smoke_test_input={"value": "4"}
    )
    with session_scope() as db:
        deps = list(db.scalars(select(ToolDependency).where(ToolDependency.tool_id == stdlib_tool["id"])))
        assert deps and all(dep.dep_type == "stdlib" for dep in deps)
    stdlib_sub = _submit(client, dev, stdlib_tool["id"])
    stdlib_verify = client.post(
        f"/api/v1/registries/temporary/{stdlib_sub['submission_id']}/verify",
        headers=dev,
        json={
            "suite_name": "stdlib_check",
            "test_cases": [
                {
                    "name": "sqrt",
                    "input": {"value": "9"},
                    "expect_keys": ["value"],
                    "expect_equals": {"value": 3.0},
                }
            ],
        },
    )
    assert stdlib_verify.status_code == 200, stdlib_verify.text
    assert stdlib_verify.json()["status"] == "READY_FOR_PUBLICATION", stdlib_verify.text
    assert stdlib_verify.json()["registry"] == "temporary"
    with session_scope() as db:
        run = db.scalar(select(VerificationRun).where(VerificationRun.tool_id == stdlib_tool["id"]))
        assert run is not None and run.passed is True
        assert run.security_summary.get("dependency_policy_ok") is True if run.security_summary else False

    external_manifest = {
        "namespace": "mission32.registry",
        "name": "external_dep_tool",
        "description": "Mission 3.2 external dependency policy tool.",
        "category": "productivity",
        "version": "1.0.0",
        "source_type": "imported",
        "license_spdx": "MIT",
        "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}},
        "output_schema": {"type": "object"},
        "source_code": _default_source(),
        "dependencies": [{"package_name": "requests", "version_spec": ">=2.0"}],
    }
    imported = client.post(
        "/api/v1/tool-center/import/json",
        headers=admin,
        json={"manifest": external_manifest, "apply": True, "resolutions": {}},
    )
    assert imported.status_code == 200, imported.text
    payload = imported.json()
    assert payload["summary"]["counts"]["imported"] == 1
    ext_tool_id = payload["items"][0]["tool_id"]
    ext_sub = _submit(client, dev, ext_tool_id)
    ext_verify = client.post(
        f"/api/v1/registries/temporary/{ext_sub['submission_id']}/verify",
        headers=dev,
        json={"test_cases": PASSING_TEST_CASES},
    )
    assert ext_verify.status_code == 200, ext_verify.text
    ext_body = ext_verify.json()
    assert ext_body["registry"] == "quarantine"
    assert ext_body["quarantine_category"] == "blocked"
    assert ext_body["status"] == "SECURITY_FAILED"
    with session_scope() as db:
        run = db.scalar(
            select(VerificationRun)
            .where(VerificationRun.tool_id == ext_tool_id)
            .order_by(VerificationRun.started_at.desc())
        )
        assert run is not None and run.passed is False
        finding = db.scalar(
            select(SecurityFinding).where(
                SecurityFinding.verification_run_id == run.id,
                SecurityFinding.rule == "unapproved_dependencies",
            )
        )
        assert finding is not None and finding.blocking is True
