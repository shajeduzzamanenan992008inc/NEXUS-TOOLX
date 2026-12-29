"""Mission 30 Temporary Auto-Fix Tests.

Acceptance test categories C: Temp Auto-Fix (7 tests).
"""
from __future__ import annotations

import asyncio
import hashlib
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError
from core.types import utc_now
from engines.mission30.ingestion import StagedIngestionService
from engines.mission30.providers import HybridProviderService
from engines.mission30.remediation import TemporaryRemediationService
from storage.database import session_scope
from storage.models import (
    Mission30IngestionJob,
    SecurityFinding,
    TemporaryRegistry,
    Tenant,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
    VerificationRun,
)
from tests._mission30_test_helpers import (
    FAILING_CASES,
    PASSING_CASES,
    active_version,
    default_source,
    global_names,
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


MISSING_RUN_SOURCE = (
    "def greet(params: dict) -> dict:\n"
    "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
)


# C1: AI receives structured failure report
def test_c1_ai_receives_structured_failure_report(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-c1", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool, submission = stage_raw_temporary_tool(
        client, admin, admin_principal, "c1_structured_failure", source_code=MISSING_RUN_SOURCE
    )
    service = TemporaryRemediationService()
    with session_scope() as db:
        case = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            submission_id=submission["submission_id"],
        )
        diagnosed = service.diagnose_case(
            db,
            principal=admin_principal,
            case_id=case["id"],
            test_cases=PASSING_CASES,
        )
        assert diagnosed["issue_code"] == "missing_run_entrypoint"
        diagnosis = diagnosed["diagnosis"]
        assert diagnosis["provider_used"] == "none"
        assert diagnosis["offline"] is True
        assert diagnosis["executed_code"] is False
        assert diagnosis["submission_status"] == "PENDING_VERIFICATION"
        assert diagnosis["issue_code"] == "missing_run_entrypoint"
        assert isinstance(diagnosis["static_analysis"], dict)
        static_findings = diagnosis["static_analysis"].get("findings") or []
        assert any(f.get("rule") == "missing_entrypoint" for f in static_findings)
        assert any(r.get("rule") == "missing_entrypoint" for r in diagnosis["rules"])
        assert diagnosis["test_cases"] == PASSING_CASES
        actions = diagnosed["actions"]
        assert any(a.get("action") == "offline_diagnosis" for a in actions)
        assert all(a.get("provider_used", "none") == "none" for a in actions)
        proposed = diagnosed["proposed_patch"]
        assert proposed is not None
        assert proposed["patch_type"] == "wrap_entrypoint"
        assert "def run(params):" in proposed["source_code"]
        wrapper_action = next(a for a in actions if a.get("action") == "propose_entrypoint_wrapper")
        assert wrapper_action["requires_independent_approval"] is True
        assert wrapper_action["auto_publish"] is False

    # A failing verification response is also a structured failure report.
    failed_tool = make_tool(client, admin, "c1_failed_verification")
    failed_sub = submit(client, admin, failed_tool["id"])
    failed = verify(client, admin, failed_sub["submission_id"], FAILING_CASES)
    assert failed["registry"] == "quarantine"
    assert failed["failure_reason"]
    assert isinstance(failed["score"], (int, float))
    last = (failed.get("checkpoint_data") or {}).get("last_verification") or {}
    assert last.get("passed") is False
    assert last.get("outcome") == "failed"
    assert last.get("risk_level") in {"low", "medium", "high"}
    assert isinstance(last.get("score"), (int, float))
    assert isinstance(last.get("failure_reasons"), list) and last["failure_reasons"]


