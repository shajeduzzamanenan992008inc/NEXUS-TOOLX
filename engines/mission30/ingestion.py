"""Durable staged ingestion queue for Mission 30.

This is deliberately separate from the legacy synchronous Mission 29
``/autonomous/import-requests`` contract. Submitting a job stores the payload
without executing it. A leased worker later stages the tool into the Temporary
Registry, runs semantic duplicate analysis, independent sandbox verification,
and optional security-gated benchmarking. It never auto-publishes to Global.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import (
    TOOL_CATEGORIES,
    Principal,
    RegistryScope,
    TemporaryRegistryStatus,
    ToolSource,
    TrustStatus,
    UserRole,
    utc_now,
)
from engines.mission30.common import as_utc, canonical_hash, iso
from engines.mission30.state_machine import RegistryStateMachineService
from engines.tool_intelligence.benchmark import ToolBenchmarkEngine
from engines.tool_intelligence.dedup import SemanticDeduplicator
from engines.tool_storage.common import (
    normalize_dependencies,
    normalize_permissions,
    sanitize_runtime_requirements,
)
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from registry.service import ToolRegistryService
from storage.models import (
    Mission30IngestionJob,
    Mission30QuarantineCollaboration,
    TemporaryRegistry,
    ToolRegistryRecord,
)

STAGES = ("stage_registry", "dedup", "verify", "benchmark", "finalize")
ALLOWED_SOURCE_TYPES = {"imported", "agent", "mcp", "project", "manual", "api", "archive", "custom"}


def _source_for(source_type: str) -> ToolSource:
    mapping = {
        "agent": ToolSource.AGENT_GENERATED,
        "mcp": ToolSource.EXTERNAL_MCP,
        "project": ToolSource.IMPORTED,
        "imported": ToolSource.IMPORTED,
        "custom": ToolSource.IMPORTED,
        "manual": ToolSource.IMPORTED,
        "api": ToolSource.IMPORTED,
        "archive": ToolSource.IMPORTED,
    }
    return mapping.get(source_type, ToolSource.IMPORTED)


def serialize_ingestion_job(job: Mission30IngestionJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "tenant_id": job.tenant_id,
        "idempotency_key": job.idempotency_key,
        "source_type": job.source_type,
        "source_identity": job.source_identity,
        "candidate_hash": job.candidate_hash,
        "candidate_identity": {
            "namespace": (job.candidate or {}).get("namespace"),
            "name": (job.candidate or {}).get("name"),
            "version": (job.candidate or {}).get("version", "1.0.0"),
            "canonical_id": (job.candidate or {}).get("canonical_id"),
        },
        "has_test_cases": bool(job.test_cases),
        "test_case_count": len(job.test_cases or []),
        "policy": job.policy or {},
        "status": job.status,
        "stage": job.stage,
        "stages_completed": job.stages_completed,
        "stages_total": job.stages_total,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "lease_owner": job.lease_owner,
        "lease_expires_at": iso(job.lease_expires_at),
        "available_at": iso(job.available_at),
        "checkpoint": job.checkpoint or {},
        "error_message": job.error_message,
        "tool_id": job.tool_id,
        "submission_id": job.submission_id,
        "verification_run_id": job.verification_run_id,
        "benchmark_run_id": job.benchmark_run_id,
        "created_by": job.created_by,
        "created_at": iso(job.created_at),
        "updated_at": iso(job.updated_at),
        "finished_at": iso(job.finished_at),
    }


class PermanentJobError(Exception):
    """A job failure that retrying the identical payload cannot fix."""


class StagedIngestionService:
    def __init__(
        self,
        *,
        registry_service: ToolRegistryService | None = None,
        state_machine: RegistryStateMachineService | None = None,
        dedup: SemanticDeduplicator | None = None,
        benchmark: ToolBenchmarkEngine | None = None,
    ) -> None:
        self.registry_service = registry_service or ToolRegistryService()
        self.state_machine = state_machine or RegistryStateMachineService()
        self.dedup = dedup or SemanticDeduplicator()
        self.benchmark = benchmark or ToolBenchmarkEngine()

    # ------------------------------------------------------------- submit
    def create_job(
        self,
        db: Session,
        *,
        principal: Principal,
        source_type: str,
        source_identity: str,
        candidate: dict[str, Any],
        test_cases: list[dict[str, Any]] | None = None,
        idempotency_key: str | None = None,
        policy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        require_scope(principal, "tools:create")
        if not isinstance(candidate, dict):
            raise ValidationFailureError("candidate must be an object.")
        source_norm = str(source_type or "imported").strip().lower()
        if source_norm == "import":
            source_norm = "imported"
        if source_norm not in ALLOWED_SOURCE_TYPES:
            raise ValidationFailureError(
                "source_type must be one of: " + ", ".join(sorted(ALLOWED_SOURCE_TYPES))
            )
        if not str(source_identity or "").strip():
            raise ValidationFailureError("source_identity is required.")
        candidate = dict(candidate)
        namespace = str(candidate.get("namespace") or "").strip()
        name = str(candidate.get("name") or "").strip()
        description = str(candidate.get("description") or "").strip()
        if not namespace or not name:
            raise ValidationFailureError("candidate requires namespace and name.")
        if not description:
            raise ValidationFailureError("candidate requires description.")
        if len(namespace) > 160 or len(name) > 160:
            raise ValidationFailureError("namespace and name are limited to 160 characters.")
        candidate["namespace"] = namespace
        candidate["name"] = name
        candidate["description"] = description
        category = str(candidate.get("category") or "custom_ai_tools").strip()
        if category not in TOOL_CATEGORIES:
            raise ValidationFailureError(
                f"Unknown category '{category}'. Must be one of the {len(TOOL_CATEGORIES)} supported categories."
            )
        candidate["category"] = category
        candidate["version"] = str(candidate.get("version") or "1.0.0").strip()
        candidate["canonical_id"] = str(candidate.get("canonical_id") or f"{namespace}.{name}").strip()
        for schema_key in ("input_schema", "output_schema"):
            if (
                schema_key in candidate
                and candidate[schema_key] is not None
                and not isinstance(candidate[schema_key], dict)
            ):
                raise ValidationFailureError(f"candidate.{schema_key} must be an object.")
        try:
            normalized_deps, dep_errors = normalize_dependencies(candidate.get("dependencies") or [])
            normalize_permissions(candidate.get("permissions") or [])
        except Exception as exc:  # noqa: BLE001
            raise ValidationFailureError(f"Invalid candidate dependencies permissions: {exc}") from exc
        if dep_errors:
            raise ValidationFailureError("Invalid candidate dependencies: " + "; ".join(dep_errors))
        candidate["dependencies"] = normalized_deps
        test_cases = list(test_cases if test_cases is not None else (candidate.get("test_cases") or []))
        if len(test_cases) > 50:
            raise ValidationFailureError("At most 50 test cases may be supplied at staging.")
        for idx, case in enumerate(test_cases, start=1):
            if not isinstance(case, dict):
                raise ValidationFailureError(f"Test case {idx} must be an object.")
            if "input" in case and not isinstance(case["input"], dict):
                raise ValidationFailureError(f"Test case {idx} input must be an object.")
        # Producer-supplied test cases are staged as inputs only; the queue never
        # trusts self-reported verification verdicts. Strip any such fields.
        clean_cases: list[dict[str, Any]] = []
        for case in test_cases:
            clean_cases.append(
                {
                    key: value
                    for key, value in case.items()
                    if key not in {"passed", "status", "verification_run_id", "verified", "self_reported"}
                }
            )
        test_cases = clean_cases
        policy = dict(policy or {})
        if not isinstance(policy.get("run_benchmark", True), bool):
            raise ValidationFailureError("policy.run_benchmark must be a boolean.")
        try:
            serialized = json.dumps(candidate, sort_keys=True, separators=(",", ":"), default=str)
        except Exception as exc:  # noqa: BLE001
            raise ValidationFailureError(f"Candidate is not JSON serializable: {exc}") from exc
        if len(serialized.encode("utf-8")) > 400_000:
            raise ValidationFailureError("Candidate payload exceeds the 400KB staging limit.")
        candidate_hash = canonical_hash(candidate)
        key = (idempotency_key or "").strip() or hashlib.sha256(
            json.dumps(
                {
                    "tenant": principal.tenant_id,
                    "source_type": source_norm,
                    "source_identity": source_identity.strip(),
                    "candidate_hash": candidate_hash,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        if len(key) > 200:
            raise ValidationFailureError("idempotency_key is limited to 200 characters.")
        request_binding = {
            "candidate_hash": candidate_hash,
            "source_type": source_norm,
            "source_identity": source_identity.strip(),
            "test_cases_hash": canonical_hash(test_cases),
            "policy_hash": canonical_hash(policy),
        }
        existing = db.scalar(
            select(Mission30IngestionJob).where(
                Mission30IngestionJob.tenant_id == principal.tenant_id,
                Mission30IngestionJob.idempotency_key == key,
            )
        )
        if existing is not None:
            prior_binding = (existing.checkpoint or {}).get("request_binding") or {}
            if existing.candidate_hash != candidate_hash:
                raise ConflictError(
                    "idempotency_key was already used for a different candidate payload; refusing to overwrite."
                )
            if prior_binding and prior_binding != request_binding:
                raise ConflictError(
                    "idempotency_key was already used for a different staged ingestion request; "
                    "refusing to overwrite."
                )
            return {**serialize_ingestion_job(existing), "idempotent_replay": True}

        job = Mission30IngestionJob(
            tenant_id=principal.tenant_id,
            idempotency_key=key,
            source_type=source_norm,
            source_identity=source_identity.strip()[:240],
            candidate=candidate,
            candidate_hash=candidate_hash,
            test_cases=test_cases,
            policy=policy,
            status="queued",
            stage="queued",
            stages_completed=0,
            stages_total=len(STAGES),
            attempts=0,
            max_attempts=max(1, min(int(policy.get("max_attempts", 3)), 10)),
            available_at=utc_now(),
            checkpoint={"completed_stages": [], "request_binding": request_binding},
            created_by=principal.actor_id,
        )
        try:
            with db.begin_nested():
                db.add(job)
                db.flush()
        except IntegrityError:
            # A concurrent submission with the same idempotency key won the
            # unique-constraint race. Re-read the committed row and replay the
            # result instead of leaking a raw database integrity error.
            existing = db.scalar(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == key,
                )
            )
            if existing is None:
                raise ConflictError(
                    "Concurrent ingestion conflict for idempotency_key; retry the request."
                ) from None
            if existing.candidate_hash != candidate_hash:
                raise ConflictError(
                    "idempotency_key was already used for a different candidate payload; refusing to overwrite."
                ) from None
            return {**serialize_ingestion_job(existing), "idempotent_replay": True}
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.ingestion_submitted",
            resource_type="mission30_ingestion_job",
            resource_id=job.id,
            details={
                "source_type": job.source_type,
                "source": job.source_identity,
                "candidate_hash": job.candidate_hash,
                "has_test_cases": bool(test_cases),
                "executed_on_submit": False,
            },
        )
        return {**serialize_ingestion_job(job), "idempotent_replay": False}

    def update_test_cases(
        self,
        db: Session,
        *,
        principal: Principal,
        job_id: str,
        test_cases: list[dict[str, Any]],
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        job = self._get_job(db, principal, job_id)
        if job.status not in {"paused", "queued", "failed"}:
            raise ConflictError(f"Job in status '{job.status}' cannot accept new test cases.")
        if not isinstance(test_cases, list) or not test_cases or len(test_cases) > 50:
            raise ValidationFailureError("Provide between 1 and 50 independent test cases.")
        clean_cases: list[dict[str, Any]] = []
        for idx, case in enumerate(test_cases, start=1):
            if not isinstance(case, dict) or not isinstance(case.get("input", {}), dict):
                raise ValidationFailureError(f"Test case {idx} must be an object with an input object.")
            clean_cases.append(
                {
                    key: value
                    for key, value in case.items()
                    if key not in {"passed", "status", "verification_run_id", "verified", "self_reported"}
                }
            )
        job.test_cases = clean_cases
        job.status = "queued"
        job.available_at = utc_now()
        job.error_message = None
        job.finished_at = None
        job.attempts = 0
        job.checkpoint = {
            **(job.checkpoint or {}),
            "test_cases_updated_by": principal.actor_id,
        }
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.ingestion_test_cases_updated",
            resource_type="mission30_ingestion_job",
            resource_id=job.id,
            details={"test_case_count": len(test_cases), "requeued": True},
        )
        db.flush()
        return serialize_ingestion_job(job)

    # -------------------------------------------------------------- reads
    def _get_job(self, db: Session, principal: Principal, job_id: str) -> Mission30IngestionJob:
        job = db.get(Mission30IngestionJob, job_id)
        if job is None:
            raise NotFoundError(f"Ingestion job '{job_id}' not found.")
        require_tenant_match(principal, job.tenant_id)
        return job

    def get_job(self, db: Session, *, principal: Principal, job_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return serialize_ingestion_job(self._get_job(db, principal, job_id))

    def list_jobs(
        self,
        db: Session,
        *,
        principal: Principal,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(Mission30IngestionJob).where(Mission30IngestionJob.tenant_id == principal.tenant_id)
        if status:
            stmt = stmt.where(Mission30IngestionJob.status == status)
        rows = list(
            db.scalars(
                stmt.order_by(Mission30IngestionJob.created_at.desc()).limit(max(1, min(limit, 500)))
            )
        )
        return [serialize_ingestion_job(row) for row in rows]

    # ---------------------------------------------------------- recovery
    def recover_stale_jobs(
        self, db: Session, *, principal: Principal, now: Any = None
    ) -> list[dict[str, Any]]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        now = now or utc_now()
        recovered: list[dict[str, Any]] = []
        rows = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == principal.tenant_id,
                    Mission30IngestionJob.status == "processing",
                )
            )
        )
        for job in rows:
            expiry = as_utc(job.lease_expires_at)
            if expiry is not None and expiry > now:
                continue
            job.lease_owner = None
            job.lease_expires_at = None
            job.available_at = now
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.stage = "failed"
                job.finished_at = now
                job.error_message = "Worker lease expired; maximum attempts exhausted."
            else:
                job.status = "queued"
                job.stage = job.stage if job.stage != "processing" else "queued"
                job.error_message = "Worker lease expired; job recovered and requeued."
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.ingestion_lease_recovered",
                resource_type="mission30_ingestion_job",
                resource_id=job.id,
                outcome="failed" if job.status == "failed" else "success",
                details={"attempts": job.attempts, "checkpoint_stage": job.stage, "status": job.status},
            )
            recovered.append(serialize_ingestion_job(job))
        db.flush()
        return recovered

    def retry_job(self, db: Session, *, principal: Principal, job_id: str) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        job = self._get_job(db, principal, job_id)
        if job.status == "quarantined":
            raise ConflictError(
                "Quarantined imports must use Quarantine collaboration and full re-verification, not blind retry."
            )
        if job.status not in {"failed", "paused", "blocked_conflict"}:
            raise ConflictError(f"Job in status '{job.status}' is not retryable.")
        if not job.test_cases:
            raise ValidationFailureError("Attach independent test cases before retrying verification.")
        job.status = "queued"
        job.available_at = utc_now()
        job.error_message = None
        job.finished_at = None
        job.attempts = 0
        job.lease_owner = None
        job.lease_expires_at = None
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.ingestion_retried",
            resource_type="mission30_ingestion_job",
            resource_id=job.id,
            details={"checkpoint_stage": job.stage},
        )
        db.flush()
        return serialize_ingestion_job(job)

    # ---------------------------------------------------------- processing
    def process_next(
        self,
        db: Session,
        *,
        principal: Principal,
        limit: int = 1,
        recover_first: bool = True,
    ) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        if recover_first:
            self.recover_stale_jobs(db, principal=principal)
        processed: list[dict[str, Any]] = []
        for _ in range(max(1, min(limit, 20))):
            job = self._claim_next(db, principal)
            if job is None:
                break
            processed.append(self._run_claimed(db, principal=principal, job=job))
        return {"processed": processed, "count": len(processed)}

    def process_job(self, db: Session, *, principal: Principal, job_id: str) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        job = self._get_job(db, principal, job_id)
        if job.status == "processing":
            expiry = as_utc(job.lease_expires_at)
            if expiry is not None and expiry > utc_now():
                raise ConflictError("Job already has an active worker lease.")
            job.status = "queued"
            job.lease_owner = None
            job.lease_expires_at = None
        if job.status != "queued":
            raise ConflictError(f"Job in status '{job.status}' cannot be processed.")
        if as_utc(job.available_at) is not None and as_utc(job.available_at) > utc_now():
            raise ConflictError("Job is not yet available for processing.")
        return self._run_claimed(db, principal=principal, job=self._claim(db, job))

    def _claim_next(self, db: Session, principal: Principal) -> Mission30IngestionJob | None:
        now = utc_now()
        rows = list(
            db.scalars(
                select(Mission30IngestionJob)
                .where(
                    Mission30IngestionJob.tenant_id == principal.tenant_id,
                    Mission30IngestionJob.status == "queued",
                    Mission30IngestionJob.attempts < Mission30IngestionJob.max_attempts,
                )
                .order_by(Mission30IngestionJob.created_at.asc())
                .limit(20)
            )
        )
        for job in rows:
            available = as_utc(job.available_at)
            if available is not None and available > now:
                continue
            return self._claim(db, job)
        return None

    def _claim(self, db: Session, job: Mission30IngestionJob) -> Mission30IngestionJob:
        job.status = "processing"
        job.attempts += 1
        job.lease_owner = f"mission30-worker:{uuid.uuid4()}"
        job.lease_expires_at = utc_now() + timedelta(seconds=300)
        job.error_message = None
        job.finished_at = None
        db.flush()
        return job

    def _run_claimed(
        self, db: Session, *, principal: Principal, job: Mission30IngestionJob
    ) -> dict[str, Any]:
        try:
            self._run_job(db, principal=principal, job=job)
        except PermanentJobError as exc:
            job.status = "blocked_conflict"
            job.error_message = str(exc)[:2000]
            job.stage = "blocked"
            job.finished_at = utc_now()
            job.lease_owner = None
            job.lease_expires_at = None
            record_audit(
                db,
                tenant_id=job.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.ingestion_blocked",
                resource_type="mission30_ingestion_job",
                resource_id=job.id,
                outcome="blocked",
                details={"reason": job.error_message},
            )
            db.flush()
        except Exception as exc:  # noqa: BLE001 - durable retry/failure handling
            job.error_message = f"{type(exc).__name__}: {exc}"[:2000]
            job.lease_owner = None
            job.lease_expires_at = None
            if job.attempts < job.max_attempts:
                delay = min(300, 5 * (2 ** max(0, job.attempts - 1)))
                job.status = "queued"
                job.available_at = utc_now() + timedelta(seconds=delay)
                job.checkpoint = {
                    **(job.checkpoint or {}),
                    "last_error": job.error_message,
                    "retry_scheduled": True,
                }
                record_audit(
                    db,
                    tenant_id=job.tenant_id,
                    actor_id=principal.actor_id,
                    actor_type=principal.actor_type,
                    action="mission30.ingestion_retry_scheduled",
                    resource_type="mission30_ingestion_job",
                    resource_id=job.id,
                    outcome="failed",
                    details={"attempt": job.attempts, "error": job.error_message},
                )
            else:
                job.status = "failed"
                job.stage = "failed"
                job.finished_at = utc_now()
                record_audit(
                    db,
                    tenant_id=job.tenant_id,
                    actor_id=principal.actor_id,
                    actor_type=principal.actor_type,
                    action="mission30.ingestion_failed",
                    resource_type="mission30_ingestion_job",
                    resource_id=job.id,
                    outcome="failed",
                    details={"attempts": job.attempts, "error": job.error_message},
                )
            db.flush()
        else:
            job.lease_owner = None
            job.lease_expires_at = None
            db.flush()
        return serialize_ingestion_job(job)

    # -------------------------------------------------------- pipeline
    def _completed(self, job: Mission30IngestionJob) -> list[str]:
        cps = dict(job.checkpoint or {})
        return list(cps.get("completed_stages") or [])

    def _mark_stage(
        self, db: Session, job: Mission30IngestionJob, stage: str, extra: dict[str, Any] | None = None
    ) -> None:
        cps = dict(job.checkpoint or {})
        done = list(cps.get("completed_stages") or [])
        if stage not in done:
            done.append(stage)
        cps["completed_stages"] = done
        if extra:
            cps.update(extra)
        job.checkpoint = cps
        job.stage = stage
        job.stages_completed = min(len(done), job.stages_total)
        job.updated_at = utc_now()
        db.flush()

    def _run_job(self, db: Session, *, principal: Principal, job: Mission30IngestionJob) -> None:
        done = self._completed(job)
        if "stage_registry" not in done:
            self._stage_registry(db, principal=principal, job=job)
            if job.status == "paused":
                return
        if "dedup" not in done:
            self._stage_dedup(db, principal=principal, job=job)
        if "verify" not in done:
            self._stage_verify(db, principal=principal, job=job)
            if job.status == "paused":
                return
        if "benchmark" not in done:
            self._stage_benchmark(db, principal=principal, job=job)
        if "finalize" not in done:
            self._stage_finalize(db, principal=principal, job=job)

    def _stage_registry(self, db: Session, *, principal: Principal, job: Mission30IngestionJob) -> None:
        cps = dict(job.checkpoint or {})
        candidate = dict(job.candidate or {})
        tool_id = cps.get("tool_id") or job.tool_id
        tool = db.get(ToolRegistryRecord, tool_id) if tool_id else None
        if tool is None:
            existing = list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == job.tenant_id,
                        ToolRegistryRecord.namespace == candidate["namespace"],
                        ToolRegistryRecord.name == candidate["name"],
                    )
                )
            )
            for row in existing:
                if (row.runtime_requirements or {}).get("mission30_job_id") == job.id:
                    tool = row
                    break
        if tool is None:
            try:
                tool = self.registry_service.register_tool(
                    db,
                    principal=principal,
                    namespace=candidate["namespace"],
                    name=candidate["name"],
                    description=candidate["description"],
                    category=candidate["category"],
                    registry_scope=RegistryScope.PERSONAL,
                    source=_source_for(job.source_type),
                    version=candidate["version"],
                    input_schema=candidate.get("input_schema") or {"type": "object", "properties": {}},
                    output_schema=candidate.get("output_schema") or {"type": "object"},
                    source_code=candidate.get("source_code") if isinstance(candidate.get("source_code"), str) else None,
                    tags=[str(t) for t in (candidate.get("tags") or [])][:50],
                    dependencies=candidate.get("dependencies") or [],
                    permissions=candidate.get("permissions") or [],
                    license_spdx=str(candidate.get("license_spdx") or "UNLICENSED"),
                    origin_ref=str(candidate.get("origin_ref") or job.source_identity or ""),
                    trust_status=TrustStatus.UNTRUSTED,
                    canonical_id=candidate.get("canonical_id"),
                    source_repository=str(candidate.get("source_repository") or ""),
                    source_mcp_server=str(candidate.get("source_mcp_server") or ""),
                    original_tool_id=str(candidate.get("original_tool_id") or ""),
                    runtime_requirements={
                        **sanitize_runtime_requirements(candidate.get("runtime_requirements") or {}),
                        "mission30_job_id": job.id,
                        "mission30_candidate_hash": job.candidate_hash,
                        "source_type": job.source_type,
                        "source_identity": job.source_identity,
                    },
                    source_revision=str(candidate.get("source_revision") or ""),
                )
            except (ConflictError, ValidationFailureError) as exc:
                raise PermanentJobError(f"Registry staging failed: {exc.message}") from exc
            cps["tool_id"] = tool.id
            job.tool_id = tool.id
            job.checkpoint = cps
            db.flush()

        row = self.state_machine.latest_submission(db, tool)
        if row is None or tool.registry_scope == RegistryScope.PERSONAL.value:
            initial_status = (
                TemporaryRegistryStatus.PENDING_VERIFICATION.value
                if job.test_cases
                else TemporaryRegistryStatus.VERIFICATION_BLOCKED.value
            )
            try:
                submitted = self.state_machine.submit_to_temporary(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    status=initial_status,
                    reason=(
                        "Staged import queued for independent verification."
                        if job.test_cases
                        else "Awaiting independent test cases before verification."
                    ),
                    checkpoint_data={
                        "mission30_job_id": job.id,
                        "source_type": job.source_type,
                        "source_identity": job.source_identity,
                        "candidate_hash": job.candidate_hash,
                    },
                    job_id=job.id,
                )
            except ConflictError as exc:
                raise PermanentJobError(f"Temporary Registry routing conflict: {exc.message}") from exc
            job.submission_id = submitted["submission_id"]
            cps["submission_id"] = job.submission_id
        else:
            job.submission_id = row.id
            cps["submission_id"] = row.id
        self._mark_stage(
            db,
            job,
            "stage_registry",
            {
                "staged_tool": {
                    "tool_id": tool.id,
                    "submission_id": job.submission_id,
                    "executed": False,
                    "execution_status": tool.execution_status,
                }
            },
        )
        if not job.test_cases:
            job.status = "paused"
            job.stage = "awaiting_test_cases"
            job.error_message = "Independent test cases are required before verification."
            db.flush()

    def _stage_dedup(self, db: Session, *, principal: Principal, job: Mission30IngestionJob) -> None:
        tool = db.get(ToolRegistryRecord, job.tool_id or "")
        if tool is None:
            raise PermanentJobError("Staged tool is missing during duplicate analysis.")
        peers = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.id != tool.id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        canonical = (tool.canonical_id or f"{tool.namespace}.{tool.name}").lower()

        def rank(peer: ToolRegistryRecord) -> tuple[int, int, int, int]:
            peer_canon = (peer.canonical_id or f"{peer.namespace}.{peer.name}").lower()
            if peer_canon == canonical:
                group = 0
            elif peer.name == tool.name:
                group = 1
            elif peer.category == tool.category:
                group = 2
            else:
                group = 3
            return (group, 0 if peer.security_status == "verified" else 1, -int(peer.usage_count or 0), 0)

        peers.sort(key=rank)
        peers = [p for p in peers if rank(p)[0] <= 2][:25]
        relationships: list[dict[str, Any]] = []
        for peer in peers:
            result = self.dedup.compare_records(db, tool, peer, probe=False)
            if result["classification"] == "distinct":
                continue
            rel = self.dedup.persist_relationship(db, principal=principal, result=result)
            relationships.append(
                {
                    "relationship_id": rel.id if rel is not None else None,
                    "peer_tool_id": peer.id,
                    "peer_name": f"{peer.namespace}.{peer.name}",
                    "classification": result["classification"],
                    "similarity_score": result["similarity_score"],
                    "suggestion": result.get("suggestion", {}),
                }
            )
        relationships.sort(key=lambda item: float(item["similarity_score"]), reverse=True)
        self._mark_stage(
            db, job, "dedup", {"dedup": {"relationships": relationships[:10], "checked": len(peers)}}
        )

    def _stage_verify(self, db: Session, *, principal: Principal, job: Mission30IngestionJob) -> None:
        if not job.test_cases:
            job.status = "paused"
            job.stage = "awaiting_test_cases"
            job.error_message = "Independent test cases are required before verification."
            db.flush()
            return
        tool = db.get(ToolRegistryRecord, job.tool_id or "")
        if tool is None:
            raise PermanentJobError("Staged tool is missing during verification.")
        submission = db.get(TemporaryRegistry, job.submission_id or "")
        if submission is None:
            sub = self.state_machine.latest_submission(db, tool)
            if sub is None:
                raise PermanentJobError("Temporary Registry submission is missing for verification.")
            submission = sub
            job.submission_id = submission.id
        outcome: dict[str, Any] = {}
        if tool.registry_scope == RegistryScope.QUARANTINE.value or tool.trust_status in {
            TrustStatus.QUARANTINED.value,
            TrustStatus.REVOKED.value,
        }:
            outcome = {
                "passed": False,
                "outcome": "quarantine",
                "status": submission.status,
                "reason": submission.failure_reason or "Tool is already quarantined.",
            }
        elif (
            tool.registry_scope == RegistryScope.TEMPORARY.value
            and submission.status == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value
            and tool.trust_status in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value}
            and tool.test_status == "passed"
            and tool.security_status == "verified"
        ):
            last = (submission.checkpoint_data or {}).get("last_verification") or {}
            outcome = {
                "passed": True,
                "outcome": "passed",
                "verification_run_id": last.get("verification_run_id"),
                "status": submission.status,
                "resumed_existing_evidence": True,
            }
        else:
            if submission.status not in {TemporaryRegistryStatus.TESTING_IN_PROGRESS.value}:
                # If an earlier crashed worker left the tool in a state that
                # cannot be marked, verification itself will validate/reject.
                with contextlib.suppress(ConflictError):
                    self.state_machine.mark_testing(
                        db,
                        principal=principal,
                        tool_id=tool.id,
                        submission_id=submission.id,
                        job_id=job.id,
                    )
            result = self.state_machine.record_verification(
                db,
                principal=principal,
                submission_id=submission.id,
                test_cases=list(job.test_cases or []),
                suite_name=f"mission30_ingestion_{job.id[:8]}",
                job_id=job.id,
            )
            last = (result.get("checkpoint_data") or {}).get("last_verification") or {}
            run_id = last.get("verification_run_id")
            outcome = {
                "passed": result.get("registry") == RegistryScope.TEMPORARY.value
                and result.get("status") == TemporaryRegistryStatus.READY_FOR_PUBLICATION.value,
                "outcome": last.get("outcome") or "unknown",
                "verification_run_id": run_id,
                "status": result.get("status"),
                "registry": result.get("registry"),
                "reason": result.get("failure_reason") or "",
                "score": last.get("score", result.get("score")),
                "risk_level": last.get("risk_level"),
            }
        if outcome.get("verification_run_id"):
            job.verification_run_id = outcome["verification_run_id"]
        self._mark_stage(db, job, "verify", {"verification": outcome})

    def _stage_benchmark(self, db: Session, *, principal: Principal, job: Mission30IngestionJob) -> None:
        cps = dict(job.checkpoint or {})
        verification = dict(cps.get("verification") or {})
        if not verification.get("passed"):
            self._mark_stage(
                db, job, "benchmark", {"benchmark": {"skipped": True, "reason": "verification_failed"}}
            )
            return
        dedup_info = dict(cps.get("dedup") or {})
        peers = list(dedup_info.get("relationships") or [])
        if not peers or job.policy.get("run_benchmark") is False:
            self._mark_stage(
                db,
                job,
                "benchmark",
                {
                    "benchmark": {
                        "skipped": True,
                        "reason": (
                            "disabled_by_policy" if job.policy.get("run_benchmark") is False else "no_semantic_duplicate_candidates"
                        ),
                    }
                },
            )
            return
        tool_ids = [job.tool_id] + [p["peer_tool_id"] for p in peers[:3] if p.get("peer_tool_id")]
        try:
            run = self.benchmark.run_benchmark(
                db,
                principal=principal,
                tool_ids=tool_ids,
                test_cases=list(job.test_cases or []),
                suite_name=f"mission30_ingestion_{job.id[:8]}",
            )
            job.benchmark_run_id = run.id
            summary = {
                "skipped": False,
                "benchmark_run_id": run.id,
                "canonical_id": run.canonical_id,
                "winner_tool_id": run.winner_tool_id,
                "status": run.status,
                "recommendation": run.recommendation or {},
                "auto_activated": False,
            }
        except Exception as exc:  # noqa: BLE001 - benchmark evidence failure must not fake success
            self._mark_stage(
                db,
                job,
                "benchmark",
                {
                    "benchmark": {
                        "skipped": True,
                        "error": f"{type(exc).__name__}: {exc}"[:1000],
                        "note": "Verification passed; benchmark evidence unavailable and recorded honestly.",
                    }
                },
            )
            return
        self._mark_stage(db, job, "benchmark", {"benchmark": summary})

    def _stage_finalize(self, db: Session, *, principal: Principal, job: Mission30IngestionJob) -> None:
        cps = dict(job.checkpoint or {})
        verification = dict(cps.get("verification") or {})
        tool = db.get(ToolRegistryRecord, job.tool_id or "")
        if verification.get("passed"):
            job.status = "awaiting_publication"
            job.error_message = None
            job.checkpoint = {
                **cps,
                "completed_stages": list(dict.fromkeys([*(cps.get("completed_stages") or []), "finalize"])),
                "next_action": "explicit_admin_publication_approval_required",
            }
            job.stage = "finalized"
            job.stages_completed = job.stages_total
            job.finished_at = utc_now()
            record_audit(
                db,
                tenant_id=job.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.ingestion_ready_for_publication",
                resource_type="mission30_ingestion_job",
                resource_id=job.id,
                details={
                    "tool_id": job.tool_id,
                    "verification_run_id": job.verification_run_id,
                    "benchmark_run_id": job.benchmark_run_id,
                    "auto_published": False,
                },
            )
        else:
            job.status = "quarantined"
            job.error_message = verification.get("reason") or "Independent verification failed."
            job.checkpoint = {
                **cps,
                "completed_stages": list(dict.fromkeys([*(cps.get("completed_stages") or []), "finalize"])),
                "quarantine": {
                    "reason": job.error_message,
                    "tool_id": job.tool_id,
                    "verification_run_id": job.verification_run_id,
                },
            }
            job.stage = "finalized"
            job.stages_completed = job.stages_total
            job.finished_at = utc_now()
            if tool is not None and not db.scalar(
                select(Mission30QuarantineCollaboration).where(
                    Mission30QuarantineCollaboration.tenant_id == job.tenant_id,
                    Mission30QuarantineCollaboration.tool_id == tool.id,
                    Mission30QuarantineCollaboration.status.in_(["open", "in_review", "patch_proposed"]),
                )
            ):
                severity = "high" if verification.get("outcome") in {"blocked", "suspicious"} else "medium"
                db.add(
                    Mission30QuarantineCollaboration(
                        tenant_id=job.tenant_id,
                        tool_id=tool.id,
                        submission_id=job.submission_id,
                        title=f"Quarantine review: {tool.namespace}.{tool.name}",
                        description=job.error_message or "Independent verification failed.",
                        severity=severity,
                        status="open",
                        test_cases=list(job.test_cases or []),
                        created_by="mission30.orchestrator",
                    )
                )
            record_audit(
                db,
                tenant_id=job.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.ingestion_quarantined",
                resource_type="mission30_ingestion_job",
                resource_id=job.id,
                outcome="blocked",
                details={
                    "tool_id": job.tool_id,
                    "verification_run_id": job.verification_run_id,
                    "reason": job.error_message,
                },
            )
        db.flush()
