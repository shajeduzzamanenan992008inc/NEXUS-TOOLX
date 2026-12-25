"""Engine #26 — Verification Intelligence Engine.

Executes real test cases against tools (native or sandboxed), checks expected
keys/values, persists ToolTest & EvaluationRun rows, and advances trust status
only when all tests genuinely pass.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session

from core.errors import NotFoundError
from core.types import Principal, TrustStatus
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.runtime.executor import SecureExecutionEngine
from storage.models import EvaluationRun, ToolRegistryRecord, ToolTest


class VerificationIntelligenceEngine:
    """Runs deterministic test suites and comparative evaluation runs."""

    def __init__(self) -> None:
        self.executor = SecureExecutionEngine()

    def verify_tool(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        test_cases: list[dict[str, Any]],
        suite_name: str = "verification_suite",
    ) -> dict[str, Any]:
        require_scope(principal, "tools:test")
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        if tool.registry_scope != "global":
            require_tenant_match(principal, tool.tenant_id)

        started = time.perf_counter()
        passed = 0
        failed = 0
        case_results: list[dict[str, Any]] = []

        for idx, case in enumerate(test_cases, start=1):
            inp = case.get("input", {})
            expect_keys = case.get("expect_keys", [])
            expect_eq = case.get("expect_equals", {})
            try:
                ex = self.executor.execute_tool(
                    db,
                    principal=principal,
                    tool_id=tool.id,
                    params=inp,
                    has_approval=True,
                )
                ok = ex.status == "success"
                out = ex.output_payload or {}
                reason = ex.error_message or ""
                if ok:
                    for key in expect_keys:
                        if key not in out:
                            ok = False
                            reason = f"Missing expected key '{key}'."
                            break
                if ok:
                    for key, expected_val in expect_eq.items():
                        if out.get(key) != expected_val:
                            ok = False
                            reason = f"Expected {key}={expected_val!r}, got {out.get(key)!r}."
                            break
                if ok:
                    passed += 1
                else:
                    failed += 1
                case_results.append({"case": idx, "ok": ok, "reason": reason, "duration_ms": ex.duration_ms})
            except Exception as exc:
                failed += 1
                case_results.append({"case": idx, "ok": False, "reason": str(exc)})

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        all_ok = passed > 0 and failed == 0
        status = "passed" if all_ok else "failed"

        tool.test_status = status
        if all_ok and tool.trust_status in {TrustStatus.ANALYZED.value, TrustStatus.TESTED.value}:
            tool.trust_status = TrustStatus.VERIFIED.value

        test_rec = ToolTest(
            tenant_id=principal.tenant_id,
            tool_id=tool.id,
            version=tool.version,
            test_suite=suite_name,
            status=status,
            passed_count=passed,
            failed_count=failed,
            duration_ms=duration_ms,
            details={"cases": case_results},
        )
        db.add(test_rec)

        score = round(passed / max(passed + failed, 1), 4)
        eval_run = EvaluationRun(
            tenant_id=principal.tenant_id,
            target_type="tool",
            target_id=tool.id,
            suite_name=suite_name,
            status=status,
            score=score,
            metrics={"passed": passed, "failed": failed, "duration_ms": duration_ms},
        )
        db.add(eval_run)
        db.flush()
        return {
            "tool_id": tool.id,
            "trust_status": tool.trust_status,
            "status": status,
            "score": score,
            "passed": passed,
            "failed": failed,
            "duration_ms": duration_ms,
            "cases": case_results,
            "evaluation_run_id": eval_run.id,
        }
