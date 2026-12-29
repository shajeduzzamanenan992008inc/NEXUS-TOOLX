"""Mission 30 Quarantine Tests.

Acceptance test categories D: Quarantine (8 tests).
"""
from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError, SecurityViolationError
from core.types import Principal, TemporaryRegistryStatus, UserRole
from engines.mission30.quarantine import QuarantineCollaborationService
from execution.runtime.executor import SecureExecutionEngine
from execution.sandbox.runner import execute_python_in_sandbox
from storage.database import session_scope
from storage.models import (
    Mission30QuarantineCollaboration,
    SecurityEvent,
    SecurityFinding,
    TemporaryRegistry,
    Tenant,
    ToolDependency,
    ToolExecution,
    ToolPermission,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
    VerificationRun,
)
from tests._mission30_test_helpers import (
    FAILING_CASES,
    PASSING_CASES,
    create_raw_tool,
    default_source,
    global_names,
    make_ready_tool,
    make_tool,
    principal_of,
    quarantine_raw_via_api,
    quarantined_via_failed_verification,
    register,
    submit,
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


FIXED_SOURCE = (
    "def run(params: dict) -> dict:\n"
    "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
)


def _second_admin(base: Principal, email: str = "approver@example.com") -> Principal:
    """Synthetic independent admin principal in the same tenant for approval separation."""
    return base.model_copy(update={"actor_id": email})


# D1: Quarantined tools cannot execute in production
def test_d1_quarantined_tools_cannot_execute_in_production(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-d1", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool, _, body = quarantined_via_failed_verification(
        client, admin, "d1_quarantined_tool"
    )
    assert body["registry"] == "quarantine"
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.trust_status == "QUARANTINED"
        assert tool_row.execution_status == "disabled"

        engine = SecureExecutionEngine()
        with pytest.raises(SecurityViolationError):
            engine.execute_tool(
                db,
                principal=admin_principal,
                tool_id=tool["id"],
                params={"name": "x"},
                has_approval=True,
            )
        assert db.scalar(
            select(ToolExecution).where(ToolExecution.tool_id == tool["id"])
        ) is None
        events = list(
            db.scalars(
                select(SecurityEvent).where(
                    SecurityEvent.event_type == "blocked_tool_execution",
                    SecurityEvent.target == tool["full_name"],
                )
            )
        )
        assert len(events) == 1
        assert events[0].blocked is True
        assert events[0].severity == "high"


# D2: Secrets/permissions unavailable
def test_d2_secrets_permissions_unavailable(
    client: TestClient, isolated_env: any, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, admin_data = register(client, "m30-d2", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool = create_raw_tool(
        admin_principal,
        namespace="mission30.quarantine",
        name="d2_secret_permissions",
        source_code=default_source(),
        permissions=[
            {"permission": "network", "risk_level": "high", "required_autonomy": "L3"},
            {"permission": "production_secrets", "risk_level": "critical", "required_autonomy": "L4"},
        ],
    )
    body = quarantine_raw_via_api(client, admin, tool["id"], reason="permission isolation test")
    assert body["execution_status"] == "disabled"
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.execution_status == "disabled"
        permissions = list(
            db.scalars(select(ToolPermission).where(ToolPermission.tool_id == tool["id"]))
        )
        assert {p.permission for p in permissions} == {"network", "production_secrets"}
        with pytest.raises(SecurityViolationError):
            SecureExecutionEngine().execute_tool(
                db,
                principal=admin_principal,
                tool_id=tool["id"],
                params={},
                has_approval=True,
            )
        assert db.scalar(
            select(ToolExecution).where(ToolExecution.tool_id == tool["id"])
        ) is None

    # The sandbox subprocess also receives a stripped environment with zero host secrets.
    monkeypatch.setenv("PROD_SECRET_SENTINEL", "sentinel-secret-value-never-pass")
    sentinel = "sentinel-secret-value-never-pass"
    captured: dict[str, dict[str, str]] = {}
    import subprocess as _subprocess

    real_popen = _subprocess.Popen

    def spy_popen(cmd, **kwargs):
        captured["env"] = dict(kwargs.get("env") or {})
        return real_popen(cmd, **kwargs)

    monkeypatch.setattr("execution.sandbox.runner.subprocess.Popen", spy_popen)
    result = execute_python_in_sandbox(
        "def run(params: dict) -> dict:\n    return {'ok': True}\n", {}
    )
    assert result.ok is True
    env = captured.get("env") or {}
    assert "PROD_SECRET_SENTINEL" not in env
    assert sentinel not in env.values()
    assert "OPENAI_API_KEY" not in env


# D3: Original artifacts immutable
def test_d3_original_artifacts_immutable(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-d3", "admin@example.com")
    admin_principal = principal_of(admin_data)
    approver = _second_admin(admin_principal, "approver@example.com")
    tool, _, _ = quarantined_via_failed_verification(client, admin, "d3_immutable_artifacts")
    with session_scope() as db:
        original = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tool["id"], ToolVersion.version == "1.0.0"
            )
        )
        assert original is not None
        original_source = original.source_code
        original_hash = original.code_hash
        original_id = original.id
    service = QuarantineCollaborationService()
    with session_scope() as db:
        collab = service.create_collaboration(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            title="D3 patch",
            test_cases=PASSING_CASES,
        )
        service.propose_patch(
            db,
            principal=admin_principal,
            collab_id=collab["id"],
            source_code=FIXED_SOURCE,
            version="1.0.1",
            test_cases=PASSING_CASES,
        )
    with session_scope() as db:
        service.approve_proposal(
            db, principal=approver, collab_id=collab["id"], note="independent approval"
        )
        result = service.reverify(
            db,
            principal=approver,
            collab_id=collab["id"],
            test_cases=PASSING_CASES,
        )
        assert result["auto_published"] is False
        assert result["status"] == "verified", result

        original_after = db.get(ToolVersion, original_id)
        assert original_after is not None
        assert original_after.source_code == original_source
        assert original_after.code_hash == original_hash
        assert original_after.version == "1.0.0"
        assert original_after.is_active is False

        active = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tool["id"], ToolVersion.is_active.is_(True)
            )
        )
        assert active is not None
        assert active.version == "1.0.1"
        assert active.source_code == FIXED_SOURCE
        assert active.code_hash == hashlib.sha256(FIXED_SOURCE.encode("utf-8")).hexdigest()
        assert active.code_hash != original_hash
        versions = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool["id"]))
        )
        assert {v.version for v in versions} == {"1.0.0", "1.0.1"}


