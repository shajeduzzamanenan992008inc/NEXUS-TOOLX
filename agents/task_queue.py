"""Bounded in-memory task queue with retry, cancellation and dead-letter handling.

Replaces the broken self-import compatibility stub. Persistent mission state
lives in the database (AutonomousMission/AutonomousMissionTask); this queue is
the execution-side scheduler used for bounded retries and failure isolation.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class QueuedTask:
    id: str
    payload: dict[str, Any]
    attempts: int = 0
    max_attempts: int = 3
    status: str = "pending"
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskQueueStats:
    pending: int = 0
    completed: int = 0
    failed: int = 0
    dead_letter: int = 0
    cancelled: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgentTaskQueue:
    def __init__(self, *, max_attempts: int = 3, dead_letter_limit: int = 100) -> None:
        self.max_attempts = max(1, max_attempts)
        self.dead_letter_limit = max(1, dead_letter_limit)
        self._tasks: dict[str, QueuedTask] = {}
        self._order: list[str] = []
        self._completed: list[dict[str, Any]] = []
        self._dead_letter: list[dict[str, Any]] = []
        self._stats = TaskQueueStats()

    def enqueue(self, task_id: str, payload: dict[str, Any], *, max_attempts: int | None = None) -> QueuedTask:
        if task_id in self._tasks:
            existing = self._tasks[task_id]
            existing.payload = dict(payload)
            return existing  # idempotent enqueue
        task = QueuedTask(
            id=task_id,
            payload=dict(payload),
            max_attempts=max_attempts or self.max_attempts,
        )
        self._tasks[task_id] = task
        self._order.append(task_id)
        self._stats.pending = len(self._pending())
        return task

    def cancel(self, task_id: str) -> bool:
        task = self._tasks.get(task_id)
        if task is None or task.status in {"completed", "dead_letter", "cancelled"}:
            return False
        task.status = "cancelled"
        self._stats.cancelled += 1
        self._stats.pending = len(self._pending())
        return True

    def _pending(self) -> list[QueuedTask]:
        return [self._tasks[i] for i in self._order if self._tasks[i].status == "pending"]

    def run_pending(self, handler: Callable[[dict[str, Any]], dict[str, Any]]) -> TaskQueueStats:
        for task in list(self._pending()):
            if task.status != "pending":
                continue
            while task.attempts < task.max_attempts:
                task.attempts += 1
                try:
                    result = handler(dict(task.payload))
                    task.status = "completed"
                    self._completed.append({"id": task.id, "attempts": task.attempts, "result": result})
                    self._stats.completed += 1
                    break
                except Exception as exc:  # noqa: BLE001
                    task.last_error = f"{type(exc).__name__}: {exc}"
                    if task.attempts >= task.max_attempts:
                        task.status = "dead_letter"
                        self._dead_letter.append(
                            {"id": task.id, "attempts": task.attempts, "error": task.last_error}
                        )
                        self._dead_letter = self._dead_letter[-self.dead_letter_limit :]
                        self._stats.dead_letter += 1
                        self._stats.failed += 1
        self._stats.pending = len(self._pending())
        return self._stats

    def dead_letters(self) -> list[dict[str, Any]]:
        return list(self._dead_letter)

    def completed(self) -> list[dict[str, Any]]:
        return list(self._completed)

    def stats(self) -> TaskQueueStats:
        self._stats.pending = len(self._pending())
        return self._stats
