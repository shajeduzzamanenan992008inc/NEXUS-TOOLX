"""Engine #23 — Tool Composition Engine.

Validates DAG workflows (cycle detection, schema compatibility checks),
executes tools in topological order with input mapping, retries, failure
isolation, and persists execution history.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

from sqlalchemy.orm import Session

from core.errors import NotFoundError, ValidationFailureError
from core.types import Principal, utc_now
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.runtime.executor import SecureExecutionEngine
from storage.models import ToolRegistryRecord, Workflow, WorkflowExecution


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


class ToolCompositionEngine:
    """Validates and executes multi-tool DAG workflows."""

    def __init__(self) -> None:
        self.executor = SecureExecutionEngine()

    def validate_graph(self, db: Session, *, principal: Principal, steps: list[dict[str, Any]]) -> dict[str, Any]:
        if not steps:
            raise ValidationFailureError("Workflow must define at least one step.")
        step_ids = [s.get("id") for s in steps]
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

    def execute_workflow(
        self,
        db: Session,
        *,
        principal: Principal,
        workflow_id: str,
        input_payload: dict[str, Any],
        has_approval: bool = False,
    ) -> WorkflowExecution:
        require_scope(principal, "workflows:execute")
        wf = db.get(Workflow, workflow_id)
        if wf is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")
        require_tenant_match(principal, wf.tenant_id)

        steps = list((wf.graph_json or {}).get("steps", []))
        validation = self.validate_graph(db, principal=principal, steps=steps)
        by_id = {s["id"]: s for s in steps}

        ctx: dict[str, Any] = {"input": input_payload, "steps": {}}
        step_results: list[dict[str, Any]] = []
        started = time.perf_counter()
        status = "success"
        error_message: str | None = None

        for sid in validation["execution_order"]:
            step = by_id[sid]
            retries = min(max(int(step.get("retries", 0)), 0), 3)
            mapped_input = _resolve_ref(step.get("input_mapping") or {}, ctx)
            last_err: str | None = None
            step_ok = False
            step_out: Any = None
            for _attempt in range(retries + 1):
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
                except Exception as exc:
                    last_err = str(exc)

            step_results.append({"step_id": sid, "ok": step_ok, "output": step_out, "error": last_err})
            if not step_ok:
                status = "failed"
                error_message = f"Step '{sid}' failed: {last_err}"
                break
            ctx["steps"][sid] = step_out

        wf_exec = WorkflowExecution(
            tenant_id=principal.tenant_id,
            workflow_id=wf.id,
            actor_id=principal.actor_id,
            status=status,
            input_payload=input_payload,
            step_results=step_results,
            output_payload=ctx["steps"] if status == "success" else None,
            error_message=error_message,
            duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            finished_at=utc_now(),
        )
        db.add(wf_exec)
        db.flush()
        return wf_exec
