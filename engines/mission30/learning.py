"""Verified self-learning with deterministic evaluation, independent approval, and rollback.

Learned changes are versioned per tenant and category. Every candidate is:

1. Proposed as an immutable, validated JSON policy payload (never security,
   authentication, RBAC, permission or sandbox configuration).
2. Evaluated deterministically against explicit evaluation cases and compared
   against the currently active baseline policy for the same category.
3. Independently approved by a different authenticated human admin/operator.
4. Activated explicitly (superseding any prior active version for the category).
5. Reversible: rolling back restores the previous active version.

Configuration alone never proves learning; only passing deterministic evaluation
evidence followed by independent human approval can activate a candidate.
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, SecurityViolationError, ValidationFailureError
from core.intelligence.learning_engine import LearningIntelligenceEngine
from core.types import Principal, UserRole, utc_now
from engines.mission30.common import iso
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from storage.models import (
    EvaluationRun,
    ImprovementProposal,
    Mission30LearningEvaluation,
    Mission30LearningVersion,
)

_CATEGORY_RE = re.compile(r"^[a-z][a-z0-9_]{1,48}$")
_COMMITTEE_ROLES = {UserRole.ADMIN, UserRole.OPERATOR}
_FORBIDDEN_CATEGORIES = {
    "security",
    "security_policy",
    "auth",
    "auth_rules",
    "authentication",
    "authorization",
    "rbac",
    "rbac_override",
    "sandbox",
    "sandbox_disable",
    "permissions",
    "permission_policy",
}
_FORBIDDEN_KEY_TOKENS = {
    "security",
    "auth",
    "authentication",
    "authorization",
    "rbac",
    "sandbox",
    "permission",
    "permissions",
    "role",
    "roles",
    "secret",
    "secrets",
    "credential",
    "credentials",
}
_ALLOWED_TOP_LEVEL_KEYS = {
    "rules",
    "default",
    "description",
    "metadata",
    "thresholds",
    "weights",
}
_EVALUATION_STATUSES = {"evaluated", "evaluation_failed"}
_TERMINAL_STATUSES = {"active", "superseded", "rolled_back"}


def _normalize_tokens(key: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key))
    tokens = {t for t in re.split(r"[^a-zA-Z0-9]+", spaced.lower()) if t}
    return tokens


def _assert_no_forbidden_keys(payload: Any, *, path: str = "$") -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            key_text = str(key)
            tokens = _normalize_tokens(key_text)
            if tokens & _FORBIDDEN_KEY_TOKENS:
                raise SecurityViolationError(
                    "Self-learning cannot alter security, auth, RBAC, permission or sandbox policies "
                    f"(forbidden key at {path}.{key_text})."
                )
            _assert_no_forbidden_keys(value, path=f"{path}.{key_text}")
    elif isinstance(payload, list):
        if len(payload) > 200:
            raise ValidationFailureError(f"Payload list at {path} is limited to 200 items.")
        for idx, item in enumerate(payload):
            _assert_no_forbidden_keys(item, path=f"{path}[{idx}]")


def _validate_rules_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationFailureError("change_payload must be a JSON object.")
    try:
        encoded = json.dumps(payload, sort_keys=True, default=str)
    except (TypeError, ValueError) as exc:
        raise ValidationFailureError("change_payload must be JSON serializable.") from exc
    if len(encoded.encode("utf-8")) > 60_000:
        raise ValidationFailureError("change_payload exceeds the 60KB limit.")
    _assert_no_forbidden_keys(payload)
    unknown = sorted(set(payload) - _ALLOWED_TOP_LEVEL_KEYS)
    if unknown:
        raise ValidationFailureError(
            "change_payload may only contain: " + ", ".join(sorted(_ALLOWED_TOP_LEVEL_KEYS))
        )
    rules = payload.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ValidationFailureError("change_payload.rules must be a non-empty list of deterministic rules.")
    if len(rules) > 100:
        raise ValidationFailureError("change_payload.rules is limited to 100 rules.")
    normalized_rules: list[dict[str, Any]] = []
    for idx, raw in enumerate(rules, start=1):
        if not isinstance(raw, dict):
            raise ValidationFailureError(f"Rule {idx} must be an object with 'when' and 'then'.")
        when = raw.get("when", raw.get("if"))
        then = raw.get("then", raw.get("output"))
        if not isinstance(when, dict) or "then" not in raw and "output" not in raw:
            raise ValidationFailureError(f"Rule {idx} must contain an object 'when' and a 'then' value.")
        if len(when) > 20:
            raise ValidationFailureError(f"Rule {idx} 'when' is limited to 20 conditions.")
        normalized_rules.append({"when": when, "then": then})
    default_present = "default" in payload
    return {
        "rules": normalized_rules,
        "default": payload.get("default") if default_present else None,
        "default_present": default_present,
        "description": str(payload.get("description") or ""),
    }


def _validate_cases(cases: Any) -> list[dict[str, Any]]:
    if not isinstance(cases, list) or not cases:
        raise ValidationFailureError("evaluation_cases must be a non-empty list.")
    if len(cases) > 100:
        raise ValidationFailureError("evaluation_cases is limited to 100 cases.")
    cleaned: list[dict[str, Any]] = []
    for idx, raw in enumerate(cases, start=1):
        if not isinstance(raw, dict):
            raise ValidationFailureError(f"Evaluation case {idx} must be an object.")
        if "input" not in raw or not isinstance(raw["input"], dict):
            raise ValidationFailureError(f"Evaluation case {idx} requires an object 'input'.")
        if "expect" in raw:
            expected = raw["expect"]
        elif "expect_equals" in raw:
            expected = raw["expect_equals"]
        elif "expected" in raw:
            expected = raw["expected"]
        else:
            raise ValidationFailureError(
                f"Evaluation case {idx} requires 'expect' (or 'expect_equals') for deterministic scoring."
            )
        weight_raw = raw.get("weight", 1.0)
        try:
            weight = float(weight_raw)
        except (TypeError, ValueError) as exc:
            raise ValidationFailureError(f"Evaluation case {idx} weight must be numeric.") from exc
        if weight <= 0 or weight > 100:
            raise ValidationFailureError(f"Evaluation case {idx} weight must be between 0 and 100.")
        cleaned.append(
            {
                "id": str(raw.get("id") or f"case_{idx}")[:80],
                "name": str(raw.get("name") or f"Case {idx}")[:160],
                "input": dict(raw["input"]),
                "expect": expected,
                "weight": weight,
            }
        )
    try:
        encoded = json.dumps(cleaned, default=str)
    except (TypeError, ValueError) as exc:
        raise ValidationFailureError("evaluation_cases must be JSON serializable.") from exc
    if len(encoded.encode("utf-8")) > 120_000:
        raise ValidationFailureError("evaluation_cases exceed the 120KB limit.")
    return cleaned


def _resolve_path(data: dict[str, Any], path: str) -> tuple[bool, Any]:
    current: Any = data
    for part in str(path).split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return False, None
    return True, current


def _condition_matches(actual_present: bool, actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict) and set(expected) and set(expected).issubset(
        {"equals", "not_equals", "in", "not_in", "gte", "lte", "gt", "lt", "contains"}
    ):
        for op, operand in expected.items():
            if op == "equals" and (not actual_present or actual != operand):
                return False
            if op == "not_equals" and actual_present and actual == operand:
                return False
            if op == "in":
                if not isinstance(operand, list) or not actual_present or actual not in operand:
                    return False
            if op == "not_in":
                if isinstance(operand, list) and actual_present and actual in operand:
                    return False
            if op in {"gte", "lte", "gt", "lt"}:
                if not actual_present:
                    return False
                try:
                    left = float(actual)
                    right = float(operand)
                except (TypeError, ValueError):
                    return False
                if op == "gte" and not left >= right:
                    return False
                if op == "lte" and not left <= right:
                    return False
                if op == "gt" and not left > right:
                    return False
                if op == "lt" and not left < right:
                    return False
            if op == "contains":
                if not actual_present:
                    return False
                if isinstance(actual, str):
                    if str(operand) not in actual:
                        return False
                elif isinstance(actual, (list, tuple, set)):
                    if operand not in actual:
                        return False
                elif isinstance(actual, dict):
                    if operand not in actual:
                        return False
                else:
                    return False
        return True
    if isinstance(expected, list):
        return actual_present and actual in expected
    if not actual_present:
        return False
    return actual == expected


def _apply_policy(policy: dict[str, Any], case_input: dict[str, Any]) -> Any:
    rules = policy.get("rules") or []
    for rule in rules:
        conditions = rule.get("when") or {}
        if not isinstance(conditions, dict) or not conditions:
            continue
        matched = True
        for field, expected in conditions.items():
            present, actual = _resolve_path(case_input, field)
            if not _condition_matches(present, actual, expected):
                matched = False
                break
        if matched:
            return rule.get("then")
    if policy.get("default_present", True) and "default" in policy:
        return policy.get("default")
    return None


def _evaluate_policy(policy: dict[str, Any], cases: list[dict[str, Any]]) -> dict[str, Any]:
    total_weight = 0.0
    passed_weight = 0.0
    passed_count = 0
    case_results: list[dict[str, Any]] = []
    for case in cases:
        actual = _apply_policy(policy, case["input"])
        passed = actual == case["expect"]
        weight = float(case.get("weight", 1.0))
        total_weight += weight
        if passed:
            passed_weight += weight
            passed_count += 1
        case_results.append(
            {
                "id": case.get("id"),
                "name": case.get("name"),
                "passed": passed,
                "weight": weight,
                "input": case["input"],
                "expected": case["expect"],
                "actual": actual,
            }
        )
    score = round(passed_weight / total_weight, 6) if total_weight > 0 else 0.0
    return {
        "score": score,
        "passed_count": passed_count,
        "total_cases": len(cases),
        "weighted_passed": round(passed_weight, 6),
        "weighted_total": round(total_weight, 6),
        "cases": case_results,
    }


def serialize_evaluation(row: Mission30LearningEvaluation) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "version_id": row.version_id,
        "suite_name": row.suite_name,
        "status": row.status,
        "passed": row.passed,
        "score": row.score,
        "baseline_score": row.baseline_score,
        "improvement": row.improvement,
        "metrics": row.metrics or {},
        "cases": row.cases or [],
        "evaluator_id": row.evaluator_id,
        "details": row.details or {},
        "created_at": iso(row.created_at),
    }


def serialize_version(
    row: Mission30LearningVersion,
    *,
    evaluations: list[Mission30LearningEvaluation] | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "version_number": row.version_number,
        "previous_version_id": row.previous_version_id,
        "category": row.category,
        "title": row.title,
        "proposal_id": row.proposal_id,
        "change_payload": row.change_payload or {},
        "evaluation_cases": row.evaluation_cases or [],
        "baseline_metrics": row.baseline_metrics or {},
        "candidate_metrics": row.candidate_metrics or {},
        "status": row.status,
        "author_id": row.author_id,
        "author_type": row.author_type,
        "evaluator_id": row.evaluator_id,
        "evaluation_run_id": row.evaluation_run_id,
        "approved_by": row.approved_by,
        "activated_by": row.activated_by,
        "activation_reason": row.activation_reason,
        "rollback_reason": row.rollback_reason,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
        "evaluated_at": iso(row.evaluated_at),
        "approved_at": iso(row.approved_at),
        "activated_at": iso(row.activated_at),
        "rolled_back_at": iso(row.rolled_back_at),
    }
    if evaluations is not None:
        data["evaluations"] = [serialize_evaluation(e) for e in evaluations]
    return data


class VerifiedLearningService:
    def __init__(self, learning_engine: LearningIntelligenceEngine | None = None) -> None:
        self.learning_engine = learning_engine or LearningIntelligenceEngine()

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _get_version(
        db: Session, principal: Principal, version_id: str
    ) -> Mission30LearningVersion:
        row = db.get(Mission30LearningVersion, version_id)
        if row is None:
            raise NotFoundError(f"Learning version '{version_id}' not found.")
        require_tenant_match(principal, row.tenant_id)
        return row

    @staticmethod
    def _evaluations_for(
        db: Session, version: Mission30LearningVersion
    ) -> list[Mission30LearningEvaluation]:
        return list(
            db.scalars(
                select(Mission30LearningEvaluation)
                .where(
                    Mission30LearningEvaluation.tenant_id == version.tenant_id,
                    Mission30LearningEvaluation.version_id == version.id,
                )
                .order_by(Mission30LearningEvaluation.created_at.desc())
            )
        )

    @staticmethod
    def _active_for_category(
        db: Session, tenant_id: str, category: str
    ) -> Mission30LearningVersion | None:
        return db.scalar(
            select(Mission30LearningVersion)
            .where(
                Mission30LearningVersion.tenant_id == tenant_id,
                Mission30LearningVersion.category == category,
                Mission30LearningVersion.status == "active",
            )
            .order_by(Mission30LearningVersion.version_number.desc())
            .limit(1)
        )

    @staticmethod
    def _next_version_number(db: Session, tenant_id: str) -> int:
        current = db.scalar(
            select(func.max(Mission30LearningVersion.version_number)).where(
                Mission30LearningVersion.tenant_id == tenant_id
            )
        )
        return int(current or 0) + 1

    @staticmethod
    def _validate_category(category: str) -> str:
        cat = str(category or "").strip().lower()
        if not _CATEGORY_RE.match(cat):
            raise ValidationFailureError(
                "category must match ^[a-z][a-z0-9_]{1,48}$ (lowercase identifier)."
            )
        if cat in _FORBIDDEN_CATEGORIES or (_normalize_tokens(cat) & _FORBIDDEN_KEY_TOKENS):
            raise SecurityViolationError(
                "Self-learning cannot alter security, auth, RBAC, permission or sandbox policies."
            )
        return cat

    # ---------------------------------------------------------------- reads
    def list_versions(
        self,
        db: Session,
        *,
        principal: Principal,
        category: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "improvements:read")
        stmt = select(Mission30LearningVersion).where(
            Mission30LearningVersion.tenant_id == principal.tenant_id
        )
        if category:
            stmt = stmt.where(Mission30LearningVersion.category == category)
        if status:
            stmt = stmt.where(Mission30LearningVersion.status == status)
        rows = list(
            db.scalars(
                stmt.order_by(Mission30LearningVersion.version_number.desc()).limit(
                    max(1, min(limit, 500))
                )
            )
        )
        return [serialize_version(row) for row in rows]

    def get_version(self, db: Session, *, principal: Principal, version_id: str) -> dict[str, Any]:
        require_scope(principal, "improvements:read")
        row = self._get_version(db, principal, version_id)
        return serialize_version(row, evaluations=self._evaluations_for(db, row))

    def list_evaluations(
        self, db: Session, *, principal: Principal, version_id: str
    ) -> list[dict[str, Any]]:
        require_scope(principal, "improvements:read")
        row = self._get_version(db, principal, version_id)
        return [serialize_evaluation(e) for e in self._evaluations_for(db, row)]

    # -------------------------------------------------------------- propose
    def create_version(
        self,
        db: Session,
        *,
        principal: Principal,
        category: str,
        title: str,
        change_payload: dict[str, Any],
        evaluation_cases: list[dict[str, Any]],
        proposal_id: str | None = None,
        description: str = "",
        baseline_metrics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "improvements:propose")
        cat = self._validate_category(category)
        normalized_payload = _validate_rules_payload(change_payload)
        cases = _validate_cases(evaluation_cases)
        clean_title = str(title or "").strip()[:240]
        if not clean_title:
            raise ValidationFailureError("title must not be empty.")
        if proposal_id is not None:
            proposal = db.get(ImprovementProposal, proposal_id)
            if proposal is None:
                raise NotFoundError(f"Improvement proposal '{proposal_id}' not found.")
            require_tenant_match(principal, proposal.tenant_id)
            if proposal.category.lower() in _FORBIDDEN_CATEGORIES:
                raise SecurityViolationError(
                    "Improvement proposal category is forbidden for verified self-learning."
                )
        else:
            proposal = self.learning_engine.create_proposal(
                db,
                principal=principal,
                category=cat,
                title=clean_title,
                evidence_summary=description.strip()
                or "Versioned self-learning candidate awaiting deterministic evaluation.",
                proposed_change=normalized_payload,
                baseline_metrics=baseline_metrics or {},
            )
        active_predecessor = self._active_for_category(db, principal.tenant_id, cat)
        latest_same_category = db.scalar(
            select(Mission30LearningVersion)
            .where(
                Mission30LearningVersion.tenant_id == principal.tenant_id,
                Mission30LearningVersion.category == cat,
            )
            .order_by(Mission30LearningVersion.version_number.desc())
            .limit(1)
        )
        version = Mission30LearningVersion(
            tenant_id=principal.tenant_id,
            version_number=self._next_version_number(db, principal.tenant_id),
            previous_version_id=(
                active_predecessor.id
                if active_predecessor is not None
                else (latest_same_category.id if latest_same_category is not None else None)
            ),
            category=cat,
            title=clean_title,
            proposal_id=proposal.id,
            change_payload=normalized_payload,
            evaluation_cases=cases,
            baseline_metrics=dict(baseline_metrics or {}),
            candidate_metrics={},
            status="draft",
            author_id=principal.actor_id,
            author_type=principal.actor_type,
        )
        db.add(version)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.learning_version_created",
            resource_type="mission30_learning_version",
            resource_id=version.id,
            details={
                "category": cat,
                "version_number": version.version_number,
                "proposal_id": proposal.id,
                "case_count": len(cases),
                "status": "draft",
            },
        )
        return serialize_version(version, evaluations=[])

    def create_version_from_proposal(
        self,
        db: Session,
        *,
        principal: Principal,
        proposal_id: str,
        evaluation_cases: list[dict[str, Any]],
        category: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "improvements:read")
        proposal = db.get(ImprovementProposal, proposal_id)
        if proposal is None:
            raise NotFoundError(f"Improvement proposal '{proposal_id}' not found.")
        require_tenant_match(principal, proposal.tenant_id)
        payload = dict(proposal.proposed_change or {})
        cat = category or proposal.category
        return self.create_version(
            db,
            principal=principal,
            category=cat,
            title=title or proposal.title,
            change_payload=payload,
            evaluation_cases=evaluation_cases,
            proposal_id=proposal.id,
            description=proposal.evidence_summary,
            baseline_metrics=proposal.baseline_metrics or {},
        )

    # ------------------------------------------------------------- evaluate
    def evaluate_version(
        self,
        db: Session,
        *,
        principal: Principal,
        version_id: str,
        min_score: float = 0.8,
        require_improvement: bool = True,
        suite_name: str = "learning_policy_deterministic_evaluation",
    ) -> dict[str, Any]:
        require_scope(principal, "improvements:propose")
        version = self._get_version(db, principal, version_id)
        if version.status in _TERMINAL_STATUSES or version.status == "approved":
            raise ConflictError(
                f"Learning version in status '{version.status}' cannot be re-evaluated; create a new version."
            )
        try:
            threshold = float(min_score)
        except (TypeError, ValueError) as exc:
            raise ValidationFailureError("min_score must be a number between 0 and 1.") from exc
        if threshold < 0.0 or threshold > 1.0:
            raise ValidationFailureError("min_score must be between 0 and 1.")
        candidate_policy = _validate_rules_payload(version.change_payload or {})
        cases = _validate_cases(version.evaluation_cases or [])
        candidate_eval = _evaluate_policy(candidate_policy, cases)

        baseline_version = self._active_for_category(db, version.tenant_id, version.category)
        baseline_payload: dict[str, Any] | None = None
        if baseline_version is not None:
            try:
                baseline_payload = _validate_rules_payload(baseline_version.change_payload or {})
            except (ValidationFailureError, SecurityViolationError):
                baseline_payload = {"rules": [], "default": None, "default_present": True}
        baseline_eval = (
            _evaluate_policy(baseline_payload, cases)
            if baseline_payload is not None
            else {
                "score": 0.0,
                "passed_count": 0,
                "total_cases": len(cases),
                "weighted_passed": 0.0,
                "weighted_total": candidate_eval["weighted_total"],
                "cases": [
                    {
                        "id": c.get("id"),
                        "name": c.get("name"),
                        "passed": False,
                        "weight": float(c.get("weight", 1.0)),
                        "input": c["input"],
                        "expected": c["expect"],
                        "actual": None,
                    }
                    for c in cases
                ],
            }
        )
        candidate_score = float(candidate_eval["score"])
        baseline_score = float(baseline_eval["score"])
        improvement = round(candidate_score - baseline_score, 6)
        baseline_passed_ids = {
            c["id"] for c in baseline_eval["cases"] if c.get("passed")
        }
        regressions = [
            c["id"]
            for c in candidate_eval["cases"]
            if c["id"] in baseline_passed_ids and not c.get("passed")
        ]
        improvement_ok = (not require_improvement) or candidate_score > baseline_score
        passed = bool(candidate_score >= threshold and improvement_ok and not regressions)

        version.evaluator_id = principal.actor_id
        version.evaluated_at = utc_now()
        version.status = "evaluated" if passed else "evaluation_failed"
        version.baseline_metrics = {
            **(version.baseline_metrics or {}),
            "score": baseline_score,
            "passed_count": baseline_eval["passed_count"],
            "total_cases": baseline_eval["total_cases"],
            "baseline_version_id": baseline_version.id if baseline_version is not None else None,
        }
        version.candidate_metrics = {
            "score": candidate_score,
            "passed_count": candidate_eval["passed_count"],
            "total_cases": candidate_eval["total_cases"],
            "improvement": improvement,
            "regressions": regressions,
            "min_score": threshold,
            "require_improvement": require_improvement,
        }

        metrics = {
            "candidate": {
                "score": candidate_score,
                "passed_count": candidate_eval["passed_count"],
                "total_cases": candidate_eval["total_cases"],
            },
            "baseline": {
                "score": baseline_score,
                "passed_count": baseline_eval["passed_count"],
                "total_cases": baseline_eval["total_cases"],
                "version_id": baseline_version.id if baseline_version is not None else None,
            },
            "improvement": improvement,
            "regressions": regressions,
            "min_score": threshold,
            "require_improvement": require_improvement,
            "passed": passed,
        }
        evaluation = Mission30LearningEvaluation(
            tenant_id=version.tenant_id,
            version_id=version.id,
            suite_name=str(suite_name or "learning_policy_deterministic_evaluation")[:120],
            status="passed" if passed else "failed",
            passed=passed,
            score=candidate_score,
            baseline_score=baseline_score,
            improvement=improvement,
            metrics=metrics,
            cases=[
                {
                    "id": c["id"],
                    "name": c["name"],
                    "weight": c["weight"],
                    "passed": c["passed"],
                    "expected": c["expected"],
                    "actual": c["actual"],
                    "baseline_passed": c["id"] in baseline_passed_ids,
                }
                for c in candidate_eval["cases"]
            ],
            evaluator_id=principal.actor_id,
            details={
                "deterministic": True,
                "baseline_version_id": baseline_version.id if baseline_version is not None else None,
                "thresholds": {
                    "min_score": threshold,
                    "require_improvement": require_improvement,
                },
            },
        )
        db.add(evaluation)
        db.flush()
        run = EvaluationRun(
            tenant_id=version.tenant_id,
            target_type="mission30_learning_version",
            target_id=version.id,
            suite_name=evaluation.suite_name,
            status=evaluation.status,
            score=candidate_score,
            metrics={
                "candidate": candidate_eval["score"],
                "baseline": baseline_score,
                "improvement": improvement,
                "passed_count": candidate_eval["passed_count"],
                "total_cases": candidate_eval["total_cases"],
                "regressions": regressions,
            },
            comparison={
                "baseline_version_id": baseline_version.id if baseline_version is not None else None,
                "improvement": improvement,
            },
        )
        db.add(run)
        db.flush()
        evaluation.details = {**evaluation.details, "evaluation_run_id": run.id}
        version.evaluation_run_id = run.id
        if version.proposal_id:
            proposal = db.get(ImprovementProposal, version.proposal_id)
            if proposal is not None and proposal.status == "proposed":
                proposal.candidate_metrics = {
                    **metrics,
                    "evaluation_run_id": run.id,
                }
                proposal.status = "tested"
        db.flush()
        record_audit(
            db,
            tenant_id=version.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.learning_version_evaluated",
            resource_type="mission30_learning_version",
            resource_id=version.id,
            outcome="success" if passed else "failed",
            details={
                "evaluation_id": evaluation.id,
                "evaluation_run_id": run.id,
                "passed": passed,
                "candidate_score": candidate_score,
                "baseline_score": baseline_score,
                "improvement": improvement,
                "regressions": regressions,
                "status": version.status,
            },
        )
        return {
            "version": serialize_version(version, evaluations=self._evaluations_for(db, version)),
            "evaluation": serialize_evaluation(evaluation),
            "evaluation_run_id": run.id,
        }

    # -------------------------------------------------------------- approve
    def approve_version(
        self,
        db: Session,
        *,
        principal: Principal,
        version_id: str,
        note: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "improvements:propose")
        if principal.actor_type != "user":
            raise ConflictError("Only an authenticated human admin/operator may approve a learned policy.")
        version = self._get_version(db, principal, version_id)
        if version.status != "evaluated":
            raise ConflictError(
                f"Learning version in status '{version.status}' requires a passing evaluation before approval."
            )
        if not version.evaluation_run_id:
            raise ConflictError("Learning version has no stored evaluation evidence.")
        latest_eval = db.get(Mission30LearningEvaluation, version.evaluation_run_id)
        if latest_eval is None:
            latest_eval = db.scalar(
                select(Mission30LearningEvaluation)
                .where(
                    Mission30LearningEvaluation.tenant_id == version.tenant_id,
                    Mission30LearningEvaluation.version_id == version.id,
                )
                .order_by(Mission30LearningEvaluation.created_at.desc())
                .limit(1)
            )
        eval_rows = self._evaluations_for(db, version)
        if not eval_rows or not eval_rows[0].passed:
            raise ConflictError("No passing deterministic evaluation evidence exists for this version.")
        if not version.evaluated_at or not version.evaluator_id:
            raise ConflictError("Evaluation evidence is missing evaluator attribution.")
        if version.author_id == principal.actor_id:
            raise ConflictError("Learning version authors cannot approve their own candidate policy.")
        if version.approved_by == version.author_id:
            raise ConflictError("Invalid prior self-approval recorded.")
        _validate_rules_payload(version.change_payload or {})
        version.approved_by = principal.actor_id
        version.approved_at = utc_now()
        version.status = "approved"
        if note.strip():
            version.activation_reason = note.strip()[:2000]
        if version.proposal_id:
            proposal = db.get(ImprovementProposal, version.proposal_id)
            if proposal is not None:
                proposal.approved_by = principal.actor_id
                proposal.status = "approved"
                proposal.candidate_metrics = {
                    **(proposal.candidate_metrics or {}),
                    "approved_by": principal.actor_id,
                    "approval_note": note.strip()[:2000],
                }
        db.flush()
        record_audit(
            db,
            tenant_id=version.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.learning_version_approved",
            resource_type="mission30_learning_version",
            resource_id=version.id,
            details={
                "evaluation_run_id": version.evaluation_run_id,
                "evaluator_id": version.evaluator_id,
                "author_id": version.author_id,
                "approved_by": principal.actor_id,
                "note": note.strip()[:2000],
            },
        )
        return serialize_version(version, evaluations=self._evaluations_for(db, version))

    # ------------------------------------------------------------- activate
    def activate_version(
        self,
        db: Session,
        *,
        principal: Principal,
        version_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "improvements:propose")
        if principal.actor_type != "user":
            raise ConflictError("Only an authenticated human admin/operator may activate a learned policy.")
        version = self._get_version(db, principal, version_id)
        if version.status != "approved":
            raise ConflictError(
                f"Learning version in status '{version.status}' requires independent approval before activation."
            )
        if not version.approved_by or version.approved_by == version.author_id:
            raise ConflictError("Independent approval evidence is required before activation.")
        if version.approved_by == principal.actor_id and version.activated_by == principal.actor_id:
            raise ConflictError("Activation requires an approved candidate.")
        eval_rows = self._evaluations_for(db, version)
        if not eval_rows or not eval_rows[0].passed:
            raise ConflictError("Passing evaluation evidence is required before activation.")
        previous = self._active_for_category(db, version.tenant_id, version.category)
        superseded: list[str] = []
        if previous is not None and previous.id != version.id:
            previous.status = "superseded"
            superseded.append(previous.id)
            version.previous_version_id = previous.id
        version.status = "active"
        version.activated_by = principal.actor_id
        version.activated_at = utc_now()
        version.activation_reason = (reason.strip() or "Independent approval and deterministic evaluation passed.")[:2000]
        version.rolled_back_at = None
        version.rollback_reason = ""
        if version.proposal_id:
            proposal = db.get(ImprovementProposal, version.proposal_id)
            if proposal is not None:
                proposal.status = "rolled_out"
                proposal.candidate_metrics = {
                    **(proposal.candidate_metrics or {}),
                    "activated_by": principal.actor_id,
                    "activated_version_id": version.id,
                }
        db.flush()
        record_audit(
            db,
            tenant_id=version.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.learning_version_activated",
            resource_type="mission30_learning_version",
            resource_id=version.id,
            details={
                "category": version.category,
                "version_number": version.version_number,
                "superseded_version_ids": superseded,
                "approved_by": version.approved_by,
                "evaluation_run_id": version.evaluation_run_id,
                "reason": version.activation_reason,
            },
        )
        return serialize_version(version, evaluations=self._evaluations_for(db, version))

    # ------------------------------------------------------------- rollback
    def rollback_version(
        self,
        db: Session,
        *,
        principal: Principal,
        version_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        require_role(principal, _COMMITTEE_ROLES)
        require_scope(principal, "improvements:propose")
        if principal.actor_type != "user":
            raise ConflictError("Only an authenticated human admin/operator may roll back a learned policy.")
        version = self._get_version(db, principal, version_id)
        if version.status != "active":
            raise ConflictError(
                f"Learning version in status '{version.status}' is not active and cannot be rolled back."
            )
        restored: Mission30LearningVersion | None = None
        if version.previous_version_id:
            candidate = db.get(Mission30LearningVersion, version.previous_version_id)
            if (
                candidate is not None
                and candidate.tenant_id == version.tenant_id
                and candidate.category == version.category
                and candidate.status in {"superseded", "rolled_back", "active"}
            ):
                if candidate.status != "active":
                    candidate.status = "active"
                    candidate.rolled_back_at = None
                    candidate.rollback_reason = ""
                    candidate.activated_at = utc_now()
                    candidate.activated_by = principal.actor_id
                    candidate.activation_reason = (
                        f"Restored by rollback of version {version.version_number} ({version.id})."
                    )
                restored = candidate
        version.status = "rolled_back"
        version.rolled_back_at = utc_now()
        version.rollback_reason = (reason.strip() or "Rolled back by operator.")[:2000]
        if version.proposal_id:
            proposal = db.get(ImprovementProposal, version.proposal_id)
            if proposal is not None:
                proposal.status = "rolled_back"
                proposal.candidate_metrics = {
                    **(proposal.candidate_metrics or {}),
                    "rolled_back_by": principal.actor_id,
                    "rollback_reason": version.rollback_reason,
                }
        db.flush()
        record_audit(
            db,
            tenant_id=version.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.learning_version_rolled_back",
            resource_type="mission30_learning_version",
            resource_id=version.id,
            details={
                "category": version.category,
                "version_number": version.version_number,
                "restored_version_id": restored.id if restored is not None else None,
                "reason": version.rollback_reason,
            },
        )
        return {
            "rolled_back": serialize_version(version, evaluations=self._evaluations_for(db, version)),
            "restored": (
                serialize_version(restored, evaluations=self._evaluations_for(db, restored))
                if restored is not None
                else None
            ),
        }

    # -------------------------------------------------------------- status
    def active_policy(self, db: Session, *, tenant_id: str, category: str) -> dict[str, Any] | None:
        row = self._active_for_category(db, tenant_id, category)
        if row is None:
            return None
        return {
            "version_id": row.id,
            "version_number": row.version_number,
            "category": row.category,
            "change_payload": row.change_payload or {},
            "activated_at": iso(row.activated_at),
            "activated_by": row.activated_by,
        }