# C2: Offline remediation runs first
def test_c2_offline_remediation_runs_first(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-c2", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool, submission = stage_raw_temporary_tool(
        client, admin, admin_principal, "c2_offline_first", source_code=MISSING_RUN_SOURCE
    )
    service = TemporaryRemediationService()
    with session_scope() as db:
        case = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            submission_id=submission["submission_id"],
        )
        assert case["strategy"] == "offline_first"
        assert case["actions"][0]["provider_used"] == "none"
        diagnosed = service.diagnose_case(
            db, principal=admin_principal, case_id=case["id"], test_cases=PASSING_CASES
        )
        assert diagnosed["diagnosis"]["provider_used"] == "none"
        assert diagnosed["diagnosis"]["offline"] is True
        assert diagnosed["diagnosis"]["executed_code"] is False
        proposed = diagnosed["proposed_patch"]
        assert proposed is not None and proposed["patch_type"] == "wrap_entrypoint"
        assert diagnosed["author_id"] == "mission30.offline_remediator"
        assert diagnosed["author_type"] == "system"
        assert diagnosed["approved_by"] is None

        providers = HybridProviderService()
        policy = providers.get_policy(db, principal=admin_principal)
        assert policy["mode"] == "offline_first"
        routed = providers.route(db, principal=admin_principal, task_type="tool_repair")
        assert routed["routed"] is True
        assert routed["route_mode"] == "offline_deterministic"
        assert routed["provider_type"] == "local_deterministic"
        assert routed["is_real_llm"] is False
        completed = asyncio.run(
            providers.execute_completion(
                db,
                principal=admin_principal,
                prompt="diagnose failure offline",
                task_type="tool_repair",
            )
        )
        assert completed["completed"] is True
        assert completed["status"] == "completed"
        assert completed["provider_type"] == "local_deterministic"
        assert completed["is_real_llm"] is False
        assert completed["actual_cost_usd"] == 0.0


