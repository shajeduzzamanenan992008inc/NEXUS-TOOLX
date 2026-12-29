"""Mission 30 Ingestion Tests.

Acceptance test categories A: Ingestion Tests (6 tests).
"""
from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError
from core.types import RegistryScope, TemporaryRegistryStatus
from engines.mission30.ingestion import StagedIngestionService
from storage.database import session_scope
from storage.models import (
    Agent,
    AuditEvent,
    ExternalImportRequest,
    Mission30IngestionJob,
    TemporaryRegistry,
    Tenant,
    ToolProvenance,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
    VerificationRun,
)
from tests._mission30_test_helpers import (
    PASSING_CASES,
    default_source,
    principal_of,
    register,
)


def _seed_re_tools(db: Session, tenant_id: int) -> None:
    """Seed the REA tool catalog for testing."""
    from registry.metadata.re_tools import seed_re_tools
    tenant_row = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if tenant_row is not None:
        seed_re_tools(db, tenant_row.id)


def _import_candidate(name: str) -> dict[str, object]:
    return {
        "namespace": "mission30.ingestion",
        "name": name,
        "description": f"Mission 30 import policy candidate {name}.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
        "license_spdx": "MIT",
        "risk_level": "low",
    }


# A1: All Allow auto-stages tool in Temporary Registry
def test_a1_all_allow_auto_stages_to_temporary(client: TestClient, isolated_env: any) -> None:
    admin, _ = register(client, "m30-a1", "admin@example.com")
    updated = client.put(
        "/api/v1/autonomous/import-policy", headers=admin, json={"mode": "all_allow"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["policy_mode"] == "all_allow"
    policy = client.get("/api/v1/autonomous/import-policy", headers=admin)
    assert policy.status_code == 200
    assert policy.json()["policy_mode"] == "all_allow"

    resp = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "source_type": "agent",
            "source_identity": "agent:m30-a1",
            "candidate": _import_candidate("a1_all_allow_stage"),
            "test_cases": PASSING_CASES,
            "idempotency_key": "m30-a1-all-allow",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "verified_temporary", body
    assert body["policy_mode"] == "all_allow"
    assert body["tool_id"] is not None
    assert body["summary"]["promotion_allowed"] is False
    assert body["summary"]["auto_promote_allowed"] is False
    tool_id = body["tool_id"]

    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, tool_id)
        assert tool is not None
        assert tool.namespace == "mission30.ingestion"
        assert tool.name == "a1_all_allow_stage"
        assert tool.registry_scope == "temporary"
        assert tool.execution_status == "not_verified"
        assert tool.trust_status in {"VERIFIED", "APPROVED"}
        submission = db.scalar(
            select(TemporaryRegistry).where(
                TemporaryRegistry.tool_id == tool_id,
                TemporaryRegistry.subject_type == "tool",
            )
        )
        assert submission is not None
        assert submission.status == "READY_FOR_PUBLICATION"
        run = db.scalar(select(VerificationRun).where(VerificationRun.subject_id == body["id"]))
        assert run is not None and run.passed is True and run.status == "passed"
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "autonomous.external_import_submitted",
                AuditEvent.resource_id == body["id"],
            )
        )
        assert audit is not None
        assert audit.details.get("mode") == "all_allow"
        assert audit.details.get("status") == "verified_temporary"

    # All Allow still lands in Temporary and is never directly executable.
    blocked = client.post(
        f"/api/v1/tools/{tool_id}/execute", headers=admin, json={"params": {"name": "x"}}
    )
    assert blocked.status_code == 403, blocked.text
    assert "temporary registry" in blocked.text.lower()