# D4: Human/Admin patch creates new candidate
def test_d4_human_admin_patch_creates_new_candidate(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-d4", "admin@example.com")
    admin_principal = principal_of(admin_data)
    approver = _second_admin(admin_principal, "approver@example.com")
    tool, _, _ = quarantined_via_failed_verification(client, admin, "d4_patch_candidate")
    service = QuarantineCollaborationService()
    with session_scope() as db:
        collab = service.create_collaboration(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            title="D4 human patch",
            test_cases=PASSING_CASES,
        )
        assert collab["status"] == "open"
        proposed = service.propose_patch(
            db,
            principal=admin_principal,
            collab_id=collab["id"],
            source_code=FIXED_SOURCE,
            version="1.0.1",
            test_cases=PASSING_CASES,
            note="human admin patch",
        )
        assert proposed["status"] == "patch_proposed"
        assert proposed["has_proposed_patch"] is True
        assert proposed["proposed_by"] == admin_principal.actor_id
        assert proposed["proposed_version"] == "1.0.1"
        assert proposed["proposed_source_hash"] == hashlib.sha256(
            FIXED_SOURCE.encode("utf-8")
        ).hexdigest()
        # Proposal is not applied as a candidate version until independent approval.
        versions = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool["id"]))
        )
        assert {v.version for v in versions} == {"1.0.0"}
        approved = service.approve_proposal(
            db, principal=approver, collab_id=collab["id"], note="different reviewer"
        )
        assert approved["status"] == "approved"
        assert approved["approved_by"] == approver.actor_id
        assert approved["approved_by"] != approved["proposed_by"]
        result = service.reverify(
            db,
            principal=approver,
            collab_id=collab["id"],
            test_cases=PASSING_CASES,
        )
        assert result["status"] == "verified", result
        assert result["auto_published"] is False
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.version == "1.0.1"
        assert tool_row.registry_scope == "temporary"
        active = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tool["id"], ToolVersion.is_active.is_(True)
            )
        )
        assert active is not None and active.version == "1.0.1"
        assert active.source_code == FIXED_SOURCE
        submission = db.scalar(
            select(TemporaryRegistry)
            .where(TemporaryRegistry.tool_id == tool["id"])
            .order_by(TemporaryRegistry.created_at.desc())
        )
        assert submission is not None
        assert submission.status == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value