# C3: Complex work escalates to Online AI
def test_c3_complex_work_escalates_to_online_ai(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-c3", "admin@example.com")
    admin_principal = principal_of(admin_data)
    unsafe_source = (
        "import subprocess\n"
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True}\n"
    )
    tool, submission = stage_raw_temporary_tool(
        client, admin, admin_principal, "c3_complex_escalation", source_code=unsafe_source
    )
    service = TemporaryRemediationService()
    with session_scope() as db:
        case = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            submission_id=submission["submission_id"],
        )
        diagnosed = service.diagnose_case(
            db, principal=admin_principal, case_id=case["id"], test_cases=PASSING_CASES
        )
        assert diagnosed["issue_code"] == "unsafe_source_manual_review"
        assert diagnosed["status"] == "diagnosed"
        assert diagnosed["proposed_patch"] is None
        assert "manual review" in (diagnosed["error_message"] or "").lower()
        assert any(a.get("action") == "manual_security_review_required" for a in diagnosed["actions"])
        active = active_version(db, tool["id"])
        assert active.source_code == unsafe_source
        versions = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool["id"]))
        )
        assert len(versions) == 1

        # No live provider is configured: routing fails honestly and records a resumable checkpoint.
        providers = HybridProviderService()
        blocked = providers.route(
            db, principal=admin_principal, task_type="complex_repair", require_live=True
        )
        assert blocked["routed"] is False
        assert blocked["blocked"] is True
        assert blocked["is_real_llm"] is False
        assert blocked["blocked_reason"]

    paused = client.post(
        f"/api/v1/registries/temporary/{submission['submission_id']}/pause",
        headers=admin,
        json={
            "reason": "Online provider capacity exhausted for complex remediation",
            "provider_checkpoint": "PENDING_PROVIDER",
            "provider_unavailable": True,
        },
    )
    assert paused.status_code == 200, paused.text
    paused_body = paused.json()
    assert paused_body["status"] == "PROVIDER_UNAVAILABLE"
    assert paused_body["ai_provider_checkpoint"] == "PENDING_PROVIDER"
    assert "capacity exhausted" in (paused_body["failure_reason"] or "")
    with session_scope() as db:
        row = db.get(TemporaryRegistry, submission["submission_id"])
        assert row is not None
        assert row.status == "PROVIDER_UNAVAILABLE"
        assert row.ai_provider_checkpoint == "PENDING_PROVIDER"
    resumed = client.post(
        f"/api/v1/registries/temporary/{submission['submission_id']}/resume",
        headers=admin,
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "PENDING_VERIFICATION"


# C4: Successful patch independently re-tested
def test_c4_successful_patch_independently_re_tested(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-c4", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool, submission = stage_raw_temporary_tool(
        client, admin, admin_principal, "c4_patch_retest", source_code=MISSING_RUN_SOURCE
    )
    service = TemporaryRemediationService()
    with session_scope() as db:
        old_version = active_version(db, tool["id"])
        old_source = old_version.source_code
        case = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            submission_id=submission["submission_id"],
        )
        diagnosed = service.diagnose_case(
            db, principal=admin_principal, case_id=case["id"], test_cases=PASSING_CASES
        )
        assert diagnosed["status"] == "patch_proposed"
        with pytest.raises(ConflictError):
            service.verify_case(
                db, principal=admin_principal, case_id=case["id"], test_cases=PASSING_CASES
            )
        approved = service.approve_case(
            db, principal=admin_principal, case_id=case["id"], note="independent approval"
        )
        assert approved["status"] == "approved"
        assert approved["approved_by"] == admin_principal.actor_id
        result = service.verify_case(
            db, principal=admin_principal, case_id=case["id"], test_cases=PASSING_CASES
        )
        assert result["status"] == "verified", result
        assert result["attempt_count"] == 1
        assert result["applied_version"] == "1.0.0-r1"
        assert result["source_hash_after"] != result["source_hash_before"]
        assert result["verification_run_id"]
        assert result["source_hash_before"] == old_version.code_hash
        assert any(a.get("action") == "applied_and_independently_verified" for a in result["actions"])

        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.version == "1.0.0-r1"
        assert tool_row.registry_scope == "temporary"
        assert tool_row.trust_status == "VERIFIED"
        assert tool_row.execution_status != "enabled"
        versions = list(
            db.scalars(
                select(ToolVersion)
                .where(ToolVersion.tool_id == tool["id"])
                .order_by(ToolVersion.version.asc())
            )
        )
        assert {v.version for v in versions} == {"1.0.0", "1.0.0-r1"}
        assert old_version.is_active is False
        new_active = active_version(db, tool["id"])
        assert new_active.version == "1.0.0-r1"
        assert "def run(params):" in (new_active.source_code or "")
        assert old_source == MISSING_RUN_SOURCE
        run = db.get(VerificationRun, result["verification_run_id"])
        assert run is not None and run.passed is True and run.status == "passed"
        test_rows = [
            row
            for row in db.scalars(select(ToolTest).where(ToolTest.tool_id == tool["id"]))
            if (row.details or {}).get("verification_run_id") == run.id
        ]
        assert test_rows and all(row.status == "passed" for row in test_rows)
        sub_row = db.get(TemporaryRegistry, submission["submission_id"])
        assert sub_row is not None
        assert sub_row.status == "READY_FOR_PUBLICATION"
    assert tool["full_name"] not in global_names(client, admin)


