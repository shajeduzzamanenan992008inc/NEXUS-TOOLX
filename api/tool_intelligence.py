"""Mission 27 authenticated API: Autonomous Tool Intelligence.

Exposes capability detection, generation, agent delegation, independent
verification, harvesting, semantic deduplication, benchmarking, lifecycle
staging, selection/activation/rollback and the platform event outbox.

All read endpoints require ``tools:read`` (plus ``evaluations:read`` where
relevant via the engines); mutations require the engine-specific scope
(``tools:create``, ``tools:test``, ``tools:manage``). Activation and rollback
are restricted to admin/operator roles with ``tools:manage``. Every request is
tenant-scoped, audited by the underlying engines and rate-limited per
authenticated principal.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.deps import get_current_principal
from api.schemas import (
    ToolIntelligenceActivateRequest,
    ToolIntelligenceBenchmarkRequest,
    ToolIntelligenceCapabilityRequest,
    ToolIntelligenceDedupCompareRequest,
    ToolIntelligenceDedupScanRequest,
    ToolIntelligenceDelegationCreateRequest,
    ToolIntelligenceDelegationSimulateRequest,
    ToolIntelligenceDelegationSubmitRequest,
    ToolIntelligenceGenerateRequest,
    ToolIntelligenceHarvestRequest,
    ToolIntelligenceProcessEventsRequest,
    ToolIntelligenceRecommendRequest,
    ToolIntelligenceRollbackRequest,
    ToolIntelligenceStageVersionRequest,
    ToolIntelligenceVerifyRequest,
)
from core.config import get_settings
from core.errors import BudgetExceededError, ValidationFailureError
from core.types import Principal
from engines.tool_intelligence.benchmark import serialize_benchmark
from engines.tool_intelligence.capability import CapabilityDetector
from engines.tool_intelligence.dedup import SemanticDeduplicator
from engines.tool_intelligence.delegation import AgentDelegationService, serialize_delegation
from engines.tool_intelligence.engine import ToolIntelligenceEngine
from engines.tool_intelligence.generator import ToolGenerator, serialize_task
from engines.tool_intelligence.harvester import ToolHarvester
from engines.tool_intelligence.lifecycle import ToolLifecycleService
from engines.tool_intelligence.selection import SelectionEngine
from engines.tool_intelligence.verification import CandidateVerifier, serialize_verification
from storage.database import get_db

router = APIRouter(prefix="/tool-intelligence", tags=["tool-intelligence"])


class SlidingWindowRateLimiter:
    """In-process sliding-window rate limiter keyed by tenant+principal."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int) -> tuple[bool, int, float]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(0.0, self.window_seconds - (now - bucket[0]))
                return False, len(bucket), round(retry_after, 3)
            bucket.append(now)
            return True, len(bucket), 0.0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


tool_intelligence_rate_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    tool_intelligence_rate_limiter.reset()


def enforce_tool_intelligence_rate_limit(
    principal: Principal = Depends(get_current_principal),
) -> None:
    settings = get_settings()
    limit = max(1, int(settings.tool_intelligence_rate_limit_per_minute))
    key = f"{principal.tenant_id}:{principal.actor_id}"
    allowed, used, retry_after = tool_intelligence_rate_limiter.check(key, limit)
    if not allowed:
        raise BudgetExceededError(
            "Tool intelligence rate limit exceeded.",
            details={
                "limit_per_minute": limit,
                "window_seconds": tool_intelligence_rate_limiter.window_seconds,
                "retry_after_seconds": retry_after,
                "used": used,
            },
        )


# Engines are stateless coordinators; a single instance keeps rate/audit
# behaviour deterministic across requests.
intelligence_engine = ToolIntelligenceEngine()
capability_detector = CapabilityDetector()
generator = ToolGenerator()
delegation_service = AgentDelegationService()
verifier = CandidateVerifier()
harvester = ToolHarvester()
deduplicator = SemanticDeduplicator()
benchmark_engine = intelligence_engine.benchmark
lifecycle_service = ToolLifecycleService()
selection_engine = SelectionEngine()

router.dependencies.append(Depends(enforce_tool_intelligence_rate_limit))


# ------------------------------------------------------------------ read models
@router.get("/summary")
def tool_intelligence_summary(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return intelligence_engine.summary(db, principal=principal)


@router.get("/events")
def tool_intelligence_events(
    event_type: str | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": intelligence_engine.list_events(
            db, principal=principal, event_type=event_type, status=status, limit=limit
        )
    }