# A2: Ask mode follows approval policy
def test_a2_ask_mode_follows_approval_policy(client: TestClient, isolated_env: any) -> None:
    admin, _ = register(client, "m30-a2", "admin@example.com")
    member, _ = register(client, "m30-a2", "member@example.com", role="member")

    policy = client.get("/api/v1/autonomous/import-policy", headers=admin)
    assert policy.status_code == 200, policy.text
    assert policy.json()["policy_mode"] == "ask"

    submitted = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "source_type": "agent",
            "source_identity": "agent:m30-a2",
            "candidate": _import_candidate("a2_ask_gate"),
            "test_cases": PASSING_CASES,
            "idempotency_key": "m30-a2-ask-gate",
        },
    )
    assert submitted.status_code == 200, submitted.text
    pending = submitted.json()
    assert pending["status"] == "pending_user_approval"
    assert pending["policy_mode"] == "ask"
    assert pending["tool_id"] is None
    assert pending["verification_run_id"] is None
    assert "approval" in pending["reason"].lower()
    request_id = pending["id"]

    with session_scope() as db:
        # Under ASK nothing is verified or registered before approval.
        assert (
            db.scalar(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == "mission30.ingestion",
                    ToolRegistryRecord.name == "a2_ask_gate",
                )
            )
            is None
        )
        assert (
            db.scalar(select(VerificationRun).where(VerificationRun.subject_id == request_id))
            is None
        )
        stored = db.get(ExternalImportRequest, request_id)
        assert stored is not None
        assert stored.status == "pending_user_approval"
        assert stored.policy_mode == "ask"

    # A member cannot approve an import request.
    denied = client.post(
        f"/api/v1/autonomous/import-requests/{request_id}/approve",
        headers=member,
        json={"note": "member bypass", "test_cases": PASSING_CASES},
    )
    assert denied.status_code == 403, denied.text
    with session_scope() as db:
        stored = db.get(ExternalImportRequest, request_id)
        assert stored is not None and stored.status == "pending_user_approval"

    approved = client.post(
        f"/api/v1/autonomous/import-requests/{request_id}/approve",
        headers=admin,
        json={"note": "approved in behavioral test", "test_cases": PASSING_CASES},
    )
    assert approved.status_code == 200, approved.text
    verified = approved.json()
    assert verified["status"] == "verified_temporary", verified
    assert verified["tool_id"] is not None
    assert verified["verification_run_id"] is not None
    assert verified["summary"]["promotion_allowed"] is False
    assert verified["decided_by"] is not None
    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, verified["tool_id"])
        assert tool is not None
        assert tool.registry_scope == "temporary"
        assert tool.execution_status == "not_verified"
        submission = db.scalar(
            select(TemporaryRegistry).where(
                TemporaryRegistry.tool_id == tool.id,
                TemporaryRegistry.subject_type == "tool",
            )
        )
        assert submission is not None and submission.status == "READY_FOR_PUBLICATION"
        run = db.scalar(select(VerificationRun).where(VerificationRun.subject_id == request_id))
        assert run is not None and run.passed is True
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "autonomous.external_import_approved",
                AuditEvent.resource_id == request_id,
            )
        )
        assert audit is not None

    # Rejecting a separate request under ASK creates no tool.
    second = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "source_type": "agent",
            "source_identity": "agent:m30-a2-reject",
            "candidate": _import_candidate("a2_ask_reject"),
            "test_cases": PASSING_CASES,
            "idempotency_key": "m30-a2-ask-reject",
        },
    )
    assert second.status_code == 200, second.text
    reject_id = second.json()["id"]
    assert second.json()["status"] == "pending_user_approval"
    rejected = client.post(
        f"/api/v1/autonomous/import-requests/{reject_id}/reject",
        headers=admin,
        json={"reason": "rejected in behavioral test"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["tool_id"] is None
    with session_scope() as db:
        assert (
            db.scalar(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == "mission30.ingestion",
                    ToolRegistryRecord.name == "a2_ask_reject",
                )
            )
            is None
        )


# A3: Initial staging does not execute the tool
def test_a3_initial_staging_does_not_execute_tool(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-a3", "admin@example.com")
    admin_principal = principal_of(admin_data)
    marker = isolated_env / "a3_execution_marker.txt"
    namespace = "mission30.ingestion"
    name = "a3_no_execute"
    source = (
        "def run(params: dict) -> dict:\n"
        f"    open({marker.as_posix()!r}, 'w').write('executed')\n"
        "    return {'ok': True}\n"
    )
    candidate = {
        "namespace": namespace,
        "name": name,
        "description": "Staging must not execute this tool source.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": source,
    }
    service = StagedIngestionService()
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://a3-no-execute",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-a3-initial-staging",
        )
        assert job["status"] == "queued"
        assert job["stage"] == "queued"
        assert job["attempts"] == 0
        assert job["idempotent_replay"] is False

        # Submission stores the durable payload only: no tool row, registry row, or execution.
        assert db.get(Mission30IngestionJob, job["id"]) is not None
        assert db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.namespace == namespace, ToolRegistryRecord.name == name
            )
        ) is None
        assert db.scalar(
            select(TemporaryRegistry).where(TemporaryRegistry.tenant_id == admin_principal.tenant_id)
        ) is None
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "mission30.ingestion_submitted",
                AuditEvent.resource_id == job["id"],
            )
        )
        assert audit is not None
        assert audit.details.get("executed_on_submit") is False
        assert audit.details.get("candidate_hash") == job["candidate_hash"]
    assert not marker.exists(), "create_job must never execute staged candidate code"