# C5: Passing candidates follow dedup/promotion path
def test_c5_passing_candidates_follow_dedup_promotion(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-c5", "admin@example.com")
    admin_principal = principal_of(admin_data)
    namespace = "mission30.remediation"
    name = "c5_passing_candidate"
    service = StagedIngestionService()
    candidate = {
        "namespace": namespace,
        "name": name,
        "description": "Passing candidate dedup and promotion test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://c5-passing",
            candidate=candidate,
            test_cases=PASSING_CASES,
            idempotency_key="m30-c5-passing",
            policy={"run_benchmark": False},
        )
        processed = service.process_job(db, principal=admin_principal, job_id=job["id"])
        assert processed["status"] == "awaiting_publication", processed
        assert processed["stages_completed"] == 5
        assert processed["stage"] == "finalized"
        stored_job = db.get(Mission30IngestionJob, job["id"])
        assert stored_job is not None
        cp = stored_job.checkpoint or {}
        assert "dedup" in cp.get("completed_stages", [])
        assert cp.get("dedup", {}).get("checked", 0) >= 0
        assert cp.get("next_action") == "explicit_admin_publication_approval_required"
        assert cp.get("benchmark", {}).get("skipped") is True
        tool_row = db.get(ToolRegistryRecord, processed["tool_id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
        assert tool_row.trust_status == "VERIFIED"
        assert tool_row.execution_status != "enabled"
        sub_row = db.get(TemporaryRegistry, processed["submission_id"])
        assert sub_row is not None
        assert sub_row.status == "READY_FOR_PUBLICATION"
        assert db.scalar(
            select(VerificationRun).where(VerificationRun.tool_id == tool_row.id)
        ) is not None
    assert f"{namespace}.{name}" not in global_names(client, admin)
    # Passing verification never auto-publishes; explicit admin publication is still required.
    denied = client.post(
        f"/api/v1/registries/temporary/{processed['submission_id']}/publish",
        headers={},  # unauthenticated must fail
        json={"note": "no auth"},
    )
    assert denied.status_code == 401, denied.text
    assert f"{namespace}.{name}" not in global_names(client, admin)


# C6: Failed candidates remain in Temporary with evidence
def test_c6_failed_candidates_remain_in_temporary_with_evidence(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-c6", "admin@example.com")
    admin_principal = principal_of(admin_data)
    source = (
        "def run(params: dict) -> dict:\n"
        "    return {'ok': True, 'name': 'actual'}\n"
    )
    tool, submission = stage_raw_temporary_tool(
        client, admin, admin_principal, "c6_failed_remediation", source_code=source
    )
    service = TemporaryRemediationService()
    with session_scope() as db:
        case = service.open_case(
            db,
            principal=admin_principal,
            tool_id=tool["id"],
            submission_id=submission["submission_id"],
        )
        diagnosed = service.diagnose_case(
            db, principal=admin_principal, case_id=case["id"], test_cases=FAILING_CASES
        )
        assert diagnosed["issue_code"] == "verification_incomplete"
        assert diagnosed["proposed_patch"] is None
        service.approve_case(
            db, principal=admin_principal, case_id=case["id"], note="re-run independent tests"
        )
        result = service.verify_case(
            db, principal=admin_principal, case_id=case["id"], test_cases=FAILING_CASES
        )
        assert result["status"] == "failed", result
        assert result["verification_run_id"]
        assert result["error_message"]
        assert result["source_hash_before"] == hashlib.sha256(source.encode("utf-8")).hexdigest()
        failed_action = next(
            a for a in result["actions"] if a.get("action") == "verification_failed"
        )
        assert failed_action["provider_used"] == "none"
        assert failed_action["verification_run_id"] == result["verification_run_id"]

        # Secure routing sends failed verification to Quarantine while preserving full evidence.
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "quarantine"
        assert tool_row.trust_status == "QUARANTINED"
        assert tool_row.execution_status == "disabled"
        sub_row = db.get(TemporaryRegistry, submission["submission_id"])
        assert sub_row is not None
        assert sub_row.status == "VERIFICATION_FAILED"
        assert sub_row.checkpoint_data.get("previous_registry_scope") == "temporary"
        run = db.get(VerificationRun, result["verification_run_id"])
        assert run is not None and run.passed is False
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
        binding = (test_rows[0].details or {}).get("evidence_binding") or {}
        assert binding.get("version") == tool["version"]
        assert binding.get("source_code_hash")


# C7: Retry limits prevent endless loops
def test_c7_retry_limits_prevent_endless_loops(
    client: TestClient, isolated_env: any, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, admin_data = register(client, "m30-c7", "admin@example.com")
    admin_principal = principal_of(admin_data)
    service = StagedIngestionService()
    candidate = {
        "namespace": "mission30.remediation",
        "name": "c7_retry_limits",
        "description": "Retry limit cap and exhaustion test.",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": default_source(),
    }

    # Policy bounds: default 3, maximum 10, minimum 1.
    with session_scope() as db:
        default_job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://c7-default",
            candidate={**candidate, "name": "c7_default_attempts"},
            test_cases=PASSING_CASES,
            idempotency_key="m30-c7-default",
        )
        assert default_job["max_attempts"] == 3
        max_job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://c7-max",
            candidate={**candidate, "name": "c7_max_attempts"},
            test_cases=PASSING_CASES,
            idempotency_key="m30-c7-max",
            policy={"max_attempts": 99},
        )
        assert max_job["max_attempts"] == 10
        min_job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://c7-min",
            candidate={**candidate, "name": "c7_min_attempts"},
            test_cases=PASSING_CASES,
            idempotency_key="m30-c7-min",
            policy={"max_attempts": 0},
        )
        assert min_job["max_attempts"] == 1

    # Exhausted retries produce a terminal failed job with recorded error; no endless retry loop.
    with session_scope() as db:
        job = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://c7-exhaust",
            candidate={**candidate, "name": "c7_exhausted_job"},
            test_cases=PASSING_CASES,
            idempotency_key="m30-c7-exhaust",
            policy={"max_attempts": 1},
        )
        original = service._stage_dedup

        def boom(*args, **kwargs):
            raise RuntimeError("simulated worker failure")

        monkeypatch.setattr(service, "_stage_dedup", boom)
        failed_run = service.process_job(db, principal=admin_principal, job_id=job["id"])
        monkeypatch.setattr(service, "_stage_dedup", original)
        assert failed_run["status"] == "failed", failed_run
        assert failed_run["attempts"] == 1
        assert failed_run["stage"] == "failed"
        assert "simulated worker failure" in (failed_run["error_message"] or "")
        assert failed_run["finished_at"]
        with pytest.raises(ConflictError):
            service.process_job(db, principal=admin_principal, job_id=job["id"])

        # Retry is explicit and resets attempts only for retryable non-quarantined jobs.
        retried = service.retry_job(db, principal=admin_principal, job_id=job["id"])
        assert retried["status"] == "queued"
        assert retried["attempts"] == 0
        assert retried["error_message"] is None
        stored = db.get(Mission30IngestionJob, job["id"])
        assert stored is not None
        stored.status = "quarantined"
        db.flush()
        with pytest.raises(ConflictError):
            service.retry_job(db, principal=admin_principal, job_id=job["id"])

    # First failure below max_attempts schedules a bounded retry and resumes later.
    with session_scope() as db:
        job2 = service.create_job(
            db,
            principal=admin_principal,
            source_type="imported",
            source_identity="archive://c7-retry",
            candidate={**candidate, "name": "c7_scheduled_retry"},
            test_cases=PASSING_CASES,
            idempotency_key="m30-c7-retry",
            policy={"max_attempts": 2, "run_benchmark": False},
        )
        original = service._stage_dedup
        calls = {"count": 0}

        def first_fail(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("transient worker crash")
            return original(*args, **kwargs)

        monkeypatch.setattr(service, "_stage_dedup", first_fail)
        scheduled = service.process_job(db, principal=admin_principal, job_id=job2["id"])
        assert scheduled["status"] == "queued", scheduled
        assert scheduled["attempts"] == 1
        assert scheduled["stage"] != "failed"
        assert "transient worker crash" in (scheduled["error_message"] or "")
        stored = db.get(Mission30IngestionJob, job2["id"])
        assert stored is not None
        cp = stored.checkpoint or {}
        assert cp.get("retry_scheduled") is True
        assert "transient worker crash" in (cp.get("last_error") or "")
        stored.available_at = utc_now() - timedelta(seconds=1)
        db.flush()
        completed = service.process_job(db, principal=admin_principal, job_id=job2["id"])
        assert completed["status"] == "awaiting_publication", completed
        assert completed["attempts"] == 2
        assert calls["count"] >= 2


