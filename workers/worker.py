"""Persistent background job processor with retry bounds and graceful shutdown."""

from __future__ import annotations

import contextlib
import logging
import signal
import threading
from typing import Any

from sqlalchemy import select

from core.intelligence.learning_engine import LearningIntelligenceEngine
from core.intelligence.ops_engines import RecoveryIntelligenceEngine
from core.types import AutonomyLevel, Principal, UserRole, utc_now
from storage.database import session_scope
from storage.models import BackgroundJob

logger = logging.getLogger("nexus.worker")


def enqueue_job(tenant_id: str, job_type: str, payload: dict[str, Any] | None = None) -> str:
    with session_scope() as db:
        job = BackgroundJob(
            tenant_id=tenant_id,
            job_type=job_type,
            status="queued",
            payload=payload or {},
        )
        db.add(job)
        db.flush()
        return job.id


def process_one_job() -> dict[str, Any] | None:
    """Claim and process a single queued background job."""
    with session_scope() as db:
        job = db.scalar(
            select(BackgroundJob)
            .where(BackgroundJob.status == "queued")
            .order_by(BackgroundJob.created_at.asc())
            .limit(1)
        )
        if job is None:
            return None

        job.status = "running"
        job.attempts += 1
        job.started_at = utc_now()
        db.flush()

        try:
            result: dict[str, Any]
            if job.job_type == "generate_improvement_proposals":
                principal = Principal(
                    actor_id="worker",
                    actor_type="system",
                    tenant_id=job.tenant_id,
                    role=UserRole.OPERATOR,
                    scopes=["improvements:propose"],
                    autonomy_level=AutonomyLevel.L3,
                )
                props = LearningIntelligenceEngine().generate_proposals_from_metrics(db, principal=principal)
                result = {"proposals_created": len(props)}
            elif job.job_type == "database_backup":
                result = RecoveryIntelligenceEngine().create_backup()
            elif job.job_type == "noop_healthcheck":
                result = {"ok": True, "echo": job.payload}
            else:
                raise ValueError(f"Unknown background job_type: {job.job_type}")

            job.status = "completed"
            job.result = result
            job.error_message = None
            job.finished_at = utc_now()
        except Exception as exc:
            job.error_message = f"{type(exc).__name__}: {exc}"
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.finished_at = utc_now()
            else:
                job.status = "queued"

        db.flush()
        return {"id": job.id, "job_type": job.job_type, "status": job.status, "attempts": job.attempts, "result": job.result, "error": job.error_message}


def run_worker_loop(
    poll_seconds: float = 2.0,
    *,
    stop_event: threading.Event | None = None,
    max_iterations: int | None = None,
) -> None:
    """Process queued jobs until SIGTERM/SIGINT, stop_event, or max_iterations.

    SIGTERM/SIGINT set a stop flag; the current job completes, then the loop exits
    cleanly (graceful shutdown for container orchestration).
    """
    stop = stop_event or threading.Event()
    previous_handlers: dict[int, Any] = {}
    is_main = threading.current_thread() is threading.main_thread()

    def _request_stop(signum: int, _frame: Any) -> None:
        logger.info("Shutdown signal received; worker will stop after the current job.", extra={"structured": {"signal": signum}})
        stop.set()

    if is_main:
        for sig in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(ValueError, OSError):
                previous_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _request_stop)

    logger.info("NEXUS TOOLX background worker started.")
    iterations = 0
    try:
        while not stop.is_set():
            try:
                res = process_one_job()
                if res is None:
                    stop.wait(poll_seconds)
                else:
                    logger.info("Processed job", extra={"structured": res})
            except KeyboardInterrupt:
                stop.set()
            except Exception:
                logger.exception("Worker loop encountered an unexpected error.")
                stop.wait(poll_seconds)
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                break
    finally:
        if is_main:
            for sig, handler in previous_handlers.items():
                with contextlib.suppress(ValueError, OSError):
                    signal.signal(sig, handler)
        logger.info("NEXUS TOOLX background worker stopped.", extra={"structured": {"processed_iterations": iterations}})