# A4: Duplicate events are idempotent
def test_a4_duplicate_events_idempotent(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-a4", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    candidate = {
        "namespace": "mission30.ingestion",
        "name": "a4_idempotent",
        "description": "Duplicate ingestion delivery test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        first = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://a4-idempotent",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-a4-dup-key",
        )
        assert first["idempotent_replay"] is False
        replay = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://a4-idempotent",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-a4-dup-key",
        )
        assert replay["idempotent_replay"] is True
        assert replay["id"] == first["id"]
        rows = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == admin_principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == "m30-a4-dup-key",
                )
            )
        )
        assert len(rows) == 1
        audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "mission30.ingestion_submitted",
                    AuditEvent.resource_id == first["id"],
                )
            )
        )
        assert len(audits) == 1

        # Same key with a different candidate payload is refused, never overwritten.
        changed = {**candidate, "source_code": default_source(2)}
        with pytest.raises(ConflictError):
            service.create_job(
                db,
                principal=admin_principal,
                source_type="imported",
                source_identity="archive://a4-idempotent",
                candidate=changed,
                test_cases=PASSING_CASES,
                idempotency_key="m30-a4-dup-key",
            )
        stored = db.get(Mission30IngestionJob, first["id"])
        assert stored is not None
        assert stored.candidate["source_code"] == candidate["source_code"]


# A5: Source/provenance is preserved through the ingestion pipeline
def test_a5_source_provenance_preserved(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-a5", "admin@example.com")
    admin_principal = principal_of(admin_data)
    namespace = "mission30.ingestion"
    name = "a5_provenance"
    source = (
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': str(params.get('name', '')), 'version': '2.3.4'}\n"
    )
    candidate = {
        "namespace": namespace,
        "name": name,
        "description": "Provenance preservation ingestion test.",
        "category": "productivity",
        "version": "2.3.4",
        "canonical_id": f"{namespace}.{name}",
        "source_code": source,
        "license_spdx": "MIT",
        "source_repository": "https://example.invalid/m30/a5",
        "source_mcp_server": "mcp-a5-server",
        "origin_ref": "archive://a5/provenance",
        "author": "m30-provenance-author",
        "source_revision": "rev-a5-001",
        "runtime_requirements": {"python": "3.12", "mission30_probe": "kept"},
    }
    service = StagedIngestionService()
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="mcp",
            source_identity="mcp://a5-server/read",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-a5-provenance",
            policy={"run_benchmark": False},
        )
        processed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert processed["status"] == "awaiting_publication", processed
        assert processed["stages_completed"] == 5
        assert processed["tool_id"]
        assert processed["submission_id"]
        assert processed["verification_run_id"]

        stored_job = db.get(Mission30IngestionJob, job["id"])
        assert stored_job is not None
        assert stored_job.candidate["source_code"] == source

        tool = db.get(ToolRegistryRecord, processed["tool_id"])
        assert tool is not None
        assert tool.namespace == namespace
        assert tool.name == name
        assert tool.version == "2.3.4"
        assert tool.canonical_id == f"{namespace}.{name}"
        assert tool.registry_scope == RegistryScope.TEMPORARY.value
        assert tool.source_repository == "https://example.invalid/m30/a5"
        assert tool.source_mcp_server == "mcp-a5-server"
        runtime = tool.runtime_requirements or {}
        assert runtime.get("mission30_job_id") == job["id"]
        assert runtime.get("mission30_candidate_hash") == job["candidate_hash"]
        assert runtime.get("source_type") == "mcp"
        assert runtime.get("source_identity") == "mcp://a5-server/read"
        assert runtime.get("mission30_probe") == "kept"

        version = db.scalar(
            select(ToolVersion).where(
                ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True)
            )
        )
        assert version is not None
        assert version.version == "2.3.4"
        assert version.source_revision == "rev-a5-001"
        assert version.source_code == source
        assert version.code_hash == hashlib.sha256(source.encode("utf-8")).hexdigest()

        provenance = db.scalar(
            select(ToolProvenance).where(ToolProvenance.tool_id == tool.id)
        )
        assert provenance is not None
        assert provenance.origin_ref == "archive://a5/provenance"
        assert provenance.license_spdx == "MIT"
        assert provenance.author_identity == admin_principal.actor_id
        assert stored_job.candidate["author"] == "m30-provenance-author"
        assert provenance.artifact_sha256

        submission = db.get(TemporaryRegistry, processed["submission_id"])
        assert submission is not None
        assert submission.status == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value
        cp = submission.checkpoint_data or {}
        assert cp.get("source_type") == "mcp"
        assert cp.get("source_identity") == "mcp://a5-server/read"
        assert cp.get("candidate_hash") == job["candidate_hash"]

        run = db.get(VerificationRun, processed["verification_run_id"])
        assert run is not None
        assert run.passed is True
        assert run.source_code_hash == version.code_hash
        test_row = db.scalar(
            select(ToolTest).where(
                ToolTest.tool_id == tool.id,
                ToolTest.version == tool.version,
                ToolTest.status == "passed",
            )
        )
        assert test_row is not None
        assert (test_row.details or {}).get("verification_run_id") == run.id


