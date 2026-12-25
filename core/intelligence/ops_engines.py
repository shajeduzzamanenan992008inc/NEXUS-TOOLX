"""Engines #29 & #30 — Performance Intelligence & Recovery Intelligence."""

from __future__ import annotations

import math
import shutil
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from storage.models import ToolExecution, UsageMetric


class PerformanceIntelligenceEngine:
    """Engine #29 — Computes real latency percentiles, throughput, and error rates."""

    def summary(self, db: Session, tenant_id: str) -> dict[str, Any]:
        execs = list(
            db.scalars(
                select(ToolExecution)
                .where(ToolExecution.tenant_id == tenant_id)
                .order_by(ToolExecution.started_at.desc())
                .limit(1000)
            )
        )
        latencies = sorted(e.duration_ms for e in execs if e.duration_ms is not None)
        failures = sum(1 for e in execs if e.status != "success")
        metrics_count = len(list(db.scalars(select(UsageMetric.id).where(UsageMetric.tenant_id == tenant_id).limit(2000))))

        def pct(p: float) -> float:
            if not latencies:
                return 0.0
            idx = min(len(latencies) - 1, max(0, int(math.floor(p * (len(latencies) - 1)))))
            return round(latencies[idx], 2)

        return {
            "sample_size": len(execs),
            "failure_count": failures,
            "error_rate": round(failures / len(execs), 4) if execs else 0.0,
            "p50_latency_ms": pct(0.5),
            "p95_latency_ms": pct(0.95),
            "max_latency_ms": round(max(latencies), 2) if latencies else 0.0,
            "metrics_records_sampled": metrics_count,
        }


class RecoveryIntelligenceEngine:
    """Engine #30 — Real SQLite snapshot backup/restore helpers and recovery diagnostics."""

    def create_backup(self, backup_dir: str = "./backups") -> dict[str, Any]:
        settings = get_settings()
        if not settings.database_url.startswith("sqlite:///"):
            return {
                "supported_inline": False,
                "message": "For PostgreSQL backups, run pg_dump via scripts/backup.sh or scripts/backup.ps1.",
            }
        src = Path(settings.database_url.removeprefix("sqlite:///")).resolve()
        if not src.exists():
            return {"created": False, "reason": "Database file does not exist yet."}
        out_dir = Path(backup_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"nexus_toolx_{int(time.time())}.db"
        shutil.copy2(src, dest)
        return {"created": True, "backup_path": str(dest), "size_bytes": dest.stat().st_size}

    def restore_backup(self, backup_path: str) -> dict[str, Any]:
        settings = get_settings()
        if not settings.database_url.startswith("sqlite:///"):
            return {
                "supported_inline": False,
                "message": "For PostgreSQL restores, use pg_restore / psql with explicit operator confirmation.",
            }
        src = Path(backup_path).resolve()
        if not src.exists():
            return {"restored": False, "reason": "Backup file not found."}
        dest = Path(settings.database_url.removeprefix("sqlite:///")).resolve()
        shutil.copy2(src, dest)
        return {"restored": True, "database_path": str(dest), "size_bytes": dest.stat().st_size}
