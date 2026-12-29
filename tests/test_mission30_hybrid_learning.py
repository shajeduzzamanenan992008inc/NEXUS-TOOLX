"""Mission 30 Hybrid AI and Learning Tests.

Acceptance test categories E: Hybrid AI and Learning (7 tests).
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.errors import ConflictError
from core.types import (
    AutonomyLevel,
    Principal,
    TemporaryRegistryStatus,
    UserRole,
)
from engines.autonomous.specialists import SPECIALIST_PROFILES, SpecialistExecutor
from engines.mission30.learning import VerifiedLearningService
from engines.mission30.providers import HybridProviderService
from storage.database import session_scope
from storage.models import (
    AuditEvent,
    EvaluationRun,
    Mission30LearningEvaluation,
    Mission30LearningVersion,
    Mission30ProviderUsage,
    ModelProvider,
    TemporaryRegistry,
)
from tests._mission30_test_helpers import (
    make_tool,
    principal_of,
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


GOOD_POLICY = {
    "rules": [{"when": {"x": {"equals": 1}}, "then": "one"}],
    "default": "other",
}
BAD_POLICY = {
    "rules": [{"when": {"x": {"equals": 1}}, "then": "wrong"}],
    "default": "other",
}
CASES = [{"name": "one_maps_to_one", "input": {"x": 1}, "expect": "one"}]


def _committee_principal(tenant_id: str, actor_id: str) -> Principal:
    return Principal(
        actor_id=actor_id,
        actor_type="user",
        tenant_id=tenant_id,
        role=UserRole.ADMIN,
        scopes=["improvements:propose", "improvements:read", "models:read", "models:route"],
        autonomy_level=AutonomyLevel.L3,
    )


# E1: Offline agents work without online providers
def test_e1_offline_agents_work_without_online_providers(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-e1", "admin@example.com")
    admin_principal = principal_of(admin_data)

    executor = SpecialistExecutor()
    chief = executor.run(
        "chief_intelligence",
        {"objective": "triage failed tool without online models", "task_type": "tool_repair"},
    )
    assert chief["status"] == "completed"
    assert chief["role"] == "chief_intelligence"
    assert chief["output"]["plan"]["steps"]
    repair = executor.run(
        "code_repair",
        {
            "repairs": [
                {"path": "tool.py", "root_cause": "missing wrapper", "verified": False, "scoped": True}
            ],
            "regression_tests": ["echo_check"],
        },
    )
    assert repair["status"] == "completed"
    assert repair["output"]["scoped"] is True
    testing = executor.run(
        "functional_testing",
        {"test_results": {"passed": 2, "failed": 0, "blocked": 0, "mock_only": False}},
    )
    assert testing["status"] == "completed"
    assert testing["output"]["verified"] is True
    assert len(SPECIALIST_PROFILES) == 12

    # No live provider credentials exist in the isolated environment.
    summary = client.get("/api/v1/autonomous/summary", headers=admin)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["orchestrator"]["deterministic_specialists_only"] is True
    assert body["orchestrator"]["live_provider_required_for_llm_roles"] is True
    assert body["providers"]["live_available"] == 0
    assert body["specialists"]["count"] == 12

    providers = HybridProviderService()
    with session_scope() as db:
        routed = providers.route(
            db, principal=admin_principal, task_type="offline_safe_work", require_live=False
        )
        assert routed["routed"] is True
        assert routed["provider_type"] == "local_deterministic"
        assert routed["is_real_llm"] is False
        blocked = providers.route(
            db, principal=admin_principal, task_type="llm_only_work", require_live=True
        )
        assert blocked["routed"] is False
        assert blocked["blocked"] is True
        assert blocked["is_real_llm"] is False
        assert blocked["blocked_reason"]


# E2: Provider exhaustion creates resumable checkpoint
def test_e2_provider_exhaustion_creates_resumable_checkpoint(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-e2", "admin@example.com")
    admin_principal = principal_of(admin_data)
    tool = make_tool(client, admin, "e2_provider_checkpoint")
    submission = submit(client, admin, tool["id"])
    sid = submission["submission_id"]

    providers = HybridProviderService()
    with session_scope() as db:
        blocked = providers.route(
            db,
            principal=admin_principal,
            task_type="complex_tool_repair",
            require_live=True,
        )
        assert blocked["routed"] is False
        assert blocked["blocked"] is True
        assert blocked["blocked_reason"] in {
            "no_configured_probed_healthy_provider",
            "no_external_live_provider_available",
            "no_local_live_provider_available",
            "no_policy_allowed_live_provider",
        }, blocked
        usage = db.get(Mission30ProviderUsage, blocked["usage_id"])
        assert usage is not None
        assert usage.status == "blocked"
        assert usage.detail.get("blocked_reason") == blocked["blocked_reason"]
        assert usage.detail.get("planning_only") is True

    paused = client.post(
        f"/api/v1/registries/temporary/{sid}/pause",
        headers=admin,
        json={
            "reason": "Provider quota exhausted; continue when capacity returns",
            "provider_checkpoint": "PENDING_PROVIDER",
            "provider_unavailable": True,
        },
    )
    assert paused.status_code == 200, paused.text
    paused_body = paused.json()
    assert paused_body["status"] == "PROVIDER_UNAVAILABLE"
    assert paused_body["ai_provider_checkpoint"] == "PENDING_PROVIDER"
    assert paused_body["checkpoint_data"].get("previous_registry_scope") == "personal"
    with session_scope() as db:
        row = db.get(TemporaryRegistry, sid)
        assert row is not None
        assert row.status == TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value
        assert row.ai_provider_checkpoint == "PENDING_PROVIDER"
        assert "quota exhausted" in (row.failure_reason or "")

    resumed = client.post(f"/api/v1/registries/temporary/{sid}/resume", headers=admin)
    assert resumed.status_code == 200, resumed.text
    resumed_body = resumed.json()
    assert resumed_body["status"] == "PENDING_VERIFICATION"
    assert resumed_body["failure_reason"] is None
    with session_scope() as db:
        row = db.get(TemporaryRegistry, sid)
        assert row is not None
        assert row.status == "PENDING_VERIFICATION"
        assert row.ai_provider_checkpoint == "PENDING_PROVIDER"


# E3: Provider credentials protected
def test_e3_provider_credentials_protected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "sk-m30-sentinel-secret-never-expose-98765"  # noqa: S105 - test sentinel
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    admin, admin_data = register(client, "m30-e3", "admin@example.com")
    admin_principal = principal_of(admin_data)

    # Provider rows store an environment-variable name only, never the secret value.
    with session_scope() as db:
        rows = list(
            db.scalars(select(ModelProvider).where(ModelProvider.tenant_id == admin_principal.tenant_id))
        )
        assert rows, "default tenant provider inventory should be seeded"
        for row in rows:
            assert row.api_key_env != secret
            assert secret not in (row.base_url or "")
            assert secret not in json.dumps(row.metadata_json or {})
        providers = HybridProviderService()
        inventory = providers.inventory(db, principal=admin_principal)
        rendered = json.dumps(inventory)
        assert secret not in rendered
        for entry in inventory["providers"]:
            assert "api_key" not in entry
            assert secret not in json.dumps(entry)
        # An audited routing decision must not leak credential material either.
        providers.route(db, principal=admin_principal, task_type="credential_leak_check")
        audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == admin_principal.tenant_id,
                    AuditEvent.action == "mission30.provider_routed",
                )
            )
        )
        assert audits
        assert all(secret not in json.dumps(a.details or {}) for a in audits)

    response = client.get("/api/v1/autonomous/providers", headers=admin)
    assert response.status_code == 200, response.text
    assert secret not in response.text
    payload = response.json()
    assert "providers" in payload
    assert secret not in json.dumps(payload)
    for entry in payload["providers"]:
        assert "api_key" not in entry
    models = client.get("/api/v1/models", headers=admin)
    assert models.status_code == 200, models.text
    assert secret not in models.text


# E4: Unverified traces cannot enter trusted dataset
def test_e4_unverified_traces_cannot_enter_trusted_dataset(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-e4", "admin@example.com")
    tenant_id = principal_of(admin_data).tenant_id
    author = _committee_principal(tenant_id, "m30-e4-author")
    approver = _committee_principal(tenant_id, "m30-e4-approver")
    service = VerifiedLearningService()
    with session_scope() as db:
        created = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Unverified failing candidate",
            change_payload=BAD_POLICY,
            evaluation_cases=CASES,
        )
        evaluated = service.evaluate_version(db, principal=author, version_id=created["id"])
        assert evaluated["version"]["status"] == "evaluation_failed"
        assert evaluated["evaluation"]["status"] == "failed"
        assert evaluated["evaluation"]["passed"] is False
        assert evaluated["version"]["candidate_metrics"]["score"] == 0.0
        # Failed evaluation is recorded as untrusted evidence only, never as an active policy.
        with pytest.raises(ConflictError):
            service.approve_version(db, principal=approver, version_id=created["id"])
        with pytest.raises(ConflictError):
            service.activate_version(db, principal=approver, version_id=created["id"])
        assert service.active_policy(db, tenant_id=tenant_id, category="routing_policy") is None
        row = db.get(Mission30LearningVersion, created["id"])
        assert row is not None
        assert row.status == "evaluation_failed"
        assert row.approved_by is None
        assert row.activated_by is None
        evaluations = list(
            db.scalars(
                select(Mission30LearningEvaluation).where(
                    Mission30LearningEvaluation.version_id == created["id"]
                )
            )
        )
        assert len(evaluations) == 1
        assert evaluations[0].passed is False and evaluations[0].status == "failed"
        run = db.get(EvaluationRun, evaluated["evaluation_run_id"])
        assert run is not None and run.status == "failed"
        active = list(
            db.scalars(
                select(Mission30LearningVersion).where(
                    Mission30LearningVersion.tenant_id == tenant_id,
                    Mission30LearningVersion.category == "routing_policy",
                    Mission30LearningVersion.status == "active",
                )
            )
        )
        assert active == []


# E5: Verified traces are redacted/provenance-aware
def test_e5_verified_traces_redacted_provenance_aware(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-e5", "admin@example.com")
    tenant_id = principal_of(admin_data).tenant_id
    author = _committee_principal(tenant_id, "m30-e5-author")
    approver = _committee_principal(tenant_id, "m30-e5-approver")
    secret = "M30_TRACE_SECRET_SENTINEL_42"  # noqa: S105 - test sentinel
    cases = [
        {
            "name": "sensitive_input_case",
            "input": {"x": 1, "api_key": secret, "prompt": f"secret {secret}"},
            "expect": "one",
        }
    ]
    service = VerifiedLearningService()
    with session_scope() as db:
        created = service.create_version(
            db,
            principal=author,
            category="tool_selection",
            title="Redacted verified trace",
            change_payload=GOOD_POLICY,
            evaluation_cases=cases,
        )
        evaluated = service.evaluate_version(db, principal=author, version_id=created["id"])
        version = evaluated["version"]
        assert version["status"] == "evaluated"
        assert version["author_id"] == author.actor_id
        assert version["evaluator_id"] == author.actor_id
        assert version["evaluation_run_id"] == evaluated["evaluation_run_id"]
        assert version["approved_by"] is None

        evaluation = db.get(Mission30LearningEvaluation, evaluated["evaluation"]["id"])
        assert evaluation is not None
        assert evaluation.evaluator_id == author.actor_id
        assert evaluation.status == "passed"
        serialized_cases = json.dumps(evaluation.cases or [])
        serialized_metrics = json.dumps(evaluation.metrics or {})
        assert secret not in serialized_cases
        assert secret not in serialized_metrics
        # Raw input prompts/credentials are not persisted in evaluation trace cases.
        for case in evaluation.cases or []:
            assert "input" not in case
            assert set(case) == {
                "id",
                "name",
                "weight",
                "passed",
                "expected",
                "actual",
                "baseline_passed",
            }
        run = db.get(EvaluationRun, evaluated["evaluation_run_id"])
        assert run is not None
        assert secret not in json.dumps(run.metrics or {})
        assert secret not in json.dumps(run.comparison or {})
        audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "mission30.learning_version_evaluated",
                    AuditEvent.resource_id == created["id"],
                )
            )
        )
        assert audits
        assert all(secret not in json.dumps(a.details or {}) for a in audits)

        approved = service.approve_version(
            db, principal=approver, version_id=created["id"], note="independent review"
        )
        assert approved["approved_by"] == approver.actor_id
        assert approved["evaluator_id"] == author.actor_id
        assert approved["author_id"] == author.actor_id


# E6: Model evaluation blocks regressions
def test_e6_model_evaluation_blocks_regressions(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-e6", "admin@example.com")
    tenant_id = principal_of(admin_data).tenant_id
    author = _committee_principal(tenant_id, "m30-e6-author")
    approver = _committee_principal(tenant_id, "m30-e6-approver")
    service = VerifiedLearningService()
    with session_scope() as db:
        baseline = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Working policy baseline",
            change_payload=GOOD_POLICY,
            evaluation_cases=CASES,
        )
        evaluated_base = service.evaluate_version(db, principal=author, version_id=baseline["id"])
        assert evaluated_base["version"]["status"] == "evaluated"
        service.approve_version(db, principal=approver, version_id=baseline["id"])
        service.activate_version(
            db, principal=approver, version_id=baseline["id"], reason="baseline activation"
        )
        active_before = service.active_policy(db, tenant_id=tenant_id, category="routing_policy")
        assert active_before is not None and active_before["version_id"] == baseline["id"]

        candidate = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Regressing candidate",
            change_payload=BAD_POLICY,
            evaluation_cases=CASES,
        )
        failed = service.evaluate_version(db, principal=author, version_id=candidate["id"])
        assert failed["version"]["status"] == "evaluation_failed"
        metrics = failed["version"]["candidate_metrics"]
        assert metrics["score"] < 1.0
        assert metrics["regressions"] == ["case_1"]
        assert failed["evaluation"]["passed"] is False
        with pytest.raises(ConflictError):
            service.approve_version(db, principal=approver, version_id=candidate["id"])
        with pytest.raises(ConflictError):
            service.activate_version(db, principal=approver, version_id=candidate["id"])
        row = db.get(Mission30LearningVersion, candidate["id"])
        assert row is not None
        assert row.status == "evaluation_failed"
        assert row.approved_by is None
        active_after = service.active_policy(db, tenant_id=tenant_id, category="routing_policy")
        assert active_after is not None and active_after["version_id"] == baseline["id"]


# E7: Model rollback works
def test_e7_model_rollback_works(client: TestClient, isolated_env: any) -> None:
    admin, admin_data = register(client, "m30-e7", "admin@example.com")
    tenant_id = principal_of(admin_data).tenant_id
    author = _committee_principal(tenant_id, "m30-e7-author")
    approver = _committee_principal(tenant_id, "m30-e7-approver")
    service = VerifiedLearningService()
    with session_scope() as db:
        v1 = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Rollback baseline",
            change_payload=GOOD_POLICY,
            evaluation_cases=CASES,
        )
        service.evaluate_version(db, principal=author, version_id=v1["id"])
        service.approve_version(db, principal=approver, version_id=v1["id"])
        active_v1 = service.activate_version(
            db, principal=approver, version_id=v1["id"], reason="v1 active"
        )
        assert active_v1["status"] == "active"

        v2 = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Rollback successor",
            change_payload={
                "rules": [
                    {"when": {"x": {"equals": 1}}, "then": "one"},
                    {"when": {"x": {"equals": 2}}, "then": "two"},
                ],
                "default": "other",
            },
            evaluation_cases=CASES,
        )
        evaluated_v2 = service.evaluate_version(
            db,
            principal=author,
            version_id=v2["id"],
            require_improvement=False,
        )
        assert evaluated_v2["version"]["status"] == "evaluated"
        service.approve_version(db, principal=approver, version_id=v2["id"])
        active_v2 = service.activate_version(
            db, principal=approver, version_id=v2["id"], reason="v2 activation"
        )
        assert active_v2["status"] == "active"
        assert active_v2["previous_version_id"] == v1["id"]
        v1_row = db.get(Mission30LearningVersion, v1["id"])
        assert v1_row is not None and v1_row.status == "superseded"
        assert service.active_policy(db, tenant_id=tenant_id, category="routing_policy")["version_id"] == v2["id"]

        rolled = service.rollback_version(
            db, principal=approver, version_id=v2["id"], reason="regression detected after canary"
        )
        assert rolled["rolled_back"]["status"] == "rolled_back"
        assert rolled["rolled_back"]["rollback_reason"] == "regression detected after canary"
        assert rolled["restored"] is not None
        assert rolled["restored"]["id"] == v1["id"]
        assert rolled["restored"]["status"] == "active"
        current = service.active_policy(db, tenant_id=tenant_id, category="routing_policy")
        assert current is not None
        assert current["version_id"] == v1["id"]
        assert current["change_payload"]["rules"] == GOOD_POLICY["rules"]
        assert current["change_payload"]["default"] == GOOD_POLICY["default"]
        rollback_audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "mission30.learning_version_rolled_back",
                    AuditEvent.resource_id == v2["id"],
                )
            )
        )
        assert len(rollback_audits) == 1