# A6: Unauthorized external-agent traces are rejected
def test_a6_unauthorized_external_agent_traces_rejected(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-a6", "admin@example.com")
    dev, _ = register(client, "m30-a6", "dev@example.com", role="developer")
    admin_principal = principal_of(admin_data)
    with session_scope() as db:
        agent = Agent(
            tenant_id=admin_principal.tenant_id,
            name="m30-a6-unauthorized-agent",
            agent_type="external_agent",
            platform="external",
            status="active",
            scopes=["tools:read"],
        )
        db.add(agent)
        db.flush()
        agent_id = agent.id

    # Unauthorized agent cannot discover anything: empty result, no visibility claimed.
    discovery = client.get(
        f"/api/v1/autonomous/external/agents/{agent_id}/discover", headers=admin
    )
    assert discovery.status_code == 200, discovery.text
    found = discovery.json()
    assert found["authorized_connections"] == []
    assert found["mcp_tools"] == []
    assert found["agent_created_tools"] == []
    assert "No same-agent authorization" in found["note"]

    # Non-admin principals are denied the external-agent admin surface entirely.
    denied = client.get(
        f"/api/v1/autonomous/external/agents/{agent_id}/discover", headers=dev
    )
    assert denied.status_code == 403, denied.text

    # An import trace from an unauthorized agent is held for approval, not imported.
    namespace = "mission30.ingestion"
    name = "a6_unauthorized_trace"
    candidate = {
        "namespace": namespace,
        "name": name,
        "description": "Unauthorized external agent trace must be held.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    submitted = client.post(
        "/api/v1/autonomous/import-requests",
        headers=admin,
        json={
            "agent_id": agent_id,
            "source_type": "agent",
            "source_identity": "external-agent:unauthorized-trace",
            "candidate": candidate,
            "test_cases": PASSING_CASES,
        },
    )
    assert submitted.status_code == 200, submitted.text
    body = submitted.json()
    assert body["status"] == "pending_user_approval", body
    assert body["policy_mode"] == "ask"
    with session_scope() as db:
        assert db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.namespace == namespace,
                ToolRegistryRecord.name == name,
            )
        ) is None
        request = db.get(ExternalImportRequest, body["id"])
        assert request is not None
        assert request.agent_id == agent_id
        assert request.status == "pending_user_approval"