@router.post("/events/process")
def tool_intelligence_process_events(
    body: ToolIntelligenceProcessEventsRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return intelligence_engine.process_events(
        db, principal=principal, limit=body.limit, ignore_backoff=body.ignore_backoff
    )


# ----------------------------------------------------------- capability detect
@router.post("/capabilities/detect")
def tool_intelligence_detect_capability(
    body: ToolIntelligenceCapabilityRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return capability_detector.detect(
        db,
        principal=principal,
        capability=body.capability,
        objective=body.objective,
        category=body.category,
        min_relevance=body.min_relevance,
    )


# ----------------------------------------------------------------- generation
@router.post("/generations", status_code=201)
def tool_intelligence_generate(
    body: ToolIntelligenceGenerateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = generator.create_task(
        db,
        principal=principal,
        capability=body.capability,
        objective=body.objective,
        category=body.category,
        namespace=body.namespace,
        tool_name=body.tool_name,
        spec=body.spec,
        test_cases=body.test_cases,
        max_attempts=body.max_attempts,
        project_id=body.project_id,
        run_now=body.run_now,
    )
    attempts = generator.list_attempts(db, principal=principal, task_id=task.id)
    return serialize_task(task, attempts=attempts)


@router.get("/generations")
def tool_intelligence_list_generations(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": generator.list_tasks(db, principal=principal, status=status, limit=limit)
    }


@router.get("/generations/{task_id}")
def tool_intelligence_get_generation(
    task_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = generator.get_task(db, principal=principal, task_id=task_id)
    attempts = generator.list_attempts(db, principal=principal, task_id=task_id)
    return serialize_task(task, attempts=attempts)


@router.post("/generations/{task_id}/retry")
def tool_intelligence_retry_generation(
    task_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = generator.retry_task(db, principal=principal, task_id=task_id)
    attempts = generator.list_attempts(db, principal=principal, task_id=task.id)
    return serialize_task(task, attempts=attempts)


# ----------------------------------------------------------------- delegation
@router.post("/delegations", status_code=201)
def tool_intelligence_create_delegation(
    body: ToolIntelligenceDelegationCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    delegation = delegation_service.create_delegation(
        db,
        principal=principal,
        capability=body.capability,
        objective=body.objective,
        category=body.category,
        task_id=body.task_id,
        test_cases=body.test_cases,
        namespace=body.namespace,
        tool_name=body.tool_name,
        canonical_id=body.canonical_id,
        version=body.version,
        agent_id=body.agent_id,
        max_attempts=body.max_attempts,
        deadline_seconds=body.deadline_seconds,
    )
    return serialize_delegation(delegation)


@router.get("/delegations")
def tool_intelligence_list_delegations(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": delegation_service.list_delegations(
            db, principal=principal, status=status, limit=limit
        )
    }


@router.get("/delegations/{delegation_id}")
def tool_intelligence_get_delegation(
    delegation_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return serialize_delegation(
        delegation_service.get_delegation(db, principal=principal, delegation_id=delegation_id)
    )


@router.post("/delegations/{delegation_id}/submit")
def tool_intelligence_submit_delegation(
    delegation_id: str,
    body: ToolIntelligenceDelegationSubmitRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.response is not None:
        payload = body.response
    else:
        payload = {
            "protocol": body.protocol,
            "delegation_id": delegation_id,
            "candidate": body.candidate,
            "reported_tests": body.reported_tests,
        }
    delegation = delegation_service.submit_response(
        db, principal=principal, delegation_id=delegation_id, response_payload=payload
    )
    return serialize_delegation(delegation)


@router.post("/delegations/{delegation_id}/simulate")
def tool_intelligence_simulate_delegation(
    delegation_id: str,
    body: ToolIntelligenceDelegationSimulateRequest | None = None,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    delegation = delegation_service.simulate_local(
        db,
        principal=principal,
        delegation_id=delegation_id,
        candidate_override=body.candidate_override if body else None,
    )
    return serialize_delegation(delegation)


@router.post("/delegations/{delegation_id}/cancel")
def tool_intelligence_cancel_delegation(
    delegation_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return serialize_delegation(
        delegation_service.cancel_delegation(db, principal=principal, delegation_id=delegation_id)
    )


# --------------------------------------------------------------- verification
@router.post("/verifications", status_code=201)
def tool_intelligence_verify(
    body: ToolIntelligenceVerifyRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    run = verifier.verify_candidate(
        db,
        principal=principal,
        candidate=body.candidate,
        test_cases=body.test_cases,
        suite_name=body.suite_name,
        register=body.register_tool,
        subject_type=body.subject_type,
        subject_id=body.subject_id,
    )
    return serialize_verification(run)


@router.get("/verifications")
def tool_intelligence_list_verifications(
    status: str | None = None,
    tool_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": verifier.list_runs(
            db, principal=principal, status=status, tool_id=tool_id, limit=limit
        )
    }


@router.get("/verifications/{run_id}")
def tool_intelligence_get_verification(
    run_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    run = verifier.get_run(db, principal=principal, run_id=run_id)
    data = serialize_verification(run)
    data["findings"] = verifier.list_findings(
        db, principal=principal, verification_run_id=run.id
    )
    return data


# ------------------------------------------------------------------ harvesting
@router.post("/harvest")
def tool_intelligence_harvest(
    body: ToolIntelligenceHarvestRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return harvester.harvest(
        db,
        principal=principal,
        source=body.source,
        connection_name=body.connection_name,
        path=body.path,
        manifests=body.manifests,
        register=body.register_tool,
        agent_id=body.agent_id,
    )


@router.get("/harvest/events")
def tool_intelligence_harvest_events(
    source_type: str | None = None,
    tool_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": harvester.list_events(
            db, principal=principal, source_type=source_type, tool_id=tool_id, limit=limit
        )
    }


# --------------------------------------------------------------- deduplication
@router.post("/dedup/compare")
def tool_intelligence_dedup_compare(
    body: ToolIntelligenceDedupCompareRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return deduplicator.compare(
        db,
        principal=principal,
        tool_a_id=body.tool_a_id,
        tool_b_id=body.tool_b_id,
        probe=body.probe,
        probe_inputs=body.probe_inputs,
        persist=body.persist,
    )


@router.post("/dedup/scan")
def tool_intelligence_dedup_scan(
    body: ToolIntelligenceDedupScanRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return deduplicator.scan(
        db,
        principal=principal,
        tool_ids=body.tool_ids,
        canonical_id=body.canonical_id,
        probe=body.probe,
        probe_inputs=body.probe_inputs,
        persist=body.persist,
    )


@router.get("/dedup/relationships")
def tool_intelligence_dedup_relationships(
    classification: str | None = None,
    tool_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": deduplicator.list_relationships(
            db, principal=principal, classification=classification, tool_id=tool_id, limit=limit
        )
    }


# ----------------------------------------------------------------- benchmarking
@router.post("/benchmarks", status_code=201)
def tool_intelligence_benchmark(
    body: ToolIntelligenceBenchmarkRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    run = benchmark_engine.run_benchmark(
        db,
        principal=principal,
        canonical_id=body.canonical_id,
        tool_ids=body.tool_ids,
        test_cases=body.test_cases,
        suite_name=body.suite_name,
        runs=body.runs,
        weights=body.weights,
    )
    measurements = benchmark_engine.get_measurements(db, benchmark_run_id=run.id)
    return serialize_benchmark(run, measurements=measurements)


@router.get("/benchmarks")
def tool_intelligence_list_benchmarks(
    canonical_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    include_measurements: bool = False,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": benchmark_engine.list_runs(
            db,
            principal=principal,
            canonical_id=canonical_id,
            limit=limit,
            include_measurements=include_measurements,
        )
    }


@router.get("/benchmarks/{benchmark_id}")
def tool_intelligence_get_benchmark(
    benchmark_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    run = benchmark_engine.get_run(db, principal=principal, benchmark_run_id=benchmark_id)
    measurements = benchmark_engine.get_measurements(db, benchmark_run_id=run.id)
    return serialize_benchmark(run, measurements=measurements)


# -------------------------------------------------------------------- lifecycle
@router.post("/tools/{tool_id}/versions/stage")
def tool_intelligence_stage_version(
    tool_id: str,
    body: ToolIntelligenceStageVersionRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return lifecycle_service.stage_version(
            db,
            principal=principal,
            tool_id=tool_id,
            version=body.version,
            source_code=body.source_code,
            test_cases=body.test_cases,
            changelog=body.changelog,
            input_schema=body.input_schema,
            output_schema=body.output_schema,
            dependencies=body.dependencies,
            permissions=body.permissions,
            source_revision=body.source_revision,
            manifest=body.manifest,
        )
    except ValidationFailureError:
        # Preserve the rejection evidence (verification run + lifecycle event/audit)
        # before the dependency rolls the session back on error.
        db.commit()
        raise


@router.get("/lifecycle/events")
def tool_intelligence_lifecycle_events(
    tool_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "items": lifecycle_service.list_events(
            db, principal=principal, tool_id=tool_id, limit=limit
        )
    }


# -------------------------------------------------------------------- selection
@router.post("/selection/recommend")
def tool_intelligence_recommend(
    body: ToolIntelligenceRecommendRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return selection_engine.recommend(db, principal=principal, canonical_id=body.canonical_id)


@router.post("/selection/activate")
def tool_intelligence_activate(
    body: ToolIntelligenceActivateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return selection_engine.activate(
        db,
        principal=principal,
        tool_id=body.tool_id,
        version=body.version,
        reason=body.reason,
        approve_high_risk=body.approve_high_risk,
        benchmark_run_id=body.benchmark_run_id,
        manual_override=body.manual_override,
    )


@router.post("/selection/rollback")
def tool_intelligence_rollback(
    body: ToolIntelligenceRollbackRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return selection_engine.rollback(
        db,
        principal=principal,
        tool_id=body.tool_id,
        canonical_id=body.canonical_id,
        to_version=body.to_version,
        reason=body.reason,
    )


@router.get("/selection/history")
def tool_intelligence_selection_history(
    canonical_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return selection_engine.history(
        db, principal=principal, canonical_id=canonical_id, limit=limit
    )
