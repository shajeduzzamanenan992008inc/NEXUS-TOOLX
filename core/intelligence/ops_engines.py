"""Engines #29 & #30 — Performance Intelligence & Recovery Intelligence."""

from __future__ import annotations

import math
import sqlite3
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from storage.models import ToolExecution, UsageMetric

_REQUIRED_BACKUP_TABLES = {"tenants", "users"}


def _sqlite_file_path(database_url: str) -> Path:
    return Path(database_url.removeprefix("sqlite:///")).resolve()


def _connect_sqlite(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    mode = "ro" if read_only else "rwc"
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode={mode}", uri=True, timeout=5.0)
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _check_backup_integrity(path: Path) -> dict[str, Any]:
    """Validate a SQLite backup file without modifying it."""
    try:
        conn = _connect_sqlite(path, read_only=True)
    except sqlite3.Error as exc:
        return {"ok": False, "reason": f"Cannot open backup file: {exc}"}
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        integrity_value = str(integrity[0]) if integrity else "unknown"
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        missing = sorted(_REQUIRED_BACKUP_TABLES - tables)
        ok = integrity_value == "ok" and not missing
        return {
            "ok": ok,
            "integrity": integrity_value,
            "tables": len(tables),
            "missing_required_tables": missing,
        }
    except sqlite3.Error as exc:
        return {"ok": False, "reason": f"Integrity check failed: {exc}"}
    finally:
        conn.close()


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
    """Engine #30 — Consistent SQLite snapshot backup/restore and recovery diagnostics.

    SQLite backups use the online backup API (consistent snapshot including WAL
    contents), are integrity-checked and validated for required tables. Restores are
    integrity-checked first, write through a temporary file, and can target an
    isolated path for recovery drills without touching the live database.
    """

    def verify_backup(self, backup_path: str) -> dict[str, Any]:
        src = Path(backup_path).resolve()
        if not src.exists():
            return {"ok": False, "reason": "Backup file not found."}
        result = _check_backup_integrity(src)
        result["backup_path"] = str(src)
        return result

    def create_backup(self, backup_dir: str | None = None) -> dict[str, Any]:
        settings = get_settings()
        if not settings.database_url.startswith("sqlite:///"):
            return {
                "supported_inline": False,
                "message": "For PostgreSQL backups, run pg_dump via scripts/backup.sh or scripts/backup.ps1.",
            }
        src = _sqlite_file_path(settings.database_url)
        if not src.exists():
            return {"created": False, "reason": "Database file does not exist yet."}
        out_dir = Path(backup_dir or settings.backup_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"nexus_toolx_{int(time.time())}_{time.time_ns() % 1_000_000:06d}.db"
        try:
            src_conn = _connect_sqlite(src, read_only=True)
            dest_conn = sqlite3.connect(str(dest))
            try:
                with dest_conn:
                    src_conn.backup(dest_conn)
            finally:
                dest_conn.close()
                src_conn.close()
        except sqlite3.Error as exc:
            dest.unlink(missing_ok=True)
            return {"created": False, "reason": f"Backup failed: {exc}"}
        verification = _check_backup_integrity(dest)
        if not verification.get("ok"):
            dest.unlink(missing_ok=True)
            return {"created": False, "reason": "Backup verification failed.", "verification": verification}
        return {
            "created": True,
            "backup_path": str(dest),
            "size_bytes": dest.stat().st_size,
            "verification": verification,
        }

    def restore_backup(self, backup_path: str, *, target_path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        settings = get_settings()
        if not settings.database_url.startswith("sqlite:///") and target_path is None:
            return {
                "supported_inline": False,
                "message": "For PostgreSQL restores, use pg_restore / psql with explicit operator confirmation.",
            }
        src = Path(backup_path).resolve()
        if not src.exists():
            return {"restored": False, "reason": "Backup file not found."}
        verification = _check_backup_integrity(src)
        if not verification.get("ok"):
            return {"restored": False, "reason": "Backup failed integrity validation.", "verification": verification}

        live_path = _sqlite_file_path(settings.database_url) if settings.database_url.startswith("sqlite:///") else None
        if target_path is not None:
            dest = Path(target_path).resolve()
            if dest == src:
                return {"restored": False, "reason": "Restore source and target are the same file."}
            if dest.exists() and not overwrite:
                return {"restored": False, "reason": "Target database already exists; pass overwrite=true to replace it."}
        else:
            if live_path is None:
                return {"restored": False, "reason": "No SQLite database configured for restore."}
            dest = live_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp: Path | None = None
        try:
            src_conn = _connect_sqlite(src, read_only=True)
            try:
                if target_path is None:
                    # Restore into the configured database through SQLite's online backup
                    # API; this is transactional and works while engine connections are open.
                    dest_conn = _connect_sqlite(dest)
                    try:
                        with dest_conn:
                            src_conn.backup(dest_conn)
                    finally:
                        dest_conn.close()
                else:
                    tmp = dest.with_name(f".{dest.name}.restore-{time.time_ns()}.tmp")
                    tmp_conn = sqlite3.connect(str(tmp))
                    try:
                        with tmp_conn:
                            src_conn.backup(tmp_conn)
                    finally:
                        tmp_conn.close()
                    tmp.replace(dest)
            finally:
                src_conn.close()
        except (sqlite3.Error, OSError) as exc:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
            return {"restored": False, "reason": f"Restore failed: {exc}"}
        final_check = _check_backup_integrity(dest)
        if not final_check.get("ok"):
            return {"restored": False, "reason": "Restored database failed integrity validation.", "verification": final_check}
        return {
            "restored": True,
            "database_path": str(dest),
            "size_bytes": dest.stat().st_size,
            "verification": final_check,
        }
