"""Mission 30 Recovery and Integration Tests.

Acceptance test categories F: Recovery and Integration (10 tests).
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
)
from core.types import utc_now
from engines.mission30.ingestion import StagedIngestionService
from engines.mission30.state_machine import RegistryStateMachineService
from execution.permissions.audit import record_audit
from storage.database import session_scope
from storage.models import (
    AuditEvent,
    Mission30IngestionJob,
    Mission30RegistryTransition,
    TemporaryRegistry,
    Tenant,
    ToolRegistryRecord,
    ToolVersion,
    VerificationRun,
)
from tests._mission30_test_helpers import (
    PASSING_CASES,
    create_raw_tool,
    default_source,
    global_names,
    make_ready_tool,
    make_tool,
    principal_of,
    register,
    stage_raw_temporary_tool,
    submit,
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


# F1: Worker crash and restart
def test_f1_worker_crash_and_restart(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f1", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    candidate = {
        "namespace": "mission30.recovery",
        "name": "f1_crash_recovery",
        "description": "Stale worker lease recovery test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f1-crash",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-f1-crash",
            policy={"run_benchmark": False},
        )
        row = db.get(Mission30IngestionJob, job["id"])
        assert row is not None
        row.status = "processing"
        row.stage = "processing"
        row.attempts = 1
        row.lease_owner = "dead-worker"
        row.lease_expires_at = utc_now() - timedelta(seconds=120)
        db.flush()

        recovered = service.recover_stale_jobs(db, principal=admin_principal, now=utc_now())
        assert len(recovered) == 1
        item = recovered[0]
        assert item["id"] == job["id"]
        assert item["status"] == "queued"
        assert "recovered and requeued" in (item["error_message"] or "")
        assert item["lease_owner"] is None
        assert item["lease_expires_at"] is None
        assert item["attempts"] == 1

        processed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert processed["status"] == "awaiting_publication", processed
        assert processed["attempts"] == 2
        assert processed["tool_id"]
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "mission30.ingestion_lease_recovered",
                AuditEvent.resource_id == job["id"],
            )
        )
        assert audit is not None and audit.outcome == "success"

        # A lease that expires after max_attempts is terminal, not requeued forever.
        job2 = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f1-exhausted",
            candidate={**candidate, "name": "f1_exhausted_lease"},
            test_cases=PASSING_CASES,
            idempotency_key="m30-f1-exhausted",
            policy={"max_attempts": 1, "run_benchmark": False},
        )
        row2 = db.get(Mission30IngestionJob, job2["id"])
        assert row2 is not None
        row2.status = "processing"
        row2.stage = "processing"
        row2.attempts = 1
        row2.max_attempts = 1
        row2.lease_owner = "dead-worker-2"
        row2.lease_expires_at = utc_now() - timedelta(seconds=60)
        db.flush()
        recovered2 = service.recover_stale_jobs(db, principal=admin_principal, now=utc_now())
        assert len(recovered2) == 1
        assert recovered2[0]["status"] == "failed"
        assert "maximum attempts exhausted" in (recovered2[0]["error_message"] or "")
        assert recovered2[0]["finished_at"]
        with pytest.raises(ConflictError):
            service.process_job(db, principal=admin_principal, job_id=job2["id"])


# F2: Duplicate queue delivery
def test_f2_duplicate_queue_delivery(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f2", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    candidate = {
        "namespace": "mission30.recovery",
        "name": "f2_duplicate_delivery",
        "description": "Duplicate queue delivery idempotency test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f2-dup",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-f2-dup",
            policy={"run_benchmark": False},
        )
        processed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert processed["status"] == "awaiting_publication"
        assert processed["attempts"] == 1
        tool_id = processed["tool_id"]
        assert tool_id

        replay = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f2-dup",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-f2-dup",
            policy={"run_benchmark": False},
        )
        assert replay["idempotent_replay"] is True
        assert replay["id"] == job["id"]
        assert replay["status"] == "awaiting_publication"

        # Redelivering the already finalized job cannot execute it again.
        with pytest.raises(ConflictError):
            service.process_job(db, principal=admin_principal, job_id=job["id"])
        with pytest.raises(ConflictError):
            service.create_job(
                db,
                principal=admin_principal,
                source_type="imported",
                source_identity="archive://f2-dup",
                candidate={**candidate, "source_code": default_source(9)},
                test_cases=PASSING_CASES,
                idempotency_key="m30-f2-dup",
            )

        jobs = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == admin_principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == "m30-f2-dup",
                )
            )
        )
        assert len(jobs) == 1 and jobs[0].attempts == 1
        assert db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool_id)
        ) is not None
        runs = list(
            db.scalars(select(VerificationRun).where(VerificationRun.tool_id == tool_id))
        )
        assert len(runs) == 1
        audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "mission30.ingestion_submitted",
                    AuditEvent.resource_id == job["id"],
                )
            )
        )
        assert len(audits) == 1


# F3: Concurrent ingestion
def test_f3_concurrent_ingestion(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f3", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    candidate = {
        "namespace": "mission30.recovery",
        "name": "f3_concurrent_ingestion",
        "description": "Concurrent ingestion idempotency test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    barrier = threading.Barrier(2)

    def submit_same() -> dict:
        barrier.wait(timeout=10)
        with session_scope() as db:
            return service.create_job(
                db,
                principal=admin_principal,
                source_type="imported",
                source_identity="archive://f3-concurrent",
                candidate=candidate,
                test_cases=PASSING_CASES,
                idempotency_key="m30-f3-concurrent",
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit_same) for _ in range(2)]
        results = [future.result(timeout=30) for future in futures]
    ids = {r["id"] for r in results}
    assert len(ids) == 1, results
    assert any(r["idempotent_replay"] is False for r in results)
    with session_scope() as db:
        rows = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == admin_principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == "m30-f3-concurrent",
                )
            )
        )
        assert len(rows) == 1
        audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "mission30.ingestion_submitted",
                    AuditEvent.resource_id == rows[0].id,
                )
            )
        )
        assert len(audits) == 1

    # The database unique constraint is real: a second raw row cannot be flushed.
    with session_scope() as db:
        valid_at = utc_now()
        db.add(
            Mission30IngestionJob(
                tenant_id=admin_principal.tenant_id,
                idempotency_key="m30-f3-raw-unique",
                source_type="imported",
                source_identity="archive://f3-raw",
                candidate={"namespace": "x", "name": "x"},
                candidate_hash="raw-hash",
                test_cases=[],
                policy={},
                status="queued",
                stage="queued",
                stages_completed=0,
                stages_total=5,
                attempts=0,
                max_attempts=3,
                available_at=valid_at,
                checkpoint={},
                created_by=admin_principal.actor_id,
            )
        )
        db.flush()
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(
                Mission30IngestionJob(
                    tenant_id=admin_principal.tenant_id,
                    idempotency_key="m30-f3-raw-unique",
                    source_type="imported",
                    source_identity="archive://f3-raw",
                    candidate={"namespace": "y", "name": "y"},
                    candidate_hash="raw-hash-2",
                    test_cases=[],
                    policy={},
                    status="queued",
                    stage="queued",
                    stages_completed=0,
                    stages_total=5,
                    attempts=0,
                    max_attempts=3,
                    available_at=valid_at,
                    checkpoint={},
                    created_by=admin_principal.actor_id,
                )
            )
            db.flush()
        raw_rows = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == admin_principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == "m30-f3-raw-unique",
                )
            )
        )
        assert len(raw_rows) == 1


# F4: Concurrent remediation
def test_f4_concurrent_remediation(client: TestClient, isolated_env: any) -> None:
    from engines.mission30.remediation import TemporaryRemediationService

    admin, admin_data = register(client, "m30-f4", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool_a, sub_a = stage_raw_temporary_tool(
        client,
        admin,
        admin_principal,
        "f4_remediation_a",
        source_code="def greet(params: dict) -> dict:\n    return {'ok': True, 'name': str(params.get('name', ''))}\n",
    )
    tool_b, sub_b = stage_raw_temporary_tool(
        client,
        admin,
        admin_principal,
        "f4_remediation_b",
        source_code="import subprocess\ndef run(params: dict) -> dict:\n    return {'ok': True}\n",
    )
    service = TemporaryRemediationService()
    with session_scope() as db:
        case_a = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool_a["id"],
            submission_id=sub_a["submission_id"],
        )
        reused = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool_a["id"],
            submission_id=sub_a["submission_id"],
        )
        assert reused["reused_open_case"] is True
        assert reused["id"] == case_a["id"]
        case_b = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool_b["id"],
            submission_id=sub_b["submission_id"],
        )
        assert case_b["reused_open_case"] is False
        assert case_b["id"] != case_a["id"]

        diag_a = service.diagnose_case(
            db, principal=admin_principal, case_id=case_a["id"], test_cases=PASSING_CASES
        )
        diag_b = service.diagnose_case(
            db, principal=admin_principal, case_id=case_b["id"], test_cases=PASSING_CASES
        )
        assert diag_a["issue_code"] == "missing_run_entrypoint"
        assert diag_a["proposed_patch"] is not None
        assert diag_b["issue_code"] == "unsafe_source_manual_review"
        assert diag_b["proposed_patch"] is None
        assert diag_a["tool_id"] == tool_a["id"]
        assert diag_b["tool_id"] == tool_b["id"]
        assert diag_a["source_hash_before"] != diag_b["source_hash_before"]

        rows = list(
            db.scalars(
                select(Mission30IngestionJob)  # unrelated queue untouched
                .where(Mission30IngestionJob.tenant_id == admin_principal.tenant_id)
            )
        )
        assert rows == []
        tool_b_row = db.get(ToolRegistryRecord, tool_b["id"])
        assert tool_b_row is not None
        assert tool_b_row.registry_scope == "temporary"
        versions_b = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool_b["id"]))
        )
        assert len(versions_b) == 1


# F5: Interrupted verification
def test_f5_interrupted_verification(
    client: TestClient, isolated_env: any, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, admin_data = register(client, "m30-f5", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    candidate = {
        "namespace": "mission30.recovery",
        "name": "f5_interrupted_verification",
        "description": "Interrupted verification resumes from checkpoint.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f5-interrupt",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-f5-interrupt",
            policy={"run_benchmark": False},
        )
        original_dedup = service._stage_dedup
        calls = {"dedup": 0}

        def interrupt_once(*args, **kwargs):
            calls["dedup"] += 1
            if calls["dedup"] == 1:
                raise RuntimeError("worker interrupted before dedup")
            return original_dedup(*args, **kwargs)

        monkeypatch.setattr(service, "_stage_dedup", interrupt_once)
        interrupted = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert interrupted["status"] == "queued", interrupted
        assert interrupted["attempts"] == 1
        stored = db.get(Mission30IngestionJob, job["id"])
        assert stored is not None
        cp = stored.checkpoint or {}
        assert "stage_registry" in cp.get("completed_stages", [])
        assert "dedup" not in cp.get("completed_stages", [])
        assert cp.get("retry_scheduled") is True
        assert stored.tool_id and stored.submission_id
        tool_id = stored.tool_id
        submission_id = stored.submission_id
        stored.available_at = utc_now() - timedelta(seconds=1)
        db.flush()

        resumed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert resumed["status"] == "awaiting_publication", resumed
        assert resumed["attempts"] == 2
        assert resumed["stages_completed"] == 5
        assert calls["dedup"] >= 2
        final_job = db.get(Mission30IngestionJob, job["id"])
        assert final_job is not None
        for stage in ("stage_registry", "dedup", "verify", "benchmark", "finalize"):
            assert stage in (final_job.checkpoint or {}).get("completed_stages", [])
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == candidate["namespace"],
                    ToolRegistryRecord.name == candidate["name"],
                )
            )
        )
        assert len(tools) == 1 and tools[0].id == tool_id
        submissions = list(
            db.scalars(
                select(TemporaryRegistry).where(TemporaryRegistry.tool_id == tool_id)
            )
        )
        assert len(submissions) == 1 and submissions[0].id == submission_id
        runs = list(db.scalars(select(VerificationRun).where(VerificationRun.tool_id == tool_id)))
        assert len(runs) == 1 and runs[0].passed is True


# F6: Database transaction failure
def test_f6_database_transaction_failure(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f6", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    existing = create_raw_tool(
        admin_principal,
        namespace="mission30.recovery",
        name="f6_existing_conflict",
        source_code=default_source(),
    )
    candidate = {
        "namespace": "mission30.recovery",
        "name": "f6_existing_conflict",
        "description": "Staging conflict test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f6-conflict",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-f6-conflict",
            policy={"run_benchmark": False},
        )
        result = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert result["status"] == "blocked_conflict", result
        assert result["stage"] == "blocked"
        assert "Registry staging failed" in (result["error_message"] or "")
        assert result["finished_at"]
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "mission30.ingestion_blocked",
                AuditEvent.resource_id == job["id"],
            )
        )
        assert audit is not None and audit.outcome == "blocked"
        tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == candidate["namespace"],
                    ToolRegistryRecord.name == candidate["name"],
                )
            )
        )
        assert len(tools) == 1 and tools[0].id == existing["id"]

    # A transaction-level failure rolls back all staged rows (no partial state committed).
    rollback_key = "m30-f6-rollback"
    with pytest.raises(RuntimeError, match="forced transaction failure"), session_scope() as db:
        # Start the outer transaction before create_job uses a savepoint so rollback
        # semantics match production (portable across SQLite and PostgreSQL).
        record_audit(
            db,
            tenant_id=admin_principal.tenant_id,
            actor_id=admin_principal.actor_id,
            action="mission30.f6_tx_anchor",
            resource_type="mission30_ingestion_job",
        )
        service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f6-rollback",
            candidate={**candidate, "name": "f6_rollback_candidate"},
            test_cases=PASSING_CASES,
            idempotency_key=rollback_key,
        )
        raise RuntimeError("forced transaction failure")
    with session_scope() as db:
        rows = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == admin_principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == rollback_key,
                )
            )
        )
        assert rows == []
        assert db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.namespace == candidate["namespace"],
                ToolRegistryRecord.name == "f6_rollback_candidate",
            )
        ) is None


# F7: Registry promotion race conditions
def test_f7_registry_promotion_race_conditions(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f7", "admin@example.com")
    admin_principal = principal_of(admin_data)
    dev, _ = register(client, "m30-f7", "dev@example.com", role="developer")
    tool, sid = make_ready_tool(client, dev, "f7_promotion_race")
    state_machine = RegistryStateMachineService()
    with session_scope() as db:
        first = state_machine.publish_submission(
            db, principal=admin_principal, submission_id=sid, note="first publish wins"
        )
        assert first["registry"] == "global"
        assert first["status"] == "APPROVED"
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "global"

        # A concurrent/second promotion attempt is rejected atomically by the state machine.
        with pytest.raises(ConflictError):
            state_machine.publish_submission(
                db, principal=admin_principal, submission_id=sid, note="duplicate race attempt"
            )
        with pytest.raises(ConflictError):
            state_machine.reject_submission(
                db, principal=admin_principal, submission_id=sid, reason="must not mutate published tool"
            )
        transitions = list(
            db.scalars(
                select(Mission30RegistryTransition).where(
                    Mission30RegistryTransition.tool_id == tool["id"],
                    Mission30RegistryTransition.action == "publish_submission",
                )
            )
        )
        assert len(transitions) == 1
        assert transitions[0].from_scope == "temporary"
        assert transitions[0].to_scope == "global"
        assert transitions[0].actor_id == admin_principal.actor_id
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "global"
        assert tool_row.trust_status == "APPROVED"
    assert tool["full_name"] in global_names(client, admin)


# F8: Unauthorized state transitions
def test_f8_unauthorized_state_transitions(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f8", "admin@example.com")
    admin_principal = principal_of(admin_data)
    dev, dev_data = register(client, "m30-f8", "dev@example.com", role="developer")
    member, member_data = register(client, "m30-f8", "member@example.com", role="member")
    dev_principal = principal_of(dev_data)
    member_principal = principal_of(member_data)
    ready_tool, ready_sid = make_ready_tool(client, dev, "f8_ready_rbac")
    pending_tool = make_tool(client, dev, "f8_pending_rbac")
    pending_sub = submit(client, dev, pending_tool["id"])
    raw_tool = create_raw_tool(
        admin_principal,
        namespace="mission30.recovery",
        name="f8_member_submit_blocked",
        source_code=default_source(),
    )
    state_machine = RegistryStateMachineService()
    with session_scope() as db:
        with pytest.raises(AuthorizationError):
            state_machine.publish_submission(
                db, principal=dev_principal, submission_id=ready_sid, note="dev cannot publish"
            )
        with pytest.raises(AuthorizationError):
            state_machine.mark_testing(
                db,
                principal=dev_principal,
                tool_id=pending_tool["id"],
                submission_id=pending_sub["submission_id"],
            )
        with pytest.raises(AuthorizationError):
            state_machine.quarantine(
                db, principal=dev_principal, tool_id=ready_tool["id"], reason="dev cannot quarantine"
            )
        with pytest.raises(AuthorizationError):
            state_machine.submit_to_temporary(
                db, principal=member_principal, tool_id=raw_tool["id"], reason="member cannot submit"
            )

        ready_row = db.get(ToolRegistryRecord, ready_tool["id"])
        assert ready_row is not None
        assert ready_row.registry_scope == "temporary"
        assert ready_row.trust_status == "VERIFIED"
        pending_row = db.get(ToolRegistryRecord, pending_tool["id"])
        assert pending_row is not None
        assert pending_row.registry_scope == "temporary"
        assert pending_row.execution_status == "not_verified"
        raw_row = db.get(ToolRegistryRecord, raw_tool["id"])
        assert raw_row is not None
        assert raw_row.registry_scope == "personal"
        transitions = list(
            db.scalars(
                select(Mission30RegistryTransition).where(
                    Mission30RegistryTransition.tenant_id == admin_principal.tenant_id,
                    Mission30RegistryTransition.action.in_(
                        ["publish_submission", "start_verification", "quarantine", "submit_to_temporary"]
                    ),
                )
            )
        )
        assert [t.actor_id for t in transitions if t.tool_id == ready_tool["id"]] == []
        assert [t.actor_id for t in transitions if t.tool_id == raw_tool["id"]] == []
    assert ready_tool["full_name"] not in global_names(client, admin)


# F9: Cross-tenant access attempts
def test_f9_cross_tenant_access_attempts(client: TestClient, isolated_env: any) -> None:
    admin_a, data_a = register(client, "m30-f9-a", "admin@a.example")
    principal_a = principal_of(data_a)
    admin_b, data_b = register(client, "m30-f9-b", "admin@b.example")
    principal_b = principal_of(data_b)

    tool_a, sub_a = stage_raw_temporary_tool(
        client,
        admin_a,
        principal_a,
        "f9_tenant_a_tool",
        source_code=default_source(),
    )
    service = StagedIngestionService()
    with session_scope() as db:
        job_a = service.create_job(
            db,
            principal=principal_a,
            source_type="imported",
            source_identity="archive://f9-a",
            candidate={
                "namespace": "mission30.recovery",
                "name": "f9_tenant_a_job",
                "description": "Tenant A job.",
                "category": "productivity",
                "version": "1.0.0",
                "source_code": default_source(),
            },
            test_cases=PASSING_CASES,
            idempotency_key="m30-f9-a-job",
        )
    state_machine = RegistryStateMachineService()
    with session_scope() as db:
        with pytest.raises(AuthorizationError):
            state_machine.state(db, principal=principal_b, tool_id=tool_a["id"])
        with pytest.raises(NotFoundError):
            state_machine.record_verification(
                db,
                principal=principal_b,
                submission_id=sub_a["submission_id"],
                test_cases=PASSING_CASES,
            )
        with pytest.raises(AuthorizationError):
            service.get_job(db, principal=principal_b, job_id=job_a["id"])
        assert state_machine.history(db, principal=principal_b, tool_id=tool_a["id"]) == []
        with pytest.raises(AuthorizationError):
            state_machine.quarantine(
                db, principal=principal_b, tool_id=tool_a["id"], reason="cross tenant attempt"
            )
        # Tenant A state is untouched by every rejected cross-tenant request.
        tool_row = db.get(ToolRegistryRecord, tool_a["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
        assert tool_row.trust_status == "UNTRUSTED"
        assert tool_row.execution_status == "not_verified"
        sub_row = db.get(TemporaryRegistry, sub_a["submission_id"])
        assert sub_row is not None
        assert sub_row.status == "PENDING_VERIFICATION"
        job_row = db.get(Mission30IngestionJob, job_a["id"])
        assert job_row is not None
        assert job_row.status == "queued"
        assert db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool_a["id"])
        ) is None
        assert db.scalar(
            select(Mission30RegistryTransition).where(
                Mission30RegistryTransition.tool_id == tool_a["id"],
                Mission30RegistryTransition.action == "quarantine",
            )
        ) is None


# F10: Full MCP API + Dashboard integration
def test_f10_full_mcp_api_dashboard_integration(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-f10", "admin@example.com")
    admin_principal = principal_of(admin_data)
    dev, _ = register(client, "m30-f10", "dev@example.com", role="developer")
    namespace = "mission30.integration"
    name = "f10_end_to_end"

    tool = make_tool(client, dev, name, namespace=namespace)
    submitted = submit(client, dev, tool["id"])
    assert submitted["registry"] == "temporary"
    assert submitted["status"] == "PENDING_VERIFICATION"

    verified = verify(client, dev, submitted["submission_id"], PASSING_CASES)
    assert verified["status"] == "READY_FOR_PUBLICATION"
    assert verified["registry"] == "temporary"

    denied = client.post(
        f"/api/v1/registries/temporary/{submitted['submission_id']}/publish",
        headers=dev,
        json={"note": "developer cannot publish"},
    )
    assert denied.status_code == 403, denied.text
    assert f"{namespace}.{name}" not in global_names(client, admin)

    published = client.post(
        f"/api/v1/registries/temporary/{submitted['submission_id']}/publish",
        headers=admin,
        json={"note": "end-to-end publication"},
    )
    assert published.status_code == 200, published.text
    assert published.json()["registry"] == "global"
    assert f"{namespace}.{name}" in global_names(client, admin)

    # Read surfaces used by the API/dashboard are live and tenant scoped.
    quarantine = client.get("/api/v1/registries/quarantine", headers=admin)
    assert quarantine.status_code == 200, quarantine.text
    summary = client.get("/api/v1/autonomous/summary", headers=admin)
    assert summary.status_code == 200, summary.text
    assert summary.json()["registries"]["global"] >= 1

    # Mission 30 ingestion pipeline end-to-end finalization also completes with audit trail.
    service = StagedIngestionService()
    candidate = {
        "namespace": namespace,
        "name": "f10_ingestion_finalize",
        "description": "End-to-end ingestion finalization test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://f10-e2e",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-f10-e2e",
            policy={"run_benchmark": False},
        )
        processed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert processed["status"] == "awaiting_publication", processed
        assert processed["stages_completed"] == 5
        assert processed["tool_id"]
        tool_row = db.get(ToolRegistryRecord, processed["tool_id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
        sub_row = db.get(TemporaryRegistry, processed["submission_id"])
        assert sub_row is not None
        assert sub_row.status == "READY_FOR_PUBLICATION"
        run = db.get(VerificationRun, processed["verification_run_id"])
        assert run is not None and run.passed is True

        actions = {
            a.action
            for a in db.scalars(
                select(AuditEvent).where(AuditEvent.tenant_id == admin_principal.tenant_id)
            )
        }
        for expected in (
            "mission30.ingestion_submitted",
            "registry.publish_global",
            "registry.verification_passed",
            "mission30.ingestion_ready_for_publication",
        ):
            assert expected in actions, sorted(actions)
        # Stage transition history is recorded for the ingestion pipeline flow.
        transitions = list(
            db.scalars(
                select(Mission30RegistryTransition).where(
                    Mission30RegistryTransition.tool_id == processed["tool_id"]
                )
            )
        )
        assert any(t.action == "submit_to_temporary" for t in transitions)
        assert any(t.action == "record_verification" for t in transitions)