# D5: AI patches require independent verification
def test_d5_ai_patches_require_independent_verification(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-d5", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool, _, _ = quarantined_via_failed_verification(client, admin, "d5_ai_patch_gate")
    service = QuarantineCollaborationService()
    with session_scope() as db:
        collab = service.create_collaboration(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            title="D5 approval gates",
            test_cases=PASSING_CASES,
        )
        service.propose_patch(
            db,
            principal=admin_principal,
            collab_id=collab["id"],
            source_code=FIXED_SOURCE,
            version="1.0.1",
            test_cases=PASSING_CASES,
        )
        # The author cannot approve their own patch.
        with pytest.raises(ConflictError):
            service.approve_proposal(db, principal=admin_principal, collab_id=collab["id"])

        agent_principal = Principal(
            actor_id="agent:untrusted-patch-ai",
            actor_type="agent",
            tenant_id=admin_principal.tenant_id,
            role=UserRole.ADMIN,
            scopes=["tools:test", "tools:read"],
            autonomy_level=admin_principal.autonomy_level,
        )
        with pytest.raises(ConflictError):
            service.approve_proposal(db, principal=agent_principal, collab_id=collab["id"])

        member_principal = Principal(
            actor_id="member:reviewer",
            actor_type="user",
            tenant_id=admin_principal.tenant_id,
            role=UserRole.MEMBER,
            scopes=["tools:test", "tools:read"],
            autonomy_level=admin_principal.autonomy_level,
        )
        with pytest.raises(Exception) as auth_exc:
            service.approve_proposal(db, principal=member_principal, collab_id=collab["id"])
        assert type(auth_exc.value).__name__ in {"AuthorizationError", "ConflictError"}

        stored = db.get(Mission30QuarantineCollaboration, collab["id"])
        assert stored is not None
        assert stored.status == "patch_proposed"
        assert stored.approved_by is None
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.execution_status == "disabled"
        versions = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool["id"]))
        )
        assert {v.version for v in versions} == {"1.0.0"}


