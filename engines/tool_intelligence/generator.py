"""Autonomous tool generation with search-first reuse, retries and delegation fallback."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError, ValidationFailureError
from core.types import TOOL_CATEGORIES, Principal, ToolSource
from engines.tool_intelligence.capability import CapabilityDetector
from engines.tool_intelligence.common import canonical_capability, iso, sha256_text, slug_identifier
from engines.tool_intelligence.events import event_bus
from engines.tool_intelligence.templates import build_template_plan, get_template, rank_templates
from engines.tool_intelligence.verification import CandidateVerifier, serialize_verification
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.sandbox.static_analyzer import ALLOWED_IMPORTS
from storage.models import GenerationAttempt, GenerationTask, ToolRegistryRecord

logger = logging.getLogger("tool_intelligence.generator")


def serialize_task(task: GenerationTask, *, attempts: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": task.id,
        "tenant_id": task.tenant_id,
        "project_id": task.project_id,
        "requested_by": task.requested_by,
        "capability": task.capability,
        "objective": task.objective,
        "category": task.category,
        "namespace": task.namespace,
        "tool_name": task.tool_name,
        "canonical_id": (task.spec or {}).get("canonical_id") or "",
        "spec": task.spec or {},
        "input_schema": task.input_schema or {},
        "output_schema": task.output_schema or {},
        "policy": task.policy or {},
        "status": task.status,
        "attempts_count": task.attempts_count,
        "max_attempts": task.max_attempts,
        "delegation_id": task.delegation_id,
        "result_tool_id": task.result_tool_id,
        "result": task.result or {},
        "error_message": task.error_message,
        "created_at": iso(task.created_at),
        "updated_at": iso(task.updated_at),
    }
    if attempts is not None:
        data["attempts"] = attempts
    return data


def serialize_attempt(attempt: GenerationAttempt) -> dict[str, Any]:
    return {
        "id": attempt.id,
        "task_id": attempt.task_id,
        "attempt_number": attempt.attempt_number,
        "strategy": attempt.strategy,
        "prompt": attempt.prompt,
        "decisions": attempt.decisions or {},
        "source_code": attempt.source_code,
        "code_hash": attempt.code_hash,
        "manifest": attempt.manifest or {},
        "test_cases": attempt.test_cases or [],
        "unit_tests": attempt.unit_tests or [],
        "validation": attempt.validation or {},
        "status": attempt.status,
        "failure_reason": attempt.failure_reason,
        "duration_ms": attempt.duration_ms,
        "created_at": iso(attempt.created_at),
    }


class ToolGenerator:
    """Deterministic local tool generation pipeline with optional delegation."""

    def __init__(self) -> None:
        self.detector = CapabilityDetector()
        self.verifier = CandidateVerifier()

    def create_task(
        self,
        db: Session,
        *,
        principal: Principal,
        capability: str,
        objective: str = "",
        category: str = "",
        namespace: str = "",
        tool_name: str = "",
        spec: dict[str, Any] | None = None,
        test_cases: list[dict[str, Any]] | None = None,
        max_attempts: int | None = None,
        project_id: str | None = None,
        run_now: bool = True,
    ) -> GenerationTask:
        require_scope(principal, "tools:create")
        settings = get_settings()
        capability = (capability or "").strip()
        if len(capability) < 2:
            raise ValidationFailureError("capability is required (min 2 characters).")
        objective = (objective or capability).strip()[:4000]
        spec = dict(spec or {})
        if test_cases is not None:
            spec["test_cases"] = test_cases
        category = (category or str(spec.get("category") or "")).strip()
        if category and category not in TOOL_CATEGORIES:
            raise ValidationFailureError(f"Unknown category '{category}'.")
        canonical_id = str(spec.get("canonical_id") or f"capability.{canonical_capability(capability)}")[:320]
        spec["canonical_id"] = canonical_id
        namespace = (namespace or str(spec.get("namespace") or "generated")).strip()
        tool_name = (tool_name or str(spec.get("tool_name") or slug_identifier(canonical_capability(capability)))).strip()
        if not tool_name:
            tool_name = "generated_tool"
        effective_max = int(max_attempts or spec.get("max_attempts") or settings.tool_generation_max_attempts)
        effective_max = max(1, min(effective_max, 10))
        spec.setdefault("auto_delegate", bool(settings.tool_generation_auto_delegate))

        task = GenerationTask(
            tenant_id=principal.tenant_id,
            project_id=project_id or principal.project_id,
            requested_by=principal.actor_id,
            capability=capability[:200],
            objective=objective,
            category=category or "custom_ai_tools",
            namespace=namespace[:160],
            tool_name=tool_name[:160],
            spec=spec,
            input_schema=dict(spec.get("input_schema") or {}),
            output_schema=dict(spec.get("output_schema") or {}),
            policy={
                "auto_delegate": bool(spec.get("auto_delegate", settings.tool_generation_auto_delegate)),
                "auto_activate": False,
                "explicit_activation_required": True,
                "register_only_after_independent_verification": True,
                "require_approval_for_high_risk": bool(settings.tool_require_approval_for_high_risk),
            },
            status="requested",
            attempts_count=0,
            max_attempts=effective_max,
        )
        db.add(task)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.generation_requested",
            resource_type="generation_task",
            resource_id=task.id,
            details={"capability": task.capability, "canonical_id": canonical_id, "max_attempts": effective_max},
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="generation.requested",
            aggregate_type="generation_task",
            aggregate_id=task.id,
            idempotency_key=f"generation:{task.id}:requested",
            payload={"task_id": task.id, "capability": task.capability, "canonical_id": canonical_id},
        )
        db.flush()
        if run_now:
            self.run_task(db, principal=principal, task=task)
        return task

    def run_task(self, db: Session, *, principal: Principal, task: GenerationTask) -> GenerationTask:
        require_scope(principal, "tools:create")
        require_tenant_match(principal, task.tenant_id)
        if task.status in {"completed", "reused", "needs_verification"}:
            return task
        if task.status == "delegated" and task.delegation_id:
            return task

        settings = get_settings()
        task.status = "running"
        task.error_message = None
        db.flush()
        spec = dict(task.spec or {})
        category_hint = task.category if task.category != "custom_ai_tools" else None
        detection = self.detector.detect(
            db,
            principal=principal,
            capability=task.capability,
            objective=task.objective,
            category=category_hint,
        )
        base_result: dict[str, Any] = {"capability_detection": detection, "search_first": True}

        if not spec.get("force_new", False):
            if detection["decision"] == "reuse":
                task.status = "reused"
                recommended_tool = (detection["verified_matches"] or [None])[0]
                task.result_tool_id = (recommended_tool or {}).get("tool_id")
                task.result = {
                    **base_result,
                    "decision": "reuse",
                    "reuse_recommended": True,
                    "recommended_tool": recommended_tool,
                }
                db.flush()
                event_bus.publish(
                    db,
                    tenant_id=principal.tenant_id,
                    event_type="generation.reused_existing",
                    aggregate_type="generation_task",
                    aggregate_id=task.id,
                    idempotency_key=f"generation:{task.id}:reused",
                    payload={"task_id": task.id, "decision": "reuse"},
                )
                return task
            if detection["decision"] == "verify_existing":
                task.status = "needs_verification"
                task.result = {
                    **base_result,
                    "decision": "verify_existing",
                    "reuse_recommended": False,
                    "existing_matches": detection["unverified_matches"],
                }
                db.flush()
                return task

        plans = self._candidate_plans(db, task, spec)
        last_error = ""
        best_tests: list[dict[str, Any]] = list(spec.get("test_cases") or [])
        attempt_index = 0
        while task.attempts_count < task.max_attempts:
            attempt_no = task.attempts_count + 1
            plan = plans[attempt_index] if attempt_index < len(plans) else None
            attempt_index += 1
            if plan is None:
                break
            if plan.get("unavailable_reason"):
                t0 = time.perf_counter()
                reason = str(plan["unavailable_reason"])
                attempt = GenerationAttempt(
                    tenant_id=principal.tenant_id,
                    task_id=task.id,
                    attempt_number=attempt_no,
                    strategy="no_template_match",
                    prompt=self._prompt(task),
                    decisions={"search_first_decision": detection["decision"], **plan.get("decisions", {})},
                    source_code=None,
                    code_hash="",
                    manifest={},
                    test_cases=spec.get("test_cases") or [],
                    unit_tests=[],
                    validation={"passed": False, "reason": reason},
                    status="failed",
                    failure_reason=reason,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )
                db.add(attempt)
                task.attempts_count = attempt_no
                last_error = reason
                db.flush()
                break

            t0 = time.perf_counter()
            candidate = self._build_candidate(db, task, spec, plan, attempt_no)
            tests = spec.get("test_cases") or plan.get("test_cases") or []
            if tests:
                best_tests = tests
            prompt = self._prompt(task)
            verification = None
            verification_error = ""
            try:
                verification = self.verifier.verify_candidate(
                    db,
                    principal=principal,
                    candidate=candidate,
                    test_cases=tests,
                    subject_type="generation_candidate",
                    subject_id=task.id,
                    task_id=task.id,
                    suite_name=f"generated_{plan['template']}",
                    register=False,
                )
            except Exception as exc:  # noqa: BLE001 - persisted as a failed attempt
                verification_error = f"{type(exc).__name__}: {exc}"[:1000]

            passed = bool(verification is not None and verification.passed)
            failure_reason = verification_error
            if verification is not None and not passed:
                failure_reason = "; ".join((verification.report or {}).get("failure_reasons", [])[:4]) or f"Verification {verification.status}."
            decisions = {
                **plan.get("decisions", {}),
                "strategy": plan.get("strategy", "spec_template"),
                "template": plan.get("template", "user_supplied"),
                "search_first_decision": detection["decision"],
                "canonical_id": candidate.get("canonical_id"),
                "source_kind": plan.get("source_kind", "template"),
            }
            validation = {
                "verification_run_id": verification.id if verification else None,
                "verification": serialize_verification(verification) if verification else None,
                "passed": passed,
                "risk_level": verification.risk_level if verification else "unknown",
                "approval_required": verification.approval_required if verification else True,
                "score": verification.score if verification else 0.0,
                "failure_reasons": (verification.report or {}).get("failure_reasons", []) if verification else [verification_error],
            }
            attempt = GenerationAttempt(
                tenant_id=principal.tenant_id,
                task_id=task.id,
                attempt_number=attempt_no,
                strategy=str(plan.get("strategy") or "spec_template")[:64],
                prompt=prompt,
                decisions=decisions,
                source_code=candidate.get("source_code"),
                code_hash=sha256_text(candidate.get("source_code") or ""),
                manifest={
                    "namespace": candidate.get("namespace"),
                    "name": candidate.get("name"),
                    "canonical_id": candidate.get("canonical_id"),
                    "version": candidate.get("version"),
                    "category": candidate.get("category"),
                    "input_schema": candidate.get("input_schema"),
                    "output_schema": candidate.get("output_schema"),
                },
                test_cases=tests,
                unit_tests=plan.get("unit_tests") or tests,
                validation=validation,
                status="passed" if passed else "failed",
                failure_reason="" if passed else failure_reason[:2000],
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )
            db.add(attempt)
            task.attempts_count = attempt_no

            if passed and verification is not None:
                source = self._plan_source(plan)
                try:
                    tool = self.verifier.register_verified_candidate(
                        db,
                        principal=principal,
                        candidate=candidate,
                        manifest={
                            "namespace": candidate["namespace"],
                            "name": candidate["name"],
                            "description": candidate["description"],
                            "category": candidate["category"],
                            "version": candidate["version"],
                            "input_schema": candidate["input_schema"],
                            "output_schema": candidate["output_schema"],
                            "source_code": candidate["source_code"],
                            "dependencies": [],
                            "permissions": candidate["permissions"],
                            "license_spdx": candidate["license_spdx"],
                            "canonical_id": candidate["canonical_id"],
                            "tags": candidate["tags"],
                        },
                        verification=verification,
                        source=source,
                        suite_name=f"generated_{plan['template']}",
                        test_cases=tests,
                    )
                except Exception as exc:  # noqa: BLE001
                    last_error = f"Registration failed: {type(exc).__name__}: {exc}"[:1000]
                    attempt.status = "failed"
                    attempt.failure_reason = last_error
                    attempt.validation = {**validation, "registration_error": last_error}
                    db.flush()
                    continue
                attempt.validation = {**validation, "tool_id": tool.id, "registered": True}
                task.status = "completed"
                task.result_tool_id = tool.id
                task.result = {
                    **base_result,
                    "decision": "generated",
                    "template": plan.get("template"),
                    "attempt": attempt_no,
                    "tool_id": tool.id,
                    "canonical_id": tool.canonical_id,
                    "verification_run_id": verification.id,
                    "trust_status": tool.trust_status,
                    "execution_status": tool.execution_status,
                    "lifecycle_status": tool.lifecycle_status,
                    "activation_required": True,
                    "auto_activated": False,
                }
                task.error_message = None
                record_audit(
                    db,
                    tenant_id=principal.tenant_id,
                    actor_id=principal.actor_id,
                    actor_type=principal.actor_type,
                    action="tool_intelligence.generation_completed",
                    resource_type="generation_task",
                    resource_id=task.id,
                    details={
                        "tool_id": tool.id,
                        "canonical_id": tool.canonical_id,
                        "verification_run_id": verification.id,
                        "attempts": attempt_no,
                        "template": plan.get("template"),
                    },
                )
                event_bus.publish(
                    db,
                    tenant_id=principal.tenant_id,
                    event_type="generation.completed",
                    aggregate_type="generation_task",
                    aggregate_id=task.id,
                    idempotency_key=f"generation:{task.id}:completed",
                    payload={
                        "task_id": task.id,
                        "tool_id": tool.id,
                        "canonical_id": tool.canonical_id,
                        "verification_run_id": verification.id,
                    },
                )
                db.flush()
                return task

            last_error = failure_reason or "Generation attempt failed."
            db.flush()
            # Avoid pointless repeated attempts when no code plan remains.
            if attempt_index >= len(plans):
                break

        # Exhausted local deterministic attempts — optionally delegate to an AI agent.
        auto_delegate = bool(spec.get("auto_delegate", settings.tool_generation_auto_delegate)) and not spec.get("no_delegate", False)
        if auto_delegate:
            from engines.tool_intelligence.delegation import AgentDelegationService

            delegation_service = AgentDelegationService()
            category = task.category if task.category in TOOL_CATEGORIES else "custom_ai_tools"
            delegation = delegation_service.create_delegation(
                db,
                principal=principal,
                capability=task.capability,
                objective=task.objective,
                category=category,
                task_id=task.id,
                test_cases=best_tests or spec.get("test_cases") or [],
                namespace=task.namespace,
                tool_name=task.tool_name,
                canonical_id=(task.spec or {}).get("canonical_id") or "",
                version=str(spec.get("version") or ""),
                max_attempts=3,
            )
            db.add(
                GenerationAttempt(
                    tenant_id=principal.tenant_id,
                    task_id=task.id,
                    attempt_number=task.attempts_count + 1,
                    strategy="delegate_to_agent",
                    prompt=self._prompt(task),
                    decisions={
                        "protocol": "NEXUS_TOOL_DELEGATION_V1",
                        "delegation_id": delegation.id,
                        "search_first_decision": detection["decision"],
                        "last_local_error": last_error,
                    },
                    source_code=None,
                    code_hash="",
                    manifest={},
                    test_cases=best_tests or spec.get("test_cases") or [],
                    unit_tests=[],
                    validation={"passed": False, "delegated": True, "delegation_id": delegation.id, "reason": last_error},
                    status="delegated",
                    failure_reason=last_error[:2000],
                    duration_ms=0.0,
                )
            )
            task.delegation_id = delegation.id
            task.status = "delegated"
            task.result = {
                **base_result,
                "decision": "delegated",
                "delegation_id": delegation.id,
                "protocol": delegation.protocol,
                "request": delegation.request_payload,
                "note": "Agent submissions are independently verified and never auto-activated.",
            }
            task.error_message = last_error[:2000] if last_error else None
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.generation_delegated",
                resource_type="generation_task",
                resource_id=task.id,
                details={"delegation_id": delegation.id, "reason": last_error[:500]},
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="generation.delegated",
                aggregate_type="generation_task",
                aggregate_id=task.id,
                idempotency_key=f"generation:{task.id}:delegated:{delegation.id}",
                payload={"task_id": task.id, "delegation_id": delegation.id, "protocol": delegation.protocol},
            )
            db.flush()
            return task

        task.status = "failed"
        task.error_message = last_error or "Generation failed after all attempts."
        task.result = {**base_result, "decision": "failed", "failure_reasons": [task.error_message]}
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.generation_failed",
            resource_type="generation_task",
            resource_id=task.id,
            outcome="failed",
            details={"attempts": task.attempts_count, "error": task.error_message[:500]},
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="generation.failed",
            aggregate_type="generation_task",
            aggregate_id=task.id,
            idempotency_key=f"generation:{task.id}:failed:{task.attempts_count}",
            payload={"task_id": task.id, "error": task.error_message[:300]},
        )
        db.flush()
        return task

    def retry_task(self, db: Session, *, principal: Principal, task_id: str) -> GenerationTask:
        require_scope(principal, "tools:create")
        task = self.get_task(db, principal=principal, task_id=task_id)
        if task.status in {"completed", "delegated"}:
            raise ValidationFailureError(f"Task in status '{task.status}' cannot be retried.")
        settings = get_settings()
        task.max_attempts = int(task.attempts_count) + max(1, int(settings.tool_generation_max_attempts))
        task.status = "requested"
        task.error_message = None
        db.flush()
        return self.run_task(db, principal=principal, task=task)

    def get_task(self, db: Session, *, principal: Principal, task_id: str) -> GenerationTask:
        task = db.get(GenerationTask, task_id)
        if task is None:
            raise NotFoundError(f"Generation task '{task_id}' not found.")
        require_tenant_match(principal, task.tenant_id)
        return task

    def list_attempts(self, db: Session, *, principal: Principal, task_id: str) -> list[dict[str, Any]]:
        self.get_task(db, principal=principal, task_id=task_id)
        rows = db.scalars(
            select(GenerationAttempt)
            .where(GenerationAttempt.task_id == task_id, GenerationAttempt.tenant_id == principal.tenant_id)
            .order_by(GenerationAttempt.attempt_number.asc(), GenerationAttempt.created_at.asc())
        )
        return [serialize_attempt(row) for row in rows]

    def list_tasks(self, db: Session, *, principal: Principal, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(GenerationTask).where(GenerationTask.tenant_id == principal.tenant_id)
        if status:
            stmt = stmt.where(GenerationTask.status == status)
        rows = list(db.scalars(stmt.order_by(GenerationTask.created_at.desc()).limit(max(1, min(limit, 200)))))
        result = []
        for task in rows:
            attempts = list(
                db.scalars(
                    select(GenerationAttempt)
                    .where(GenerationAttempt.task_id == task.id)
                    .order_by(GenerationAttempt.attempt_number.asc())
                )
            )
            result.append(serialize_task(task, attempts=[serialize_attempt(a) for a in attempts]))
        return result

    # --------------------------------------------------------------- internals
    def _candidate_plans(self, db: Session, task: GenerationTask, spec: dict[str, Any]) -> list[dict[str, Any]]:
        if isinstance(spec.get("source_code"), str) and spec.get("source_code").strip():
            category = task.category if task.category in TOOL_CATEGORIES else "custom_ai_tools"
            return [
                {
                    "template": "user_supplied",
                    "strategy": "user_source",
                    "source_kind": "user",
                    "variant": 1,
                    "description": str(spec.get("description") or task.objective or task.capability)[:2000],
                    "category": category,
                    "source_code": spec["source_code"],
                    "input_schema": spec.get("input_schema") or {"type": "object", "properties": {}, "additionalProperties": True},
                    "output_schema": spec.get("output_schema") or {"type": "object"},
                    "test_cases": spec.get("test_cases") or [],
                    "unit_tests": spec.get("test_cases") or [],
                    "tags": spec.get("tags") or ["generated"],
                    "source_type": str(spec.get("source_type") or "imported"),
                    "decisions": {"source_kind": "user", "template": "user_supplied"},
                }
            ]
        if spec.get("template"):
            template = get_template(str(spec["template"]))
            if template is None:
                unavailable = [
                    {
                        "template": str(spec["template"]),
                        "strategy": "spec_template",
                        "unavailable_reason": f"Unknown deterministic template '{spec['template']}'.",
                        "decisions": {"requested_template": str(spec["template"])},
                    }
                ]
                provider_plan = self._provider_plan(task, spec)
                return ([provider_plan] if provider_plan else []) + unavailable
            category = task.category if task.category in TOOL_CATEGORIES else None
            return [
                build_template_plan(
                    template,
                    capability=task.capability,
                    objective=task.objective,
                    category=category,
                    variant=variant,
                )
                for variant in range(1, task.max_attempts + 1)
            ]

        category = task.category if task.category in TOOL_CATEGORIES else None
        ranked = rank_templates(task.capability, task.objective, category)
        requested_provider = bool(spec.get("use_provider"))
        provider_plan: dict[str, Any] | None = None
        if requested_provider or not ranked:
            provider_plan = self._provider_plan(task, spec)
        if not ranked:
            plans: list[dict[str, Any]] = []
            if provider_plan:
                plans.append(provider_plan)
            plans.append(
                {
                    "template": None,
                    "strategy": "spec_template",
                    "source_kind": "provider" if provider_plan else "none",
                    "unavailable_reason": (
                        "Provider-backed generation failed verification or is unavailable; delegation required."
                        if provider_plan
                        else "No deterministic template matched the capability and no LLM provider key is configured; delegation required."
                    ),
                    "decisions": {
                        "capability": task.capability,
                        "provider_configured": bool(
                            get_settings().openai_api_key
                            or get_settings().anthropic_api_key
                            or get_settings().gemini_api_key
                        ),
                        "local_first": True,
                    },
                }
            )
            return plans
        top_score, top_template = ranked[0]
        threshold = max(2.0, top_score * 0.55)
        chosen = [template for score, template in ranked if score >= threshold][: max(1, task.max_attempts)]
        score_map = {template["name"]: score for score, template in ranked}
        plans = []
        if provider_plan is not None:
            plans.append(provider_plan)
            if template := get_template(str(provider_plan.get("template_hint") or "")):
                provider_plan["test_cases"] = [dict(c) for c in (template.get("test_cases") or [])]
        for attempt in range(task.max_attempts):
            if attempt < len(chosen):
                template = chosen[attempt]
                variant = 1
            else:
                template = top_template
                variant = attempt + 1
            plan = build_template_plan(
                template,
                capability=task.capability,
                objective=task.objective,
                category=category,
                variant=variant,
            )
            plan["decisions"]["template_score"] = score_map.get(template["name"])
            plans.append(plan)
        return plans

    # ------------------------------------------------- optional LLM provider
    def _provider_plan(self, task: GenerationTask, spec: dict[str, Any]) -> dict[str, Any] | None:
        """Optional provider-backed candidate plan. Never required; local templates win by default."""
        settings = get_settings()
        requested = str(spec.get("provider") or "auto").strip().lower()
        candidates: list[str] = []
        if requested in {"", "auto"}:
            if settings.openai_api_key:
                candidates.append("openai")
            if settings.anthropic_api_key:
                candidates.append("anthropic")
            if settings.gemini_api_key:
                candidates.append("gemini")
        elif requested == "openai" and settings.openai_api_key:
            candidates = ["openai"]
        elif requested == "anthropic" and settings.anthropic_api_key:
            candidates = ["anthropic"]
        elif requested == "gemini" and settings.gemini_api_key:
            candidates = ["gemini"]
        if not candidates:
            return None
        prompt = (
            # Existing deterministic templates are preferred; this path only runs when explicitly requested
            # or when no local template matches.
            f"Generate a deterministic pure-Python tool for capability '{task.capability}'.\n"
            f"Objective: {task.objective}\n"
            "Return ONLY JSON with keys: description, source_code, input_schema, output_schema, tags. "
            "source_code must define run(params: dict) -> dict, use only sandbox-allowed stdlib imports "
            f"({', '.join(sorted(ALLOWED_IMPORTS))}), no file/network/process access, no secrets."
        )
        raw_text = ""
        provider_used = ""
        for provider in candidates:
            try:
                if provider == "openai":
                    raw_text = self._call_openai(settings, str(spec.get("model") or "gpt-4o-mini"), prompt)
                elif provider == "anthropic":
                    raw_text = self._call_anthropic(settings, str(spec.get("model") or "claude-3-5-sonnet-latest"), prompt)
                else:
                    raw_text = self._call_gemini(settings, str(spec.get("model") or "gemini-2.0-flash"), prompt)
                if raw_text:
                    provider_used = provider
                    break
            except Exception as exc:  # noqa: BLE001 - provider failure falls back to delegation
                logger.warning("Provider '%s' generation attempt failed: %s", provider, f"{type(exc).__name__}: {exc}"[:300])
                continue
        if not raw_text:
            return None
        parsed = _parse_json_object(raw_text)
        source_code = parsed.get("source_code") if isinstance(parsed, dict) else None
        if not isinstance(source_code, str) or not source_code.strip():
            return None
        input_schema = parsed.get("input_schema") if isinstance(parsed.get("input_schema"), dict) else None
        output_schema = parsed.get("output_schema") if isinstance(parsed.get("output_schema"), dict) else None
        ranked = rank_templates(task.capability, task.objective, None)
        hint_template = ranked[0][1] if ranked else None
        category = task.category if task.category in TOOL_CATEGORIES else "custom_ai_tools"
        tags = parsed.get("tags") if isinstance(parsed.get("tags"), list) else []
        return {
            "template": f"provider:{provider_used}",
            "template_hint": hint_template["name"] if hint_template else None,
            "strategy": "provider",
            "source_kind": "provider",
            "variant": 1,
            "description": str(parsed.get("description") or task.objective or task.capability)[:2000],
            "category": category,
            "source_code": source_code,
            "input_schema": input_schema
            or (hint_template.get("input_schema") if hint_template else None)
            or {"type": "object", "properties": {}, "additionalProperties": True},
            "output_schema": output_schema
            or (hint_template.get("output_schema") if hint_template else None)
            or {"type": "object"},
            "test_cases": spec.get("test_cases") or [],
            "unit_tests": spec.get("test_cases") or [],
            "tags": [str(t)[:60] for t in tags[:10]] or ["generated", "provider"],
            "source_type": "ai_generated",
            "decisions": {
                "source_kind": "provider",
                "provider": provider_used,
                "local_first": True,
                "note": "Provider candidate must still pass independent sandbox verification; reported tests are ignored.",
            },
        }

    @staticmethod
    def _call_openai(settings: Any, model: str, prompt: str) -> str:
        import httpx

        response = httpx.post(
            f"{settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0},
            timeout=min(float(settings.tool_generation_timeout_seconds), 60.0),
        )
        response.raise_for_status()
        data = response.json()
        return str(data["choices"][0]["message"]["content"] or "")

    @staticmethod
    def _call_anthropic(settings: Any, model: str, prompt: str) -> str:
        import httpx

        response = httpx.post(
            f"{settings.anthropic_base_url.rstrip('/')}/v1/messages",
            headers={
                "x-api-key": settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={"model": model, "max_tokens": 3000, "messages": [{"role": "user", "content": prompt}]},
            timeout=min(float(settings.tool_generation_timeout_seconds), 60.0),
        )
        response.raise_for_status()
        data = response.json()
        return str(data["content"][0]["text"] or "")

    @staticmethod
    def _call_gemini(settings: Any, model: str, prompt: str) -> str:
        import httpx

        response = httpx.post(
            f"{settings.gemini_base_url.rstrip('/')}/v1beta/models/{model}:generateContent",
            params={"key": settings.gemini_api_key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=min(float(settings.tool_generation_timeout_seconds), 60.0),
        )
        response.raise_for_status()
        data = response.json()
        return str(data["candidates"][0]["content"]["parts"][0]["text"] or "")


    def _build_candidate(
        self,
        db: Session,
        task: GenerationTask,
        spec: dict[str, Any],
        plan: dict[str, Any],
        attempt_no: int,
    ) -> dict[str, Any]:
        namespace = task.namespace or "generated"
        base_name = task.tool_name or "generated_tool"
        candidate_name = base_name
        suffix = 1
        while db.scalar(
            select(ToolRegistryRecord.id).where(
                ToolRegistryRecord.tenant_id == principal_tenant(db, task),
                ToolRegistryRecord.registry_scope == "personal",
                ToolRegistryRecord.namespace == namespace,
                ToolRegistryRecord.name == candidate_name,
            )
        ):
            suffix += 1
            candidate_name = f"{base_name[:140]}_{suffix}"
        canonical_id = str((task.spec or {}).get("canonical_id") or spec.get("canonical_id") or f"capability.{canonical_capability(task.capability)}")
        existing_impls = int(
            db.scalar(
                select(func.count(ToolRegistryRecord.id)).where(
                    ToolRegistryRecord.tenant_id == task.tenant_id,
                    ToolRegistryRecord.canonical_id == canonical_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
            or 0
        )
        version = str(spec.get("version") or f"1.0.{existing_impls}")
        category = plan.get("category") if plan.get("category") in TOOL_CATEGORIES else "custom_ai_tools"
        return {
            "namespace": namespace,
            "name": candidate_name,
            "description": str(plan.get("description") or task.objective or task.capability)[:2000],
            "category": category,
            "version": version,
            "source_type": str(plan.get("source_type") or "ai_generated"),
            "source_code": plan.get("source_code") or "",
            "input_schema": plan.get("input_schema") or {"type": "object", "properties": {}},
            "output_schema": plan.get("output_schema") or {"type": "object"},
            "dependencies": [],
            "permissions": [
                {
                    "permission": "compute:pure",
                    "risk_level": "low",
                    "required_autonomy": "L2",
                    "justification": "Deterministic pure sandboxed generated tool.",
                }
            ],
            "tags": plan.get("tags") or ["generated"],
            "license_spdx": str(spec.get("license_spdx") or "MIT"),
            "canonical_id": canonical_id,
            "origin_ref": f"generation_task:{task.id}:attempt:{attempt_no}",
            "runtime_requirements": {"language": "python", "runtime": "isolated_sandbox", "template": plan.get("template")},
            "author": task.requested_by,
            "reported_tests": [],
        }

    @staticmethod
    def _plan_source(plan: dict[str, Any]) -> ToolSource:
        if plan.get("source_kind") == "user":
            return ToolSource.IMPORTED
        return ToolSource.AI_GENERATED

    @staticmethod
    def _prompt(task: GenerationTask) -> str:
        return (
            f"Generate a deterministic, self-contained Python tool for capability '{task.capability}'. "
            f"Objective: {task.objective}. Must define run(params: dict) -> dict using only sandbox allow-listed stdlib, "
            "no filesystem/network/process access, and pass independent tests."
        )


def principal_tenant(db: Session, task: GenerationTask) -> str:
    return task.tenant_id


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
