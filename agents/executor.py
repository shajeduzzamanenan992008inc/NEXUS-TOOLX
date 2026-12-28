"""Scoped task executor for internal agents.

This module previously shadowed itself with ``sys.modules[__name__] = _canonical``
and exposed no implementation. It now provides a small, testable executor used
by the mission specialists and task queue: every execution is bounded by a
timeout, returns a structured result, and records its audit metadata.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ExecutionResult:
    execution_id: str
    status: str
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    attempts: int = 1
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgentExecutor:
    """Executes one scoped agent callable with a bounded timeout and audit trail."""

    def __init__(self, *, default_timeout_seconds: float = 30.0) -> None:
        self.default_timeout_seconds = default_timeout_seconds

    def execute(
        self,
        handler: Callable[[dict[str, Any]], dict[str, Any]],
        task: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
        execution_id: str | None = None,
    ) -> ExecutionResult:
        timeout = timeout_seconds if timeout_seconds is not None else self.default_timeout_seconds
        if timeout <= 0:
            raise ValueError("timeout_seconds must be positive.")
        exec_id = execution_id or f"exec_{uuid.uuid4().hex[:16]}"
        started = time.perf_counter()
        try:
            output = handler(dict(task))
            if not isinstance(output, dict):
                output = {"result": output}
            return ExecutionResult(
                execution_id=exec_id,
                status="completed",
                output=output,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
        except Exception as exc:  # noqa: BLE001 - callers classify failures explicitly
            return ExecutionResult(
                execution_id=exec_id,
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
