"""Runtime telemetry, emergency shutdown flag, and cancellation registry."""

from __future__ import annotations

import threading
import time
from typing import Any

import psutil


class RuntimeMonitor:
    """Tracks active executions, cancellation tokens, and host health metrics."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._emergency_stop = False
        self._cancelled_ids: set[str] = set()
        self._active: dict[str, dict[str, Any]] = {}

    @property
    def emergency_stopped(self) -> bool:
        with self._lock:
            return self._emergency_stop

    def trigger_emergency_stop(self, reason: str = "operator_triggered") -> dict[str, Any]:
        with self._lock:
            self._emergency_stop = True
            active_count = len(self._active)
            for eid in self._active:
                self._cancelled_ids.add(eid)
        return {"emergency_stopped": True, "reason": reason, "active_cancelled": active_count}

    def clear_emergency_stop(self) -> dict[str, Any]:
        with self._lock:
            self._emergency_stop = False
            self._cancelled_ids.clear()
        return {"emergency_stopped": False}

    def register_execution(self, execution_id: str, kind: str, actor_id: str) -> None:
        with self._lock:
            self._active[execution_id] = {
                "kind": kind,
                "actor_id": actor_id,
                "started_at": time.time(),
            }

    def finish_execution(self, execution_id: str) -> None:
        with self._lock:
            self._active.pop(execution_id, None)
            self._cancelled_ids.discard(execution_id)

    def cancel_execution(self, execution_id: str) -> bool:
        with self._lock:
            if execution_id in self._active:
                self._cancelled_ids.add(execution_id)
                return True
            return False

    def is_cancelled(self, execution_id: str) -> bool:
        with self._lock:
            return self._emergency_stop or execution_id in self._cancelled_ids

    def snapshot(self) -> dict[str, Any]:
        proc = psutil.Process()
        mem = proc.memory_info()
        with self._lock:
            active_list = [{"id": k, **v} for k, v in self._active.items()]
            stopped = self._emergency_stop
        return {
            "emergency_stopped": stopped,
            "active_executions": len(active_list),
            "active": active_list,
            "process_memory_mb": round(mem.rss / (1024 * 1024), 2),
            "cpu_percent": psutil.cpu_percent(interval=None),
        }


runtime_monitor = RuntimeMonitor()
