"""Engine #23 — Tool Composition Engine.

Validates DAG workflows (cycle detection, schema compatibility checks),
executes tools in topological levels with input mapping, conditional
branching, bounded parallel execution of independent steps, retries,
failure isolation, human approval gates, cancellation/timeout enforcement,
and persisted execution history.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ApprovalRequiredError, NotFoundError, ValidationFailureError
from core.types import Principal, utc_now
from execution.monitoring.monitor import runtime_monitor
from execution.permissions.approvals import has_approved_request
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.runtime.executor import SecureExecutionEngine
from storage.database import session_scope
from storage.models import ToolRegistryRecord, Workflow, WorkflowExecution

_CONDITION_RE = re.compile(r"^\s*(\$\S+)\s*(==|!=|>=|<=|>|<|not\s+in|in)\s*(.+?)\s*$")


def _resolve_ref(expr: Any, context: dict[str, Any]) -> Any:
    """Resolve simple dotted references like '$input.text' or '$steps.s1.words'."""
    if isinstance(expr, str) and expr.startswith("$"):
        parts = expr[1:].split(".")
        curr: Any = context
        for part in parts:
            if isinstance(curr, dict) and part in curr:
                curr = curr[part]
            else:
                return None
        return curr
    if isinstance(expr, dict):
        return {k: _resolve_ref(v, context) for k, v in expr.items()}
    if isinstance(expr, list):
        return [_resolve_ref(v, context) for v in expr]
    return expr


def _parse_literal(raw: str, context: dict[str, Any]) -> Any:
    raw = raw.strip()
    if raw.startswith("$"):
        return _resolve_ref(raw, context)
    low = raw.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in {"null", "none"}:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
            return raw[1:-1]
        return raw


def _evaluate_condition(expr: Any, context: dict[str, Any]) -> bool:
    """Evaluate a restricted, non-eval condition such as ``$steps.s1.words > 0``."""
    if expr is None or str(expr).strip() == "":
        return True
    match = _CONDITION_RE.match(str(expr))
    if not match:
        raise ValidationFailureError(f"Unsupported workflow condition expression: {expr!r}")
    left = _resolve_ref(match.group(1), context)
    op = re.sub(r"\s+", " ", match.group(2))
    right = _parse_literal(match.group(3), context)
    try:
        if op == "==":
            return bool(left == right)
        if op == "!=":
            return bool(left != right)
        if op == ">":
            return bool(left > right)
        if op == ">=":
            return bool(left >= right)
        if op == "<":
            return bool(left < right)
        if op == "<=":
            return bool(left <= right)
        if op == "in":
            return bool(left in right)
        if op == "not in":
            return bool(left not in right)
    except TypeError:
        return False
    return False


class ToolCompositionEngine:
    """Validates and executes multi-tool DAG workflows."""

    def __init__(self) -> None:
        self.executor = SecureExecutionEngine()

    def validate_graph(self, db: Session, *, principal: Principal, steps: list[dict[str, Any]]) -> dict[str, Any]:
        if not steps:
            raise ValidationFailureError("Workflow must define at least one step.")
        step_ids = [s.get("id") for s in steps]
        if any(not sid for sid in step_ids):
            raise ValidationFailureError("Every workflow step must define an 'id'.")
        if len(step_ids) != len(set(step_ids)):
            raise ValidationFailureError("Workflow step IDs must be unique.")

        by_id = {s["id"]: s for s in steps}
        indegree = {sid: 0 for sid in step_ids}
        adj: dict[str, list[str]] = {sid: [] for sid in step_ids}
        schema_warnings: list[str] = []

        for step in steps:
            tool = db.get(ToolRegistryRecord, step.get("tool_id", ""))
            if tool is None:
                raise ValidationFailureError(f"Step '{step['id']}' references unknown tool '{step.get('tool_id')}'.")
            if tool.registry_scope != "global":
                require_tenant_match(principal, tool.tenant_id)
            deps = step.get("depends_on", []) or []
            for d in deps:
                if d not in by_id:
                    raise ValidationFailureError(f"Step '{step['id']}' depends on unknown step '{d}'.")
                adj[d].append(step["id"])
                indegree[step["id"]] += 1

            condition = str(step.get("when"))
            if step.get("when") is not None and (
                len(condition) > 1024 or not _CONDITION_RE.match(condition)
            ):
                raise ValidationFailureError(
                    f"Step '{step['id']}' has unsupported condition expression: {step.get('when')!r}"
                )
            if step.get("on_error", "stop") not in {"stop", "continue"}:
                raise ValidationFailureError(f"Step '{step['id']}' on_error must be 'stop' or 'continue'.")

            # Verify mapped inputs cover required keys of the tool's input schema.
            required = set((tool.input_schema or {}).get("required", []))
            provided = set((step.get("input_mapping") or {}).keys())
            missing = required - provided
            if missing:
                schema_warnings.append(f"Step '{step['id']}' may be missing required input(s): {sorted(missing)}.")

        # Kahn's topological sort for DAG cycle detection.
        queue = deque([sid for sid, deg in indegree.items() if deg == 0])
        order: list[str] = []
        while queue:
            curr = queue.popleft()
            order.append(curr)
            for nxt in adj[curr]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)

        if len(order) != len(steps):
            raise ValidationFailureError("Workflow graph contains a cycle and cannot execute.")

        return {
            "valid": len(schema_warnings) == 0,
            "execution_order": order,
            "schema_warnings": schema_warnings,
        }

    def create_workflow(
        self,
        db: Session,
        *,
        principal: Principal,
        name: str,
        description: str,
        steps: list[dict[str, Any]],
    ) -> tuple[Workflow, dict[str, Any]]:
        require_scope(principal, "workflows:write")
        validation = self.validate_graph(db, principal=principal, steps=steps)
        wf = Workflow(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            name=name.strip(),
            description=description.strip(),
            graph_json={"steps": steps, "execution_order": validation["execution_order"]},
            validation_status="valid" if validation["valid"] else "warning",
            created_by=principal.actor_id,
        )
        db.add(wf)
        db.flush()
        return wf, validation

    @staticmethod
    def _levels(steps: list[dict[str, Any]], order: list[str]) -> list[list[str]]:
        by_id = {s["id"]: s for s in steps}
        depth: dict[str, int] = {}
        for sid in order:
            deps = by_id[sid].get("depends_on") or []
            depth[sid] = 0 if not deps else 1 + max(depth[d] for d in deps)
        levels: dict[int, list[str]] = {}
        for sid in order:
            levels.setdefault(depth[sid], []).append(sid)
        return [levels[k] for k in sorted(levels)]

    @staticmethod
    def _has_approval(db: Session, principal: Principal, workflow_id: str) -> bool:
        # Only a persisted, admin/operator-approved ApprovalRequest grants approval.
        return has_approved_request(
            db,
            tenant_id=principal.tenant_id,
            action_type="workflow_execute",
            target_type="workflow",
            target_id=workflow_id,
            requested_by=principal.actor_id,
        )

    @staticmethod
    def _has_tool_approval(db: Session, principal: Principal, tool_id: str) -> bool:
        return has_approved_request(
            db,
            tenant_id=principal.tenant_id,
            action_type="tool_execute",
            target_type="tool",
            target_id=tool_id,
            requested_by=principal.actor_id,
        )

    def _run_step(
        self,
        db: Session,
        principal: Principal,
        step: dict[str, Any],
        context: dict[str, Any],
        *,
        has_approval: bool,
        exec_id: str,
        started: float,
        max_timeout: float,
    ) -> dict[str, Any]:
        sid = step["id"]
        retries = min(max(int(step.get("retries", 0)), 0), 3)
        mapped_input = _resolve_ref(step.get("input_mapping") or {}, context)
        last_err: str | None = None
        step_ok = False
        step_out: Any = None
        attempts = 0
        for attempt in range(retries + 1):
            attempts = attempt + 1
            if runtime_monitor.is_cancelled(exec_id) or runtime_monitor.emergency_stopped:
                return {"step_id": sid, "ok": False, "skipped": False, "output": None, "error": "cancelled", "attempts": attempts}
            if (time.perf_counter() - started) > max_timeout:
                return {"step_id": sid, "ok": False, "skipped": False, "output": None, "error": "workflow_timeout", "attempts": attempts}
            try:
                ex = self.executor.execute_tool(
                    db,
                    principal=principal,
                    tool_id=step["tool_id"],
                    params=mapped_input if isinstance(mapped_input, dict) else {},
                    has_approval=has_approval,
                )
                if ex.status == "success":
                    step_ok = True
                    step_out = ex.output_payload
                    break
                last_err = ex.error_message or ex.status
            except Exception as exc:  # noqa: BLE001 - captured into step history
                last_err = f"{type(exc).__name__}: {exc}"
        return {
            "step_id": sid,
            "ok": step_ok,
            "skipped": False,
            "output": step_out,
            "error": None if step_ok else last_err,
            "attempts": attempts,
        }

    def _run_step_isolated(
        self,
        principal: Principal,
        step: dict[str, Any],
        context: dict[str, Any],
        *,
        has_approval: bool,
        exec_id: str,
        started: float,
        max_timeout: float,
    ) -> dict[str, Any]:
        with session_scope() as db:
            return self._run_step(
                db,
                principal,
                step,
                context,
                has_approval=has_approval,
                exec_id=exec_id,
                started=started,
                max_timeout=max_timeout,
            )

    def execute_workflow(
        self,
        db: Session,
        *,
        principal: Principal,
        workflow_id: str,
        input_payload: dict[str, Any],
    ) -> WorkflowExecution:
        require_scope(principal, "workflows:execute")
        wf = db.get(Workflow, workflow_id)
        if wf is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")
        require_tenant_match(principal, wf.tenant_id)

        steps = list((wf.graph_json or {}).get("steps", []))
        validation = self.validate_graph(db, principal=principal, steps=steps)
        steps_by_id = {s["id"]: s for s in steps}

        requires_approval = any(bool(s.get("requires_approval")) for s in steps)
        approval_granted = self._has_approval(db, principal, wf.id)
        if requires_approval and not approval_granted:
            raise ApprovalRequiredError(
                f"Workflow '{wf.name}' requires human approval before execution.",
                details={"workflow_id": wf.id, "action_type": "workflow_execute"},
            )

        settings = get_settings()
        max_timeout = settings.max_workflow_timeout_seconds
        ctx: dict[str, Any] = {"input": input_payload, "steps": {}}
        step_results: list[dict[str, Any]] = []
        started = time.perf_counter()
        status = "success"
        error_message: str | None = None
        had_continued_error = False

        # Per-step execution approval: workflow approval or a specific approved tool request.
        step_tool_approval = {
            sid: approval_granted or self._has_tool_approval(db, principal, str(step.get("tool_id", "")))
            for sid, step in steps_by_id.items()
        }

        exec_id = f"wf_{uuid.uuid4().hex[:12]}"
        runtime_monitor.register_execution(exec_id, "workflow", principal.actor_id)
        try:
            for level in self._levels(steps, validation["execution_order"]):
                if runtime_monitor.is_cancelled(exec_id) or runtime_monitor.emergency_stopped:
                    status = "cancelled"
                    error_message = "Workflow cancelled or emergency stop active."
                    break
                if (time.perf_counter() - started) > max_timeout:
                    status = "failed"
                    error_message = f"Workflow exceeded timeout ({max_timeout}s)."
                    break

                runnable: list[str] = []
                for sid in level:
                    step = steps_by_id[sid]
                    try:
                        if not _evaluate_condition(step.get("when"), ctx):
                            step_results.append(
                                {
                                    "step_id": sid,
                                    "ok": True,
                                    "skipped": True,
                                    "reason": "condition_false",
                                    "output": None,
                                    "error": None,
                                }
                            )
                            ctx["steps"][sid] = None
                            continue
                    except ValidationFailureError as exc:
                        step_results.append(
                            {"step_id": sid, "ok": False, "skipped": False, "output": None, "error": str(exc)}
                        )
                        had_continued_error = True
                        if step.get("on_error", "stop") != "continue":
                            status = "failed"
                            error_message = f"Step '{sid}' condition error: {exc}"
                            break
                        ctx["steps"][sid] = None
                        continue
                    runnable.append(sid)
                if status == "failed":
                    break

                if not runnable:
                    continue

                if len(runnable) == 1:
                    outcomes = [
                        self._run_step(
                            db,
                            principal,
                            steps_by_id[runnable[0]],
                            ctx,
                            has_approval=step_tool_approval[runnable[0]],
                            exec_id=exec_id,
                            started=started,
                            max_timeout=max_timeout,
                        )
                    ]
                else:
                    # Release any pending writes before independent steps open their own sessions.
                    db.commit()
                    with ThreadPoolExecutor(max_workers=min(4, len(runnable))) as pool:
                        futures = [
                            pool.submit(
                                self._run_step_isolated,
                                principal,
                                steps_by_id[sid],
                                {**ctx, "steps": dict(ctx["steps"])},
                                has_approval=step_tool_approval[sid],
                                exec_id=exec_id,
                                started=started,
                                max_timeout=max_timeout,
                            )
                            for sid in runnable
                        ]
                        outcomes = [f.result() for f in futures]
                    outcome_by_sid = {o["step_id"]: o for o in outcomes}
                    outcomes = [outcome_by_sid[sid] for sid in runnable]

                for outcome in outcomes:
                    step_results.append(outcome)
                    sid = outcome["step_id"]
                    if outcome["ok"]:
                        ctx["steps"][sid] = outcome["output"]
                        continue
                    had_continued_error = True
                    if steps_by_id[sid].get("on_error", "stop") == "continue":
                        ctx["steps"][sid] = None
                        continue
                    status = "failed"
                    error_message = f"Step '{sid}' failed: {outcome['error']}"
                    break
                if status == "failed":
                    break

            if status == "success" and had_continued_error:
                status = "partial"
                error_message = "One or more steps failed but were allowed to continue."
        finally:
            runtime_monitor.finish_execution(exec_id)

        wf_exec = WorkflowExecution(
            id=str(uuid.uuid4()),
            tenant_id=principal.tenant_id,
            workflow_id=wf.id,
            actor_id=principal.actor_id,
            status=status,
            input_payload=input_payload,
            step_results=step_results,
            output_payload=ctx["steps"] if status in {"success", "partial"} else None,
            error_message=error_message,
            duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            finished_at=utc_now(),
        )
        db.add(wf_exec)
        db.flush()
        return wf_exec