# D6: Re-test failure returns to Quarantine
def test_d6_re_test_failure_returns_to_quarantine(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-d6", "admin@example.com")
    admin_principal = principal_of(admin_data)
    approver = _second_admin(admin_principal, "approver@example.com")
    tool, _, _ = quarantined_via_failed_verification(client, admin, "d6_failed_reverify")
    service = QuarantineCollaborationService()
    with session_scope() as db:
        collab = service.create_collaboration(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            title="D6 failed reverify",
            test_cases=FAILING_CASES,
        )
        service.propose_patch(
            db,
            principal=admin_principal,
            collab_id=collab["id"],
            source_code=FIXED_SOURCE,
            version="1.0.1",
            test_cases=FAILING_CASES,
        )
    with session_scope() as db:
        service.approve_proposal(db, principal=approver, collab_id=collab["id"])
        result = service.reverify(
            db,
            principal=approver,
            collab_id=collab["id"],
            test_cases=FAILING_CASES,
        )
        assert result["status"] == "failed", result
        assert result["auto_published"] is False
        assert result["verification_run_id"]
        assert result["resolved_at"] is None
        assert result["verification_result"]["registry"] == "quarantine"
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.trust_status == "QUARANTINED"
        assert tool_row.execution_status == "disabled"
        run = db.get(VerificationRun, result["verification_run_id"])
        assert run is not None and run.passed is False and run.status == "failed"
        test_rows = [
            row
            for row in db.scalars(select(ToolTest).where(ToolTest.tool_id == tool["id"]))
            if (row.details or {}).get("verification_run_id") == run.id
        ]
        assert test_rows and all(row.status == "failed" for row in test_rows)
        findings = list(
            db.scalars(select(SecurityFinding).where(SecurityFinding.verification_run_id == run.id))
        )
        assert any(f.rule == "test_case_failed" for f in findings), findings


# D7: Re-test success does not bypass clearance
def test_d7_re_test_success_does_not_bypass_clearance(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-d7", "admin@example.com")
    admin_principal = principal_of(admin_data)
    approver = _second_admin(admin_principal, "approver@example.com")
    tool, _, _ = quarantined_via_failed_verification(client, admin, "d7_clearance_gate")
    service = QuarantineCollaborationService()
    with session_scope() as db:
        collab = service.create_collaboration(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            title="D7 clearance gate",
            test_cases=PASSING_CASES,
        )
        service.propose_patch(
            db,
            principal=admin_principal,
            collab_id=collab["id"],
            source_code=FIXED_SOURCE,
            version="1.0.1",
            test_cases=PASSING_CASES,
        )
    with session_scope() as db:
        service.approve_proposal(db, principal=approver, collab_id=collab["id"])
        result = service.reverify(
            db,
            principal=approver,
            collab_id=collab["id"],
            test_cases=PASSING_CASES,
        )
        assert result["status"] == "verified", result
        assert result["auto_published"] is False
        assert result["verification_result"]["registry"] == "temporary"
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
        assert tool_row.trust_status == "VERIFIED"
        assert tool_row.execution_status != "enabled"
        assert not (tool_row.registry_scope == "global" and tool_row.execution_status == "enabled")
        submission = db.scalar(
            select(TemporaryRegistry)
            .where(TemporaryRegistry.tool_id == tool["id"])
            .order_by(TemporaryRegistry.created_at.desc())
        )
        assert submission is not None
        assert submission.status == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value
        assert tool_row.version == "1.0.1"
    assert tool["full_name"] not in global_names(client, admin)
    # Even after a passing functional re-test, execution remains disabled until explicit publication.
    with session_scope() as db, pytest.raises(SecurityViolationError):
        SecureExecutionEngine().execute_tool(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            params={"name": "sentinel"},
            has_approval=True,
        )


# D8: Only cleared candidate enters Global
def test_d8_only_cleared_candidate_enters_global(client: TestClient, isolated_env: any) -> None:
    admin, _ = register(client, "m30-d8", "admin@example.com")
    dev, _ = register(client, "m30-d8", "dev@example.com", role="developer")

    # Gate 1: READY_FOR_PUBLICATION status required; pending submission cannot publish.
    pending_tool = make_tool(client, dev, "d8_pending_tool")
    pending_sub = submit(client, dev, pending_tool["id"])
    early = client.post(
        f"/api/v1/registries/temporary/{pending_sub['submission_id']}/publish",
        headers=admin,
        json={"note": "too early"},
    )
    assert early.status_code == 422, early.text
    assert pending_tool["full_name"] not in global_names(client, admin)

    # Gate 2: only an authorized approver may publish.
    ready_role_tool, ready_role_sub = make_ready_tool(client, dev, "d8_role_gate_tool")
    denied = client.post(
        f"/api/v1/registries/temporary/{ready_role_sub}/publish",
        headers=dev,
        json={"note": "developer cannot publish"},
    )
    assert denied.status_code == 403, denied.text
    assert ready_role_tool["full_name"] not in global_names(client, admin)

    # Gate 3: server-authoritative verification evidence must still match the active source.
    ready_source_tool, ready_source_sub = make_ready_tool(client, dev, "d8_source_gate_tool")
    with session_scope() as db:
        version = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == ready_source_tool["id"],
                ToolVersion.is_active.is_(True),
            )
        )
        assert version is not None
        version.source_code = (version.source_code or "") + "\n# tampered after verification\n"
        db.flush()
    stale = client.post(
        f"/api/v1/registries/temporary/{ready_source_sub}/publish",
        headers=admin,
        json={"note": "stale source must not publish"},
    )
    assert stale.status_code == 422, stale.text
    assert ready_source_tool["full_name"] not in global_names(client, admin)

    # Gate 4: dependency changes invalidate prior verification evidence.
    ready_dep_tool, ready_dep_sub = make_ready_tool(client, dev, "d8_dependency_gate_tool")
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, ready_dep_tool["id"])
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
    dep_changed = client.post(
        f"/api/v1/registries/temporary/{ready_dep_sub}/publish",
        headers=admin,
        json={"note": "dependency changed after verification"},
    )
    assert dep_changed.status_code == 422, dep_changed.text
    assert ready_dep_tool["full_name"] not in global_names(client, admin)

    # Gate 5: fully cleared candidate publishes only with explicit authorized approval.
    cleared_tool, cleared_sub = make_ready_tool(client, dev, "d8_cleared_tool")
    publish = client.post(
        f"/api/v1/registries/temporary/{cleared_sub}/publish",
        headers=admin,
        json={"note": "fully cleared and explicitly approved"},
    )
    assert publish.status_code == 200, publish.text
    assert publish.json()["registry"] == "global"
    assert cleared_tool["full_name"] in global_names(client, admin)
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, cleared_tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "global"
        assert tool_row.trust_status == "APPROVED"
        assert tool_row.execution_status == "enabled"


