"""Mission 30 Normal Testing and Routing Tests.

Acceptance test categories B: Normal Testing and Routing (6 tests).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import SecurityViolationError
from core.types import TemporaryRegistryStatus
from engines.mission30.ingestion import StagedIngestionService
from storage.database import session_scope
from storage.models import (
    Mission30IngestionJob,
    SecurityEvent,
    SecurityFinding,
    TemporaryRegistry,
    Tenant,
    ToolExecution,
    ToolRegistryRecord,
    ToolTest,
    VerificationRun,
)
from tests._mission30_test_helpers import (
    PASSING_CASES,
    default_source,
    global_names,
    principal_of,
    register,
    stage_raw_temporary_tool,
    verify,
)


def _register(client: TestClient, tenant: str, email: str, role: str = "admin") -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": tenant,
            "email": email,
            "display_name": email,
            "password": "StrongPass123!",
            "role": role,
        },
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_re_tools(db: Session, tenant_id: int) -> None:
    """Seed the REA tool catalog for testing."""
    from registry.metadata.re_tools import seed_re_tools
    tenant_row = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if tenant_row is not None:
        seed_re_tools(db, tenant_row.id)


# B1: Valid tool eligible for Global promotion
def test_b1_valid_tool_eligible_for_global_promotion(client: TestClient, isolated_env: any) -> None:
    admin = _register(client, "m30-b1", "admin@example.com")
    created = client.post(
        "/api/v1/tools/factory",
        headers=admin,
        json={
            "namespace": "m30.testing",
            "name": "b1_candidate",
            "description": "Valid candidate for Temporary Registry routing.",
            "category": "productivity",
            "registry_scope": "personal",
            "source_code": "def run(params: dict) -> dict:\n    return {'ok': True}\n",
            "smoke_test_input": {},
            "force_create": True,
        },
    )
    assert created.status_code == 201, created.text
    tool_id = created.json()["tool"]["id"]

    submitted = client.post(
        "/api/v1/registries/temporary/submit",
        headers=admin,
        json={"tool_id": tool_id, "reason": "m30 B1 routing test"},
    )
    assert submitted.status_code == 201, submitted.text
    body = submitted.json()
    assert body["registry"] == "temporary"
    assert body["status"] == "PENDING_VERIFICATION"

    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, tool_id)
        assert tool is not None
        assert tool.registry_scope == "temporary"


# B2: Schema failure stays in Temporary Registry
def test_b2_schema_failure_stays_in_temporary(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-b2", "admin@example.com")
    admin_principal = principal_of(admin_data)
    schema = {
        "type": "object",
        "properties": {"required_marker": {"type": "string"}},
        "required": ["required_marker"],
    }
    tool, submission = stage_raw_temporary_tool(
        client,
        admin,
        admin_principal,
        "b2_schema_failure",
        source_code=default_source(),
        output_schema=schema,
    )
    body = verify(client, admin, submission["submission_id"])
    # Current secure routing: a failed server verification isolates the candidate in
    # Quarantine instead of keeping an unverified candidate publishable in Temporary.
    assert body["registry"] == "quarantine", body
    assert body["status"] == "VERIFICATION_FAILED", body
    assert body["quarantine_category"] == "failed", body
    assert "verification failed" in (body.get("failure_reason") or "").lower(), body
    assert tool["full_name"] not in global_names(client, admin)
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.execution_status == "disabled"
        assert tool_row.test_status == "failed"
        run = db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool["id"])
        )
        assert run is not None and run.passed is False and run.status == "failed"
        stages = {s.get("stage"): s.get("status") for s in (run.stages or [])}
        assert stages.get("sandbox_execution") == "failed"
        assert run.report.get("failure_reasons")
        case_reasons = " ".join(
            str(case.get("reason") or "") for case in (run.report.get("case_results") or [])
        ).lower()
        assert "schema" in case_reasons
        test_rows = list(db.scalars(select(ToolTest).where(ToolTest.tool_id == tool["id"])))
        assert test_rows and all(row.status == "failed" for row in test_rows)
    # Publishing is impossible after failed verification evidence.
    publish = client.post(
        f"/api/v1/registries/temporary/{submission['submission_id']}/publish",
        headers=admin,
        json={"note": "must not publish schema failure"},
    )
    assert publish.status_code in {403, 409, 422}, publish.text


# B3: Compatibility failure stays in Temporary Registry
def test_b3_compatibility_failure_stays_in_temporary(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-b3", "admin@example.com")
    admin_principal = principal_of(admin_data)
    incompatible_source = (
        "def helper(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )
    tool, submission = stage_raw_temporary_tool(
        client,
        admin,
        admin_principal,
        "b3_compatibility_failure",
        source_code=incompatible_source,
    )
    body = verify(client, admin, submission["submission_id"])
    assert body["registry"] == "quarantine", body
    assert body["status"] == "SECURITY_FAILED", body
    assert body["quarantine_category"] == "blocked", body
    assert tool["full_name"] not in global_names(client, admin)
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.execution_status == "disabled"
        assert tool_row.test_status != "passed"
        run = db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool["id"])
        )
        assert run is not None and run.passed is False
        stages = {s.get("stage"): s.get("status") for s in (run.stages or [])}
        assert stages.get("manifest") == "passed"
        assert stages.get("static_security") == "failed"
        assert stages.get("sandbox_execution") == "blocked"
        finding = db.scalar(
            select(SecurityFinding).where(
                SecurityFinding.verification_run_id == run.id,
                SecurityFinding.rule == "missing_entrypoint",
            )
        )
        assert finding is not None and finding.blocking is True
        assert finding.severity in {"high", "critical"}
    publish = client.post(
        f"/api/v1/registries/temporary/{submission['submission_id']}/publish",
        headers=admin,
        json={"note": "must not publish incompatible entrypoint"},
    )
    assert publish.status_code in {403, 409, 422}, publish.text


# B4: Malware/security findings isolate tool in Quarantine
def test_b4_malware_isolates_tool_in_quarantine(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-b4", "admin@example.com")
    admin_principal = principal_of(admin_data)
    malware_source = (
        "import subprocess\n"
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )
    tool, submission = stage_raw_temporary_tool(
        client,
        admin,
        admin_principal,
        "b4_malware_isolated",
        source_code=malware_source,
    )
    body = verify(client, admin, submission["submission_id"])
    assert body["registry"] == "quarantine", body
    assert body["status"] == "SECURITY_FAILED", body
    assert body["quarantine_category"] == "blocked", body
    assert tool["full_name"] not in global_names(client, admin)
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.trust_status == "QUARANTINED"
        assert tool_row.security_status == "quarantined"
        assert tool_row.execution_status == "disabled"
        run = db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool["id"])
        )
        assert run is not None and run.passed is False
        findings = list(
            db.scalars(
                select(SecurityFinding).where(
                    SecurityFinding.verification_run_id == run.id,
                    SecurityFinding.blocking.is_(True),
                )
            )
        )
        assert any(f.rule == "blocked_import" for f in findings), findings
        # Code was never executed because static security failed first.
        stages = {s.get("stage"): s.get("status") for s in (run.stages or [])}
        assert stages.get("sandbox_execution") == "blocked"

        engine = __import__(
            "execution.runtime.executor", fromlist=["SecureExecutionEngine"]
        ).SecureExecutionEngine()
        with pytest.raises(SecurityViolationError):
            engine.execute_tool(
                db,
                principal=admin_principal,
                tool_id=tool["id"],
                params={"name": "x"},
            )
        assert db.scalar(
            select(ToolExecution).where(ToolExecution.tool_id == tool["id"])
        ) is None
        assert db.scalar(
            select(SecurityEvent).where(
                SecurityEvent.event_type == "blocked_tool_execution",
                SecurityEvent.target == tool["full_name"],
            )
        ) is not None


# B5: Critical findings cannot bypass functional test requirement
def test_b5_critical_findings_cannot_bypass_functional_test(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-b5", "admin@example.com")
    admin_principal = principal_of(admin_data)
    secret_source = (
        "def run(params: dict) -> dict:\n"  # noqa: S105 - intentionally planted fake secret fixture
        "    token = 'sk-proj-abcdefghijklmnopqrstuvwxyz0123456789'\n"
        "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
    )
    tool, submission = stage_raw_temporary_tool(
        client,
        admin,
        admin_principal,
        "b5_critical_secret",
        source_code=secret_source,
    )
    # The functional test case would pass if the secret gate were ignored.
    body = verify(client, admin, submission["submission_id"], PASSING_CASES)
    assert body["registry"] == "quarantine", body
    assert body["status"] == "SECURITY_FAILED", body
    assert body["quarantine_category"] == "blocked", body
    assert tool["full_name"] not in global_names(client, admin)
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.security_status == "quarantined"
        assert tool_row.execution_status == "disabled"
        assert tool_row.test_status == "failed"
        run = db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool["id"])
        )
        assert run is not None and run.passed is False and run.eligible_for_registration is False
        findings = list(
            db.scalars(
                select(SecurityFinding).where(
                    SecurityFinding.verification_run_id == run.id,
                    SecurityFinding.blocking.is_(True),
                )
            )
        )
        assert any(
            f.rule == "hardcoded_secret" and f.severity == "critical" for f in findings
        ), findings
        security = run.security_summary or {}
        assert security.get("secret_detected") is True
        assert security.get("blocking_findings", 0) >= 1
        test_rows = list(db.scalars(select(ToolTest).where(ToolTest.tool_id == tool["id"])))
        assert test_rows and all(row.status == "failed" for row in test_rows)
        assert not any(row.status == "passed" for row in test_rows)
        stages = {s.get("stage"): s.get("status") for s in (run.stages or [])}
        assert stages.get("sandbox_execution") == "blocked"


# B6: Missing tests = NOT_TESTED/BLOCKED, never PASS
def test_b6_missing_tests_never_pass_blocked_or_not_tested(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-b6", "admin@example.com")
    admin_principal = principal_of(admin_data)
    namespace = "mission30.routing"
    name = "b6_missing_tests"
    service = StagedIngestionService()
    candidate = {
        "namespace": namespace,
        "name": name,
        "description": "Pipeline must not pass a tool with no independent tests.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://b6-no-tests",
            candidate=candidate,
            test_cases=[],
            idempotency_key="m30-b6-no-tests",
        )
        processed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert processed["status"] == "paused"
        assert processed["stage"] == "awaiting_test_cases"
        assert processed["stages_completed"] < processed["stages_total"]
        assert processed["tool_id"]
        assert processed["submission_id"]
        stored_job = db.get(Mission30IngestionJob, job["id"])
        assert stored_job is not None
        assert "verify" not in (stored_job.checkpoint or {}).get("completed_stages", [])

        tool_row = db.get(ToolRegistryRecord, processed["tool_id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
        assert tool_row.trust_status != "VERIFIED"
        assert tool_row.test_status != "passed"
        assert tool_row.execution_status != "enabled"
        submission = db.get(TemporaryRegistry, processed["submission_id"])
        assert submission is not None
        assert submission.status == TemporaryRegistryStatus.VERIFICATION_BLOCKED.value
        assert db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool_row.id)
        ) is None
        assert db.scalar(
            select(ToolTest).where(ToolTest.tool_id == tool_row.id, ToolTest.status == "passed")
        ) is None

    # Empty test cases are rejected at the API boundary too and cannot create verification.
    rejected = client.post(
        f"/api/v1/registries/temporary/{processed['submission_id']}/verify",
        headers=admin,
        json={"suite_name": "empty", "test_cases": []},
    )
    assert rejected.status_code == 422, rejected.text
    with session_scope() as db:
        assert db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == processed["tool_id"])
        ) is None
        submission = db.get(TemporaryRegistry, processed["submission_id"])
        assert submission is not None
        assert submission.status == TemporaryRegistryStatus.VERIFICATION_BLOCKED.value

