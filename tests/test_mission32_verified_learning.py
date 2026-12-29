"""Mission 32 — real verified-learning lifecycle tests (replaces no existing tests).

Exercises the deterministic evaluation, independent approval, activation,
regression blocking, and rollback paths of VerifiedLearningService with a
real isolated SQLite database.
"""

from __future__ import annotations

import pytest

from core.errors import AuthorizationError, ConflictError
from core.types import AutonomyLevel, Principal, UserRole
from engines.mission30.learning import VerifiedLearningService
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
from storage.database import session_scope


def _principal(tenant_id: str, actor_id: str, role: UserRole = UserRole.ADMIN) -> Principal:
    return Principal(
        actor_id=actor_id,
        actor_type="user",
        tenant_id=tenant_id,
        role=role,
        scopes=["improvements:propose", "improvements:read"],
        autonomy_level=AutonomyLevel.L3,
    )


GOOD_POLICY = {"rules": [{"when": {"x": {"equals": 1}}, "then": "one"}], "default": "other"}
BAD_POLICY = {"rules": [{"when": {"x": {"equals": 1}}, "then": "wrong"}], "default": "other"}
CASES = [{"name": "one_maps_to_one", "input": {"x": 1}, "expect": "one"}]


def test_verified_learning_evaluation_blocks_regression_and_rolls_back(isolated_env):
    service = VerifiedLearningService()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        author = _principal(tenant.id, "learning-author")
        approver = _principal(tenant.id, "learning-approver")

        created = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Map x=1 to one",
            change_payload=GOOD_POLICY,
            evaluation_cases=CASES,
        )
        evaluated = service.evaluate_version(db, principal=author, version_id=created["id"])
        assert evaluated["version"]["status"] == "evaluated"
        assert evaluated["version"]["candidate_metrics"]["score"] == 1.0
        assert evaluated["evaluation"]["status"] == "passed"

        # An author cannot approve their own learned policy.
        with pytest.raises(ConflictError):
            service.approve_version(db, principal=author, version_id=created["id"])

        approved = service.approve_version(
            db, principal=approver, version_id=created["id"], note="independent review"
        )
        assert approved["status"] == "approved"
        active = service.activate_version(db, principal=approver, version_id=created["id"], reason="canary")
        assert active["status"] == "active"

        # A regressing candidate cannot pass evaluation or be approved.
        bad = service.create_version(
            db,
            principal=author,
            category="routing_policy",
            title="Regressing policy",
            change_payload=BAD_POLICY,
            evaluation_cases=CASES,
        )
        failed = service.evaluate_version(db, principal=author, version_id=bad["id"])
        assert failed["version"]["status"] == "evaluation_failed"
        with pytest.raises(ConflictError):
            service.approve_version(db, principal=approver, version_id=bad["id"])

        rolled = service.rollback_version(
            db, principal=approver, version_id=created["id"], reason="rollback test"
        )
        assert rolled["rolled_back"]["status"] == "rolled_back"
        assert service.active_policy(db, tenant_id=tenant.id, category="routing_policy") is None


def test_verified_learning_requires_independent_committee_principal(isolated_env):
    service = VerifiedLearningService()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        author = _principal(tenant.id, "learning-author-2")
        member = _principal(tenant.id, "learning-member", role=UserRole.MEMBER)
        approver = _principal(tenant.id, "learning-approver-2")

        created = service.create_version(
            db,
            principal=author,
            category="tool_selection",
            title="Deterministic candidate",
            change_payload=GOOD_POLICY,
            evaluation_cases=CASES,
        )
        service.evaluate_version(db, principal=author, version_id=created["id"])
        with pytest.raises(AuthorizationError):
            service.approve_version(db, principal=member, version_id=created["id"])
        approved = service.approve_version(db, principal=approver, version_id=created["id"])
        assert approved["status"] == "approved"
