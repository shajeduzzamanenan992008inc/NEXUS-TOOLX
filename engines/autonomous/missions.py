"""Persistent, resumable autonomous mission runner.

Coordinates specialist agents, provider selection, REA Temporary tool
classification, structured delegation, audit history and checkpoints. It never
mutates registry scope or promotes tools: eligibility decisions are recorded as
evidence and remain subject to existing backend registry gates.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from core.errors import NotFoundError, ValidationFailureError
from core.types import Principal, RegistryScope, utc_now
from engines.autonomous.providers import ProviderCoordinator
from engines.autonomous.specialists import SPECIALIST_PROFILES, SpecialistExecutor
from engines.reverse_engineering.catalog import catalog_tools, provider_status_map
from engines.tool_intelligence.delegation import AgentDelegationService
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from registry.metadata.re_tools import implemented_tool_names
from storage.models import (
    AutonomousMission,
    AutonomousMissionTask,
    ToolRegistryRecord,
)

logger = logging.getLogger(__name__)

CLASSIFICATIONS = (
    "VERIFIED_AND_ELIGIBLE",
    "NEEDS_REPAIR",
    "PROVIDER_UNAVAILABLE",
    "LICENSE_BLOCKED",
    "SANDBOX_BLOCKED",
    "SECURITY_FAILED",
    "FUNCTIONAL_TEST_FAILED",
    "INCOMPLETE",
    "DUPLICATE",
    "READY_FOR_APPROVAL",
)

MISSION_TYPES = (
    "rea_temporary_recovery",
    "provider_health",
    "duplicate_audit",
    "repository_repair",
    "duplicate_comparison",
)


def serialize_mission(mission: AutonomousMission) -> dict[str, Any]:
    checkpoint = dict(mission.checkpoint or {})
    if checkpoint.get("last_error"):
        checkpoint["last_error"] = "An internal error occurred while running the mission."

    return {
        "id": mission.id,
        "tenant_id": mission.tenant_id,
        "mission_type": mission.mission_type,
        "objective": mission.objective,
        "status": mission.status,
        "policy": mission.policy or {},
        "checkpoint": checkpoint,
        "summary": mission.summary or {},
        "total_tasks": mission.total_tasks,
        "completed_tasks": mission.completed_tasks,
        "failed_tasks": mission.failed_tasks,
        "blocked_tasks": mission.blocked_tasks,
        "max_parallel": mission.max_parallel,
        "error_message": (
            "An internal error occurred while running the mission."
            if mission.error_message
            else None
        ),
        "cancellation_requested": mission.cancellation_requested,
        "created_by": mission.created_by,
        "created_at": mission.created_at.isoformat() if mission.created_at else None,
        "started_at": mission.started_at.isoformat() if mission.started_at else None,
        "finished_at": mission.finished_at.isoformat() if mission.finished_at else None,
    }


def serialize_task(task: AutonomousMissionTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "mission_id": task.mission_id,
        "tool_id": task.tool_id,
        "canonical_id": task.canonical_id,
        "original_tool_id": task.original_tool_id,
        "task_kind": task.task_kind,
        "specialist_role": task.specialist_role,
        "status": task.status,
        "classification": task.classification,
        "attempts": task.attempts,
        "max_attempts": task.max_attempts,
        "checkpoint": task.checkpoint or {},
        "evidence": task.evidence or {},
        "provider_id": task.provider_id,
        "error_message": task.error_message,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        "finished_at": task.finished_at.isoformat() if task.finished_at else None,
    }


class AutonomousMissionService:
    def __init__(
        self,
        *,
        providers: ProviderCoordinator | None = None,
        specialists: SpecialistExecutor | None = None,
        delegation: AgentDelegationService | None = None,
        provider_probe: Callable[[], dict[str, dict[str, Any]]] | None = None,
    ) -> None:
        self.providers = providers or ProviderCoordinator()
        self.specialists = specialists or SpecialistExecutor()
        self.delegation = delegation or AgentDelegationService()
        self._provider_probe = provider_probe or provider_status_map

    # --------------------------------------------------------------- creation
    def create_mission(
        self,
        db: Session,
        *,
        principal: Principal,
        mission_type: str,
        objective: str,
        policy: dict[str, Any] | None = None,
        max_parallel: int = 1,
        task_ids: list[str] | None = None,
    ) -> AutonomousMission:
        require_scope(principal, "agents:run")
        if mission_type not in MISSION_TYPES:
            raise ValidationFailureError(f"Unsupported mission_type '{mission_type}'.")
        objective = str(objective or "").strip()
        if len(objective) < 4:
            raise ValidationFailureError("objective must be at least 4 characters.")
        mission = AutonomousMission(
            tenant_id=principal.tenant_id,
            mission_type=mission_type,
            objective=objective[:4000],
            status="pending",
            policy=dict(policy or {}),
            max_parallel=max(1, min(int(max_parallel), 4)),
            created_by=principal.actor_id,
        )
        db.add(mission)
        db.flush()
        self._initialize_tasks(db, principal=principal, mission=mission)
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.mission_created",
            resource_type="autonomous_mission",
            resource_id=mission.id,
            details={"mission_type": mission_type, "total_tasks": mission.total_tasks},
        )
        db.commit()
        return mission

    def _tool_query(self, db: Session, tenant_id: str):
        return select(ToolRegistryRecord).where(
            ToolRegistryRecord.tenant_id == tenant_id,
            ToolRegistryRecord.is_benchmark.is_(False),
        )

    def _initialize_tasks(self, db: Session, *, principal: Principal, mission: AutonomousMission) -> None:
        existing = list(
            db.scalars(
                select(AutonomousMissionTask).where(AutonomousMissionTask.mission_id == mission.id)
            )
        )
        if existing:
            mission.total_tasks = len(existing)
            db.flush()
            return

        specs: list[dict[str, Any]] = []
        if mission.mission_type == "rea_temporary_recovery":
            allowed_ids = set((mission.policy or {}).get("tool_ids") or [])
            tools = list(
                db.scalars(
                    self._tool_query(db, principal.tenant_id)
                    .where(
                        ToolRegistryRecord.namespace == "nexus.re",
                        ToolRegistryRecord.registry_scope == RegistryScope.TEMPORARY.value,
                    )
                    .order_by(ToolRegistryRecord.name.asc())
                )
            )
            implemented = set(implemented_tool_names())
            for tool in tools:
                if allowed_ids and tool.id not in allowed_ids:
                    continue
                if tool.name in implemented:
                    continue  # verified Global native tools are not Temporary
                specs.append(
                    {
                        "tool_id": tool.id,
                        "canonical_id": tool.canonical_id or f"{tool.namespace}.{tool.name}",
                        "original_tool_id": tool.original_tool_id or tool.name,
                        "task_kind": "rea_tool_recovery",
                        "specialist_role": "compatibility_agent",
                    }
                )
        elif mission.mission_type == "duplicate_audit":
            tools = list(db.scalars(self._tool_query(db, principal.tenant_id)))
            by_name: dict[str, list[ToolRegistryRecord]] = {}
            for tool in tools:
                by_name.setdefault(tool.name.lower(), []).append(tool)
            for name, group in sorted(by_name.items()):
                if len(group) > 1:
                    specs.append(
                        {
                            "tool_id": group[0].id,
                            "canonical_id": f"duplicate_group.{name}",
                            "original_tool_id": name,
                            "task_kind": "duplicate_group",
                            "specialist_role": "registry_intelligence",
                        }
                    )
        elif mission.mission_type == "duplicate_comparison":
            tool_ids = list((mission.policy or {}).get("tool_ids") or [])
            if len(tool_ids) != 2:
                raise ValidationFailureError("duplicate_comparison requires policy.tool_ids with exactly two tool ids.")
            first = db.get(ToolRegistryRecord, tool_ids[0])
            if first is None or first.tenant_id != principal.tenant_id:
                raise ValidationFailureError("First comparison tool was not found.")
            specs.append(
                {
                    "tool_id": first.id,
                    "canonical_id": f"comparison.{tool_ids[0]}.{tool_ids[1]}",
                    "original_tool_id": first.name,
                    "task_kind": "duplicate_comparison",
                    "specialist_role": "performance_benchmark",
                }
            )
        elif mission.mission_type == "repository_repair":
            repairs = list((mission.policy or {}).get("repairs") or [])
            for idx, repair in enumerate(repairs):
                if not isinstance(repair, dict):
                    continue
                specs.append(
                    {
                        "tool_id": None,
                        "canonical_id": f"repair.{repair.get('path', idx)}",
                        "original_tool_id": str(repair.get("path") or f"repair-{idx}"),
                        "task_kind": "repository_repair",
                        "specialist_role": "code_repair",
                    }
                )
        elif mission.mission_type == "provider_health":
            specs.append(
                {
                    "tool_id": None,
                    "canonical_id": "provider.health",
                    "original_tool_id": "provider_health",
                    "task_kind": "provider_health",
                    "specialist_role": "compatibility_agent",
                }
            )

        for spec in specs:
            db.add(AutonomousMissionTask(tenant_id=principal.tenant_id, mission_id=mission.id, **spec))
        mission.total_tasks = len(specs)
        db.flush()

    # ------------------------------------------------------------------ read
    def get_mission(self, db: Session, *, principal: Principal, mission_id: str) -> AutonomousMission:
        mission = db.get(AutonomousMission, mission_id)
        if mission is None:
            raise NotFoundError(f"Autonomous mission '{mission_id}' not found.")
        require_tenant_match(principal, mission.tenant_id)
        return mission

    def list_missions(
        self,
        db: Session,
        *,
        principal: Principal,
        status: str | None = None,
        mission_type: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "agents:read")
        stmt = select(AutonomousMission).where(AutonomousMission.tenant_id == principal.tenant_id)
        if status:
            stmt = stmt.where(AutonomousMission.status == status)
        if mission_type:
            stmt = stmt.where(AutonomousMission.mission_type == mission_type)
        rows = db.scalars(stmt.order_by(AutonomousMission.created_at.desc()).limit(max(1, min(limit, 200))))
        return [serialize_mission(m) for m in rows]

    def list_tasks(
        self,
        db: Session,
        *,
        principal: Principal,
        mission_id: str,
        classification: str | None = None,
        status: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        self.get_mission(db, principal=principal, mission_id=mission_id)
        stmt = select(AutonomousMissionTask).where(AutonomousMissionTask.mission_id == mission_id)
        if classification:
            stmt = stmt.where(AutonomousMissionTask.classification == classification)
        if status:
            stmt = stmt.where(AutonomousMissionTask.status == status)
        rows = db.scalars(
            stmt.order_by(AutonomousMissionTask.canonical_id.asc()).limit(max(1, min(limit, 1000)))
        )
        return [serialize_task(t) for t in rows]

    # ---------------------------------------------------------------- control
    def cancel_mission(self, db: Session, *, principal: Principal, mission_id: str) -> dict[str, Any]:
        require_scope(principal, "agents:run")
        mission = self.get_mission(db, principal=principal, mission_id=mission_id)
        if mission.status in {"completed", "completed_with_failures"}:
            raise ValidationFailureError("Completed missions cannot be cancelled.")
        mission.cancellation_requested = True
        if mission.status in {"pending", "paused"}:
            mission.status = "cancelled"
            mission.finished_at = utc_now()
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="autonomous.mission_cancel_requested",
            resource_type="autonomous_mission",
            resource_id=mission.id,
        )
        db.commit()
        return serialize_mission(mission)

    def run_mission(
        self,
        db: Session,
        *,
        principal: Principal,
        mission_id: str,
        resume: bool = False,
        max_tasks: int | None = None,
    ) -> AutonomousMission:
        require_scope(principal, "agents:run")
        mission = self.get_mission(db, principal=principal, mission_id=mission_id)
        if mission.status in {"completed", "completed_with_failures"} and not resume:
            return mission

        allowed_from = {"pending", "paused", "failed", "cancelled"} if resume else {"pending"}
        if mission.status not in allowed_from:
            if mission.status == "running":
                raise ValidationFailureError("Mission is already running; concurrent execution is blocked.")
            raise ValidationFailureError(f"Mission in status '{mission.status}' cannot run without resume.")
        if resume:
            mission.cancellation_requested = False
        # Atomic claim prevents two concurrent workers from executing the same mission.
        claim = db.execute(
            update(AutonomousMission)
            .where(
                AutonomousMission.id == mission.id,
                AutonomousMission.status.in_(list(allowed_from)),
            )
            .values(status="running", started_at=mission.started_at or utc_now(), finished_at=None, error_message=None)
        )
        if claim.rowcount != 1:
            db.rollback()
            raise ValidationFailureError("Mission could not be claimed; another worker may be running it.")
        db.commit()
        db.refresh(mission)

        pending = list(
            db.scalars(
                select(AutonomousMissionTask)
                .where(
                    AutonomousMissionTask.mission_id == mission.id,
                    AutonomousMissionTask.status.in_(["pending", "failed"]),
                )
                .order_by(AutonomousMissionTask.canonical_id.asc())
            )
        )
        if max_tasks is not None:
            pending = [t for t in pending if t.status == "pending"][: max(0, int(max_tasks))]

        processed = 0
        try:
            for task in pending:
                db.refresh(mission)
                if mission.cancellation_requested:
                    mission.status = "cancelled"
                    mission.finished_at = utc_now()
                    db.commit()
                    return mission
                self._execute_task_with_retries(db, principal=principal, mission=mission, task=task)
                self._recount(db, mission)
                db.commit()
                processed += 1

            remaining = db.scalar(
                select(AutonomousMissionTask.id).where(
                    AutonomousMissionTask.mission_id == mission.id,
                    AutonomousMissionTask.status == "pending",
                ).limit(1)
            )
            if remaining is not None:
                mission.status = "paused"
                mission.checkpoint = {
                    **(mission.checkpoint or {}),
                    "processed_this_run": processed,
                    "remaining_tasks": mission.total_tasks - mission.completed_tasks,
                    "resumable": True,
                }
                db.commit()
                return mission

            mission.status = "completed_with_failures" if mission.failed_tasks else "completed"
            mission.finished_at = utc_now()
            mission.summary = self._build_summary(db, mission)
            mission.checkpoint = {
                **(mission.checkpoint or {}),
                "processed_this_run": processed,
                "remaining_tasks": 0,
                "resumable": True,
            }
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="autonomous.mission_finished",
                resource_type="autonomous_mission",
                resource_id=mission.id,
                details={"status": mission.status, "summary": mission.summary},
            )
            db.commit()
            return mission
        except Exception:  # noqa: BLE001 - persist failure state for resume
            db.rollback()
            logger.exception("Autonomous mission %s failed to run", mission_id)
            mission = self.get_mission(db, principal=principal, mission_id=mission_id)
            mission.status = "failed"
            mission.error_message = "An internal error occurred while running the mission."
            mission.checkpoint = {
                **(mission.checkpoint or {}),
                "last_error": mission.error_message,
                "processed_this_run": processed,
                "resumable": True,
            }
            self._recount(db, mission)
            db.commit()
            return mission

    def _recount(self, db: Session, mission: AutonomousMission) -> None:
        tasks = list(
            db.scalars(select(AutonomousMissionTask).where(AutonomousMissionTask.mission_id == mission.id))
        )
        mission.total_tasks = len(tasks)
        mission.completed_tasks = len([t for t in tasks if t.status == "completed"])
        mission.failed_tasks = len([t for t in tasks if t.status == "failed"])
        mission.blocked_tasks = len(
            [t for t in tasks if t.classification in {"PROVIDER_UNAVAILABLE", "SANDBOX_BLOCKED", "LICENSE_BLOCKED", "INCOMPLETE", "NEEDS_REPAIR"}]
        )

    def _build_summary(self, db: Session, mission: AutonomousMission) -> dict[str, Any]:
        tasks = list(
            db.scalars(select(AutonomousMissionTask).where(AutonomousMissionTask.mission_id == mission.id))
        )
        return {
            "mission_type": mission.mission_type,
            "total_tasks": len(tasks),
            "completed_tasks": len([t for t in tasks if t.status == "completed"]),
            "failed_tasks": len([t for t in tasks if t.status == "failed"]),
            "classifications": dict(sorted(Counter(t.classification for t in tasks if t.classification).items())),
            "promoted_tools": 0,
            "registry_mutated": False,
            "note": "Mission evidence only; Global promotion remains gated by registry backend policy.",
        }

    # -------------------------------------------------------------- execution
    def _execute_task_with_retries(
        self,
        db: Session,
        *,
        principal: Principal,
        mission: AutonomousMission,
        task: AutonomousMissionTask,
    ) -> None:
        last_error: str | None = None
        while task.attempts < task.max_attempts:
            task.attempts += 1
            task.status = "running"
            db.flush()
            try:
                result = self._execute_task(db, principal=principal, mission=mission, task=task)
                task.classification = result["classification"]
                task.evidence = result["evidence"]
                task.checkpoint = result["checkpoint"]
                task.provider_id = result.get("provider_id")
                task.status = "completed"
                task.error_message = None
                task.finished_at = utc_now()
                db.flush()
                return
            except Exception as exc:  # noqa: BLE001
                last_error = f"{type(exc).__name__}: {exc}"[:1000]
                task.error_message = last_error
                task.checkpoint = {**(task.checkpoint or {}), "last_error": last_error, "attempt": task.attempts}
                db.flush()
        task.status = "failed"
        task.finished_at = utc_now()
        db.flush()

    def _run_specialist(self, role_id: str, task: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.specialists.run(role_id, task)
        except Exception as exc:  # noqa: BLE001
            return {"role": role_id, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}

    def _execute_task(
        self,
        db: Session,
        *,
        principal: Principal,
        mission: AutonomousMission,
        task: AutonomousMissionTask,
    ) -> dict[str, Any]:
        if task.task_kind == "rea_tool_recovery":
            return self._process_rea_tool(db, principal=principal, mission=mission, task=task)
        if task.task_kind == "provider_health":
            return self._process_provider_health(db, principal=principal, mission=mission, task=task)
        if task.task_kind == "repository_repair":
            return self._process_repository_repair(principal=principal, mission=mission, task=task)
        if task.task_kind in {"duplicate_group", "duplicate_comparison"}:
            return self._process_duplicate_task(db, principal=principal, mission=mission, task=task)
        raise ValidationFailureError(f"Unsupported task kind '{task.task_kind}'.")

    def _provider_assignment(self, db: Session, *, tenant_id: str, task_type: str, require_live: bool = False) -> dict[str, Any]:
        if not require_live:
            return {"available": False, "blocked": False, "reason": "deterministic_specialist_no_provider_required", "task_type": task_type}
        return self.providers.select_for_task(db, tenant_id=tenant_id, task_type=task_type, require_live=True)

    def _process_rea_tool(
        self,
        db: Session,
        *,
        principal: Principal,
        mission: AutonomousMission,
        task: AutonomousMissionTask,
    ) -> dict[str, Any]:
        tool = db.get(ToolRegistryRecord, task.tool_id) if task.tool_id else None
        if tool is None or tool.tenant_id != principal.tenant_id:
            raise NotFoundError("REA Temporary tool was not found.")
        item = next((x for x in catalog_tools() if x.get("name") == tool.name), None)
        if item is None:
            # Registry tool without catalog source is incomplete evidence; never eligible.
            return self._recovery_result(
                task,
                classification="INCOMPLETE",
                evidence={"reason": "catalog_source_missing", "tool_id": tool.id},
                blockers=["catalog_source_missing"],
            )

        statuses = self._provider_probe()
        license_spdx = str(item.get("license_spdx") or "")
        providers = list(item.get("providers") or [])
        provider_states = {
            provider: str(statuses.get(provider, {}).get("status", "UNAVAILABLE")) for provider in providers
        }
        licenses_ok = license_spdx == "MIT" and bool(item.get("source_excerpt_sha256"))
        blocked_providers = sorted(p for p, s in provider_states.items() if s == "BLOCKED")
        unavailable_providers = sorted(p for p, s in provider_states.items() if s == "UNAVAILABLE")
        available_unverified = sorted(p for p, s in provider_states.items() if s == "AVAILABLE_UNVERIFIED")
        native_only = all(s == "VERIFIED" for s in provider_states.values()) if provider_states else False

        compat = self._run_specialist("compatibility_agent", {"providers": [{"provider": p, "status": s} for p, s in provider_states.items()]})
        security = self._run_specialist(
            "independent_security",
            {
                "security_findings": [],
                "hardened_sandbox_verified": False,
                "source_review": "catalog source metadata only; no executable adapter exists",
            },
        )
        functional = self._run_specialist(
            "functional_testing",
            {"test_results": {"passed": 0, "failed": 0, "blocked": 1}, "provider_kind": "real"},
        )

        # Honest classification order: license, sandbox, provider, missing implementation.
        if not licenses_ok:
            classification = "LICENSE_BLOCKED"
            reason = "License or source excerpt provenance is not eligible for redistribution."
        elif blocked_providers:
            classification = "SANDBOX_BLOCKED"
            reason = "Provider requires blocked host-process execution; hardened sandbox is unavailable."
        elif unavailable_providers:
            classification = "PROVIDER_UNAVAILABLE"
            reason = "Required provider binary/runtime is unavailable: " + ", ".join(unavailable_providers)
        elif native_only:
            classification = "INCOMPLETE"
            reason = "NEXUS-native source contract exists, but no verified native adapter is implemented."
        else:
            classification = "NEEDS_REPAIR"
            reason = "Provider is available but unverified; no NEXUS-native adapter or compatibility evidence exists."

        # Self-creation first: reuse only existing valid native adapters. None exist for Temporary tools.
        existing_implementation = bool((tool.compatibility or {}).get("native_adapter")) and tool.test_status == "passed"
        builder_task: dict[str, Any] = {
            "tool": {"name": tool.name, "canonical_id": task.canonical_id, "providers": providers},
            "existing_implementation": existing_implementation,
            "candidate_source": None,
            "self_creation_blocked": True,
            "self_creation_block_reason": reason,
            "delegation_allowed": classification in {"INCOMPLETE", "NEEDS_REPAIR"},
        }
        builder = self._run_specialist("autonomous_tool_builder", builder_task)
        delegation_id: str | None = None
        if classification in {"INCOMPLETE", "NEEDS_REPAIR"} and (mission.policy or {}).get("delegate_unimplemented", True):
            prior_delegation = (task.checkpoint or {}).get("delegation_id")
            if prior_delegation:
                delegation_id = str(prior_delegation)
            else:
                existing_delegation = self._find_delegation(db, principal=principal, canonical_id=task.canonical_id)
                if existing_delegation is not None:
                    delegation_id = existing_delegation
                else:
                    row = self.delegation.create_delegation(
                        db,
                        principal=principal,
                        capability=tool.name,
                        objective=f"Implement and independently verify NEXUS-native adapter for REA tool {tool.name}: {tool.description[:500]}",
                        category="authorized_reverse_engineering",
                        tool_name=tool.name,
                        namespace="nexus.re",
                        canonical_id=task.canonical_id,
                        version=tool.version,
                    )
                    delegation_id = row.id

        provider_block = self.provider_status_for_task_type(db, principal.tenant_id, SPECIALIST_PROFILES["autonomous_tool_builder"]["task_type"])
        evidence = {
            "tool_id": tool.id,
            "canonical_id": task.canonical_id,
            "name": tool.name,
            "family": item.get("family"),
            "source_path": item.get("source_path"),
            "source_commit": item.get("source_commit"),
            "source_excerpt_sha256": item.get("source_excerpt_sha256"),
            "license_spdx": license_spdx,
            "license_ok": licenses_ok,
            "providers": provider_states,
            "provider_blocked": blocked_providers,
            "provider_unavailable": unavailable_providers,
            "provider_available_unverified": available_unverified,
            "registry_scope_before": tool.registry_scope,
            "registry_scope_after": tool.registry_scope,
            "registry_status_unchanged": True,
            "promoted": False,
            "newly_created": False,
            "repaired": False,
            "requirement": "NEXUS-native adapter, schema validation, independent security review, sandbox functional tests, benchmark and duplicate check",
            "reason": reason,
            "delegation_id": delegation_id,
            "delegation_protocol": "NEXUS_TOOL_DELEGATION_V1" if delegation_id else None,
            "specialists": {
                "compatibility": compat,
                "independent_security": security,
                "functional_testing": functional,
                "autonomous_tool_builder": builder,
            },
            "provider_assignment": provider_block,
            "blockers": [
                b
                for b in [
                    f"provider_blocked:{','.join(blocked_providers)}" if blocked_providers else "",
                    f"provider_unavailable:{','.join(unavailable_providers)}" if unavailable_providers else "",
                    "native_adapter_missing",
                    "hardened_sandbox_not_verified",
                ]
                if b
            ],
        }
        doc = self._run_specialist("documentation_agent", {"evidence": evidence})
        evidence["documentation"] = doc
        checkpoint = {
            "stage": "CLASSIFIED",
            "classification": classification,
            "delegation_id": delegation_id,
            "resumable": True,
        }
        return {"classification": classification, "evidence": evidence, "checkpoint": checkpoint, "provider_id": None}

    def _find_delegation(self, db: Session, *, principal: Principal, canonical_id: str) -> str | None:
        from storage.models import AgentDelegation

        for d in db.scalars(
            select(AgentDelegation).where(
                AgentDelegation.tenant_id == principal.tenant_id,
                AgentDelegation.status == "pending",
            )
        ):
            if (d.request_payload or {}).get("canonical_id") == canonical_id:
                return d.id
        return None

    def provider_status_for_task_type(self, db: Session, tenant_id: str, task_type: str) -> dict[str, Any]:
        """Return whether a live provider can execute a role; deterministic roles stay local."""
        if task_type in {"testing", "benchmark", "compatibility_review", "discovery", "documentation"}:
            return {"available": False, "blocked": False, "reason": "deterministic_specialist"}
        return self.providers.select_for_task(db, tenant_id=tenant_id, task_type=task_type, require_live=True)

    def _recovery_result(
        self,
        task: AutonomousMissionTask,
        *,
        classification: str,
        evidence: dict[str, Any],
        blockers: list[str],
    ) -> dict[str, Any]:
        return {
            "classification": classification,
            "evidence": {**evidence, "classification": classification, "blockers": blockers},
            "checkpoint": {"stage": "CLASSIFIED", "classification": classification, "resumable": True},
            "provider_id": None,
        }

    def _process_provider_health(
        self,
        db: Session,
        *,
        principal: Principal,
        mission: AutonomousMission,
        task: AutonomousMissionTask,
    ) -> dict[str, Any]:
        # probe_all is async; provider health missions are executed by the API async wrapper when needed.
        inventory = self.providers.inventory(db, tenant_id=principal.tenant_id)
        available = [p for p in inventory if p["available"]]
        deterministic = [p for p in inventory if p["deterministic_fallback_available"]]
        classification = "READY_FOR_APPROVAL" if available else "PROVIDER_UNAVAILABLE"
        evidence = {
            "providers_total": len(inventory),
            "providers_live_available": len(available),
            "providers_deterministic_non_llm": len(deterministic),
            "inventory": inventory,
            "note": "Configured is not available; only probed healthy live providers count.",
        }
        return {
            "classification": classification,
            "evidence": evidence,
            "checkpoint": {"stage": "PROBED", "available": len(available), "resumable": True},
            "provider_id": available[0]["id"] if available else None,
        }

    def _process_repository_repair(
        self,
        *,
        principal: Principal,
        mission: AutonomousMission,
        task: AutonomousMissionTask,
    ) -> dict[str, Any]:
        repairs = list((mission.policy or {}).get("repairs") or [])
        repair = next((r for r in repairs if isinstance(r, dict) and r.get("path") == task.original_tool_id), None)
        if repair is None:
            raise ValidationFailureError("Repair record missing from mission policy.")
        repair_result = self._run_specialist(
            "code_repair",
            {"repairs": [repair], "regression_tests": (mission.policy or {}).get("regression_tests") or []},
        )
        evidence = {
            "path": repair.get("path"),
            "root_cause": repair.get("root_cause"),
            "fix": repair.get("fix"),
            "scoped": bool(repair.get("scoped", True)),
            "verified": bool(repair.get("verified")),
            "regression_tests": (mission.policy or {}).get("regression_tests") or [],
            "specialist": repair_result,
        }
        classification = "VERIFIED_AND_ELIGIBLE" if repair.get("verified") else "NEEDS_REPAIR"
        return {
            "classification": classification,
            "evidence": evidence,
            "checkpoint": {"stage": "REPAIRED", "classification": classification, "resumable": True},
            "provider_id": None,
        }

    def _process_duplicate_task(
        self,
        db: Session,
        *,
        principal: Principal,
        mission: AutonomousMission,
        task: AutonomousMissionTask,
    ) -> dict[str, Any]:
        from engines.tool_intelligence.dedup import SemanticDeduplicator

        tool_ids = list((mission.policy or {}).get("tool_ids") or [])
        if task.task_kind == "duplicate_group":
            rows = list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.name == task.original_tool_id,
                    )
                )
            )
            tool_ids = [r.id for r in rows]
        if len(tool_ids) < 2:
            evidence = {
                "outcome": "INCONCLUSIVE",
                "reason": "fewer_than_two_tools",
                "compared_tool_ids": tool_ids,
                "promotion_allowed": False,
            }
            return {
                "classification": "DUPLICATE",
                "evidence": evidence,
                "checkpoint": {"stage": "COMPARED", "classification": "DUPLICATE", "resumable": True},
                "provider_id": None,
            }
        dedup = SemanticDeduplicator()
        comparison = dedup.compare(
            db,
            principal=principal,
            tool_a_id=tool_ids[0],
            tool_b_id=tool_ids[1],
            probe=False,
            persist=True,
        )
        security = self._run_specialist(
            "independent_security",
            {"security_findings": [], "hardened_sandbox_verified": False},
        )
        benchmark = self._run_specialist(
            "performance_benchmark",
            {"measurements": (mission.policy or {}).get("measurements"), "security_gate_passed": False},
        )
        registry = self._run_specialist(
            "registry_intelligence",
            {
                "candidate": {"canonical_id": task.canonical_id},
                "outcome": "INCONCLUSIVE",
                "gates": {
                    "license_ok": True,
                    "provenance_ok": True,
                    "security_passed": False,
                    "functional_passed": False,
                    "hardened_sandbox_verified": False,
                    "independent_verified": False,
                },
            },
        )
        evidence = {
            "compared_tool_ids": tool_ids,
            "comparison": comparison,
            "security_gate": security,
            "benchmark": benchmark,
            "registry_decision": registry,
            "outcome": "INCONCLUSIVE" if not benchmark["output"].get("eligible") else benchmark["output"].get("outcome"),
            "promotion_allowed": False,
            "reason": "hardened_sandbox_not_verified_and_no_reproducible_benchmark",
        }
        return {
            "classification": evidence["outcome"] if evidence["outcome"] in {"EXISTING_BETTER", "NEW_IMPLEMENTATION_BETTER", "EQUIVALENT", "BOTH_FAILED", "INCONCLUSIVE"} else "INCONCLUSIVE",
            "evidence": evidence,
            "checkpoint": {"stage": "COMPARED", "outcome": evidence["outcome"], "resumable": True},
            "provider_id": None,
        }


# Module-level singleton used by the authenticated Admin API.
autonomous_mission_service = AutonomousMissionService()
