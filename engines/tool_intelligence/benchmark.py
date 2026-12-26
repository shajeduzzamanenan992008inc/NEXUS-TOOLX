"""Head-to-head tool benchmarking with a hard security eligibility gate.

Security is never traded for speed: any candidate that fails the independent
security gate is disqualified before execution and can never be recommended
(its composite score is zero and it cannot win regardless of latency).
Reliability below the configured minimum also disqualifies a candidate.
Among eligible verified candidates the best weighted composite is recommended;
the engine never auto-activates a tool.
"""

from __future__ import annotations

import time
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError, SecurityViolationError, ValidationFailureError
from core.types import Principal, TrustStatus, utc_now
from engines.tool_intelligence.common import (
    code_metrics,
    iso,
    mean,
    parse_weights,
    percentile,
)
from engines.tool_intelligence.events import event_bus
from engines.tool_storage.common import (
    contains_secret,
    normalize_dependencies,
    suspicious_markers,
)
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.sandbox.runner import execute_python_in_sandbox
from execution.sandbox.static_analyzer import analyze_python_code
from storage.models import (
    BenchmarkMeasurement,
    BenchmarkRun,
    EvaluationRun,
    ToolDependency,
    ToolRegistryRecord,
    ToolVersion,
    VerificationRun,
)


def serialize_benchmark(run: BenchmarkRun, *, measurements: list[BenchmarkMeasurement] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": run.id,
        "tenant_id": run.tenant_id,
        "canonical_id": run.canonical_id,
        "suite_name": run.suite_name,
        "status": run.status,
        "test_cases": run.test_cases or [],
        "runs": run.runs,
        "conditions": run.conditions or {},
        "weights": run.weights or {},
        "tool_ids": run.tool_ids or [],
        "results": run.results or [],
        "winner_tool_id": run.winner_tool_id,
        "recommendation": run.recommendation or {},
        "created_by": run.created_by,
        "created_at": iso(run.created_at),
        "finished_at": iso(run.finished_at),
    }
    if measurements is not None:
        data["measurements"] = [
            {
                "id": m.id,
                "tool_id": m.tool_id,
                "version": m.version,
                "category": m.category,
                "metric": m.metric,
                "value": m.value,
                "unit": m.unit,
                "details": m.details or {},
            }
            for m in measurements
        ]
    return data


class ToolBenchmarkEngine:
    def _active_version(self, db: Session, tool: ToolRegistryRecord) -> ToolVersion | None:
        version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        if version is None:
            version = db.scalar(
                select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()).limit(1)
            )
        return version

    def _resolve_tools(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_ids: list[str] | None,
        canonical_id: str | None,
    ) -> list[ToolRegistryRecord]:
        if tool_ids:
            tools: list[ToolRegistryRecord] = []
            seen: set[str] = set()
            for tool_id in tool_ids[:50]:
                tool = db.get(ToolRegistryRecord, tool_id)
                if tool is None or tool.tenant_id != principal.tenant_id:
                    raise NotFoundError(f"Tool '{tool_id}' not found.")
                if not tool.is_benchmark and tool.id not in seen:
                    tools.append(tool)
                    seen.add(tool.id)
            if canonical_id:
                tools = [t for t in tools if (t.canonical_id or f"{t.namespace}.{t.name}") == canonical_id]
            if not tools:
                raise NotFoundError("No benchmark-eligible tools matched the request.")
            return tools
        if canonical_id:
            stmt = select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == principal.tenant_id,
                ToolRegistryRecord.is_benchmark.is_(False),
                ToolRegistryRecord.canonical_id == canonical_id,
            )
            tools = list(db.scalars(stmt.order_by(ToolRegistryRecord.created_at.asc()).limit(50)))
            if not tools:
                raise NotFoundError(f"No tools found for canonical capability '{canonical_id}'.")
            return tools
        raise ValidationFailureError("tool_ids or canonical_id is required for benchmarking.")

    @staticmethod
    def _normalize_test_cases(test_cases: Any) -> list[dict[str, Any]]:
        if not isinstance(test_cases, list) or not test_cases:
            raise ValidationFailureError("At least one independent benchmark test case is required.")
        if len(test_cases) > 50:
            raise ValidationFailureError("Too many benchmark test cases (max 50).")
        normalized: list[dict[str, Any]] = []
        for idx, raw in enumerate(test_cases, start=1):
            if not isinstance(raw, dict):
                raise ValidationFailureError(f"Test case {idx} must be an object.")
            inp = raw.get("input", raw.get("params", {}))
            if not isinstance(inp, dict):
                raise ValidationFailureError(f"Test case {idx} input must be an object.")
            expected = raw.get("expect_equals") or {}
            if not isinstance(expected, dict):
                raise ValidationFailureError(f"Test case {idx} expect_equals must be an object.")
            expect_keys = raw.get("expect_keys") or []
            if not isinstance(expect_keys, list):
                raise ValidationFailureError(f"Test case {idx} expect_keys must be a list.")
            normalized.append(
                {
                    "case": idx,
                    "name": str(raw.get("name") or f"case_{idx}")[:80],
                    "input": inp,
                    "expect_keys": [str(k) for k in expect_keys[:50]],
                    "expect_equals": expected,
                }
            )
        return normalized

    def _security_gate(
        self,
        db: Session,
        *,
        tool: ToolRegistryRecord,
        version: ToolVersion | None,
        source_code: str | None,
    ) -> dict[str, Any]:
        settings = get_settings()
        findings: list[dict[str, Any]] = []
        reasons: list[str] = []

        def add(severity: str, rule: str, message: str) -> None:
            findings.append({"severity": severity, "rule": rule, "message": message})

        if tool.tenant_id == "" or tool.is_benchmark:
            add("high", "invalid_benchmark_subject", "Benchmark metadata records are not executable candidates.")
        if tool.is_revoked or tool.trust_status in {TrustStatus.REVOKED.value, TrustStatus.QUARANTINED.value}:
            add("critical", "revoked_or_quarantined", f"Tool trust status '{tool.trust_status}' is not eligible.")
        if tool.lifecycle_status == "archived":
            add("high", "archived_tool", "Archived implementations are retained for history and are not benchmarked.")
        if not source_code or not source_code.strip():
            add("high", "missing_source", "Tool has no reviewable source code for isolated benchmarking.")

        static_dict: dict[str, Any] = {"passed": False, "findings": [], "skipped": True}
        if source_code and source_code.strip():
            analysis = analyze_python_code(
                source_code,
                require_run_entrypoint=True,
                max_code_bytes=settings.tool_generation_max_code_bytes,
            )
            static_dict = analysis.to_dict()
            if not analysis.passed:
                severity = "critical" if any(f.severity == "critical" for f in analysis.findings) else "high"
                add(severity, "static_analysis_failed", "Candidate source failed static security analysis.")
                for finding in analysis.findings:
                    if finding.severity in {"critical", "high"}:
                        add(finding.severity, f"static:{finding.rule}", finding.message[:500])
            if contains_secret(source_code):
                add("critical", "hardcoded_secret", "Candidate source contains a hardcoded secret/credential pattern.")
            markers = suspicious_markers(source_code)
            for marker in markers:
                add("high", "suspicious_marker", f"Suspicious source marker detected: {marker}")

        dep_rows = list(db.scalars(select(ToolDependency).where(ToolDependency.tool_id == tool.id)))
        dependencies = list((version.dependencies if version else None) or [])
        normalized_deps, dep_errors = normalize_dependencies(dependencies)
        for err in dep_errors:
            add("high", "invalid_dependency", err)
        total_deps = len(normalized_deps) + len(dep_rows)
        if total_deps > 0 and not settings.tool_allow_external_dependencies:
            add("high", "unapproved_dependencies", "External dependencies are disallowed by benchmark security policy.")
        elif total_deps > settings.tool_verification_max_dependencies:
            add("high", "dependency_limit_exceeded", "Dependency count exceeds verification policy limit.")

        passed_run = db.scalar(
            select(VerificationRun)
            .where(
                VerificationRun.tenant_id == tool.tenant_id,
                VerificationRun.tool_id == tool.id,
                VerificationRun.passed.is_(True),
            )
            .order_by(VerificationRun.finished_at.desc())
            .limit(1)
        )
        verified_metadata = (
            tool.trust_status in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value}
            and tool.test_status in {"passed", "approved"}
            and tool.security_status in {"verified", "reviewed", "tested", "analyzed"}
        )
        if not passed_run and not verified_metadata:
            add(
                "high",
                "not_independently_verified",
                "Candidate has neither a passed independent verification run nor verified/approved tool metadata.",
            )

        security_passed = len([f for f in findings if f["severity"] in {"critical", "high"}]) == 0
        reasons = [f["message"] for f in findings if f["severity"] in {"critical", "high"}]
        return {
            "security_passed": security_passed,
            "findings": findings,
            "reasons": reasons,
            "static": static_dict,
            "verification_run_id": passed_run.id if passed_run else None,
            "verified_metadata": verified_metadata,
        }

    @staticmethod
    def _check_output(case: dict[str, Any], output: Any, input_schema: dict[str, Any] | None, output_schema: dict[str, Any] | None) -> tuple[bool, str, dict[str, Any]]:
        normalized = output if isinstance(output, dict) else {"result": output}
        try:
            if isinstance(input_schema, dict) and input_schema.get("type"):
                jsonschema.validate(instance=case["input"], schema=input_schema)
            if isinstance(output_schema, dict) and output_schema.get("type"):
                jsonschema.validate(instance=normalized, schema=output_schema)
        except jsonschema.ValidationError as exc:
            return False, f"Schema validation failed: {exc.message}", normalized
        for key in case["expect_keys"]:
            if key not in normalized:
                return False, f"Missing expected key '{key}'.", normalized
        for key, expected in case["expect_equals"].items():
            if key not in normalized:
                return False, f"Expected key '{key}' was not returned.", normalized
            if normalized.get(key) != expected:
                return False, f"Expected {key}={expected!r}, got {normalized.get(key)!r}.", normalized
        return True, "", normalized

    def run_benchmark(
        self,
        db: Session,
        *,
        principal: Principal,
        canonical_id: str = "",
        tool_ids: list[str] | None = None,
        test_cases: list[dict[str, Any]] | None = None,
        suite_name: str = "benchmark_suite",
        runs: int | None = None,
        weights: str | dict[str, float] | None = None,
    ) -> BenchmarkRun:
        require_scope(principal, "tools:read")
        require_scope(principal, "tools:test")
        settings = get_settings()
        cases = self._normalize_test_cases(test_cases)
        tools = self._resolve_tools(db, principal=principal, tool_ids=tool_ids, canonical_id=canonical_id or None)
        canonical = (canonical_id or "").strip()
        if not canonical:
            canonicals = {(t.canonical_id or f"{t.namespace}.{t.name}") for t in tools}
            if len(canonicals) > 1:
                raise ValidationFailureError("Benchmark candidates must share one canonical capability (or pass canonical_id explicitly).")
            canonical = next(iter(canonicals))
        requested_runs = int(runs if runs is not None else settings.tool_benchmark_default_runs)
        effective_runs = max(1, min(requested_runs, int(settings.tool_benchmark_max_runs)))
        effective_weights = parse_weights(weights or settings.tool_benchmark_weights)
        min_reliability = float(settings.tool_benchmark_min_reliability)
        noise_tolerance = float(settings.tool_benchmark_noise_tolerance)

        run = BenchmarkRun(
            tenant_id=principal.tenant_id,
            canonical_id=canonical[:320],
            suite_name=(suite_name or "benchmark_suite")[:120],
            status="running",
            test_cases=cases,
            runs=effective_runs,
            conditions={
                "sandbox_mode": "isolated_subprocess_ast_sandbox",
                "timeout_seconds": float(settings.tool_verification_timeout_seconds),
                "memory_limit_mb": int(settings.tool_verification_memory_mb),
                "min_reliability": min_reliability,
                "noise_tolerance": noise_tolerance,
                "security_is_hard_gate": True,
                "auto_activate": False,
                "repeated_runs": effective_runs,
                "independent_tests": True,
            },
            weights=effective_weights,
            tool_ids=[t.id for t in tools],
            results=[],
            recommendation={},
            created_by=principal.actor_id,
        )
        db.add(run)
        db.flush()

        raw_results: list[dict[str, Any]] = []
        measurements_by_tool: dict[str, list[dict[str, Any]]] = {}

        for tool in tools:
            version = self._active_version(db, tool)
            source_code = version.source_code if version else None
            gate = self._security_gate(db, tool=db.get(ToolRegistryRecord, tool.id) or tool, version=version, source_code=source_code)
            input_schema = (version.input_schema if version else None) or tool.input_schema or {}
            output_schema = (version.output_schema if version else None) or tool.output_schema or {}
            metrics = code_metrics(source_code)
            result: dict[str, Any] = {
                "tool_id": tool.id,
                "name": f"{tool.namespace}.{tool.name}",
                "canonical_id": tool.canonical_id or canonical,
                "version": tool.version,
                "source": tool.source,
                "trust_status": tool.trust_status,
                "lifecycle_status": tool.lifecycle_status,
                "security_passed": gate["security_passed"],
                "security_gate": 1.0 if gate["security_passed"] else 0.0,
                "security_findings": gate["findings"],
                "static_analysis": gate["static"],
                "verification_run_id": gate["verification_run_id"],
                "reliability": 0.0,
                "tests_passed": 0,
                "tests_total": 0,
                "p50_latency_ms": 0.0,
                "p95_latency_ms": 0.0,
                "avg_latency_ms": 0.0,
                "peak_memory_mb": 0.0,
                "scores": {
                    "reliability": 0.0,
                    "performance": 0.0,
                    "code_quality": metrics["code_quality_score"],
                    "resource_efficiency": 0.0,
                    "maintainability": metrics["maintainability_score"],
                },
                "composite_score": 0.0,
                "eligible": False,
                "status": "disqualified_security" if not gate["security_passed"] else "measured",
                "disqualification_reasons": list(gate["reasons"]),
                "failures": [],
            }
            if not gate["security_passed"]:
                # HARD SECURITY GATE: unsafe candidates are never executed and score zero.
                result["scores"]["reliability"] = 0.0
                result["composite_score"] = 0.0
                raw_results.append(result)
                continue

            durations: list[float] = []
            peak_memory = 0.0
            passed_cases = 0
            total_cases = 0
            failures: list[dict[str, Any]] = []
            runtime_security_violation = False
            for run_idx in range(effective_runs):
                for case in cases:
                    total_cases += 1
                    try:
                        sandbox_result = execute_python_in_sandbox(
                            source_code or "",
                            case["input"],
                            timeout_seconds=settings.tool_verification_timeout_seconds,
                            memory_limit_mb=settings.tool_verification_memory_mb,
                        )
                        durations.append(sandbox_result.duration_ms)
                        peak_memory = max(peak_memory, sandbox_result.peak_memory_mb or 0.0)
                        if not sandbox_result.ok:
                            failures.append(
                                {
                                    "run": run_idx + 1,
                                    "case": case["case"],
                                    "reason": (sandbox_result.error or "execution failed")[:300],
                                }
                            )
                            if sandbox_result.timed_out or sandbox_result.memory_exceeded:
                                result["security_findings"] = [
                                    *result["security_findings"],
                                    {
                                        "severity": "medium",
                                        "rule": "resource_limit",
                                        "message": sandbox_result.error or "Resource limit exceeded.",
                                    },
                                ]
                            continue
                        ok, reason, _normalized = self._check_output(case, sandbox_result.output, input_schema, output_schema)
                        if ok:
                            passed_cases += 1
                        else:
                            failures.append({"run": run_idx + 1, "case": case["case"], "reason": reason[:300]})
                    except SecurityViolationError as exc:
                        runtime_security_violation = True
                        total_cases -= 1
                        failures.append({"run": run_idx + 1, "case": case["case"], "reason": f"security_violation: {exc.message}"[:300]})
                        result["security_findings"] = [
                            *result["security_findings"],
                            {"severity": "critical", "rule": "runtime_security_violation", "message": str(exc.message)[:500]},
                        ]
                    except Exception as exc:  # noqa: BLE001 - recorded as measurement failures
                        durations.append(0.0)
                        failures.append({"run": run_idx + 1, "case": case["case"], "reason": f"{type(exc).__name__}: {exc}"[:300]})

            reliability = round(passed_cases / max(total_cases, 1), 4) if not runtime_security_violation else 0.0
            result.update(
                {
                    "reliability": reliability,
                    "tests_passed": passed_cases,
                    "tests_total": total_cases,
                    "p50_latency_ms": percentile(durations, 50),
                    "p95_latency_ms": percentile(durations, 95),
                    "avg_latency_ms": mean(durations),
                    "peak_memory_mb": round(peak_memory, 2),
                    "failures": failures[:50],
                }
            )
            if runtime_security_violation:
                result["security_passed"] = False
                result["security_gate"] = 0.0
                result["status"] = "disqualified_security"
                result["disqualification_reasons"].append("Runtime security violation during sandbox execution.")
                result["composite_score"] = 0.0
                raw_results.append(result)
                continue

            result["scores"]["reliability"] = reliability
            result["scores"]["resource_efficiency"] = round(1.0 / (1.0 + max(peak_memory, 1.0) / 128.0), 4)
            reliability_ok = reliability >= min_reliability and passed_cases > 0
            result["eligible"] = bool(gate["security_passed"] and reliability_ok and not runtime_security_violation)
            if not reliability_ok:
                result["status"] = "disqualified_reliability"
                result["disqualification_reasons"].append(
                    f"Reliability {reliability:.2%} is below the required minimum {min_reliability:.2%}."
                )
            raw_results.append(result)

        # Relative performance scoring after all candidates have been measured.
        secure = [r for r in raw_results if r["security_passed"] and r["p50_latency_ms"] > 0]
        reliable_secure = [r for r in secure if r["eligible"]]
        baseline_pool = reliable_secure or secure
        fastest_p50 = min((r["p50_latency_ms"] for r in baseline_pool), default=0.0)
        for r in raw_results:
            if not r["security_passed"]:
                continue
            if fastest_p50 > 0 and r["p50_latency_ms"] > 0:
                if r["p50_latency_ms"] <= fastest_p50 * (1.0 + noise_tolerance):
                    perf = 1.0
                else:
                    perf = round(fastest_p50 / r["p50_latency_ms"], 4)
            else:
                perf = 0.0
            r["scores"]["performance"] = perf
            composite = (
                effective_weights.get("reliability", 0.40) * r["scores"]["reliability"]
                + effective_weights.get("performance", 0.25) * perf
                + effective_weights.get("code_quality", 0.15) * r["scores"]["code_quality"]
                + effective_weights.get("resource_efficiency", 0.10) * r["scores"]["resource_efficiency"]
                + effective_weights.get("maintainability", 0.10) * r["scores"]["maintainability"]
            )
            r["composite_score"] = round(max(0.0, min(1.0, composite)), 4)
            r["winner"] = False
        for r in raw_results:
            r.setdefault("winner", False)

        eligible_results = [r for r in raw_results if r["eligible"]]
        winner: dict[str, Any] | None = None
        if eligible_results:
            eligible_results_sorted = sorted(
                eligible_results,
                key=lambda r: (
                    -r["composite_score"],
                    -r["reliability"],
                    -r["scores"]["code_quality"],
                    r["p50_latency_ms"],
                    r["tool_id"],
                ),
            )
            winner = eligible_results_sorted[0]
            winner["winner"] = True
        winner_id = winner["tool_id"] if winner else None
        fastest_eligible = (
            min((r["p50_latency_ms"] for r in eligible_results), default=0.0) if eligible_results else 0.0
        )
        recommended_is_fastest = bool(
            winner is not None and fastest_eligible > 0 and winner["p50_latency_ms"] <= fastest_eligible * (1.0 + noise_tolerance)
        )
        if winner is None:
            recommendation = {
                "canonical_id": canonical,
                "recommended_tool_id": None,
                "recommended_name": None,
                "outcome": "no_eligible_candidate",
                "reason": "No candidate passed the mandatory security gate and minimum reliability threshold.",
                "auto_activated": False,
                "requires_explicit_activation": True,
                "manual_review_required": True,
                "weights": effective_weights,
                "min_reliability": min_reliability,
                "eligible_tool_ids": [],
                "disqualified": [
                    {
                        "tool_id": r["tool_id"],
                        "name": r["name"],
                        "status": r["status"],
                        "reasons": r["disqualification_reasons"],
                    }
                    for r in raw_results
                    if not r["eligible"]
                ],
            }
        else:
            recommendation = {
                "canonical_id": canonical,
                "recommended_tool_id": winner["tool_id"],
                "recommended_name": winner["name"],
                "recommended_version": winner["version"],
                "outcome": "recommended",
                "reason": (
                    "Recommended best verified implementation by weighted composite score "
                    "(security hard gate, reliability minimum, then weighted quality/performance)."
                ),
                "composite_score": winner["composite_score"],
                "winner_is_fastest": recommended_is_fastest,
                "best_is_not_merely_fastest": True,
                "auto_activated": False,
                "requires_explicit_activation": True,
                "weights": effective_weights,
                "min_reliability": min_reliability,
                "eligible_tool_ids": [r["tool_id"] for r in eligible_results],
                "disqualified": [
                    {
                        "tool_id": r["tool_id"],
                        "name": r["name"],
                        "status": r["status"],
                        "reasons": r["disqualification_reasons"],
                    }
                    for r in raw_results
                    if not r["eligible"]
                ],
            }

        # Persist per-tool measurements and evaluation summaries.
        for r in raw_results:
            tool_id = r["tool_id"]
            version_str = str(r.get("version") or "")
            rows: list[dict[str, Any]] = [
                {"category": "security", "metric": "security_gate", "value": r["security_gate"], "unit": "bool", "details": {"eligible": r["security_passed"]}},
                {"category": "security", "metric": "security_findings_count", "value": float(len(r.get("security_findings") or [])), "unit": "count", "details": {}},
                {"category": "reliability", "metric": "reliability", "value": r["reliability"], "unit": "ratio", "details": {"tests_passed": r["tests_passed"], "tests_total": r["tests_total"]}},
                {"category": "performance", "metric": "p50_latency_ms", "value": r["p50_latency_ms"], "unit": "ms", "details": {}},
                {"category": "performance", "metric": "p95_latency_ms", "value": r["p95_latency_ms"], "unit": "ms", "details": {}},
                {"category": "performance", "metric": "performance_score", "value": r["scores"]["performance"], "unit": "score", "details": {"fastest_p50_ms": fastest_p50}},
                {"category": "resource", "metric": "peak_memory_mb", "value": r["peak_memory_mb"], "unit": "mb", "details": {}},
                {"category": "resource", "metric": "resource_efficiency", "value": r["scores"]["resource_efficiency"], "unit": "score", "details": {}},
                {"category": "quality", "metric": "code_quality", "value": r["scores"]["code_quality"], "unit": "score", "details": {}},
                {"category": "quality", "metric": "maintainability", "value": r["scores"]["maintainability"], "unit": "score", "details": {}},
                {"category": "composite", "metric": "composite_score", "value": r["composite_score"], "unit": "score", "details": {"eligible": r["eligible"], "winner": r.get("winner", False)}},
            ]
            measurements_by_tool[tool_id] = rows
            for row in rows:
                db.add(
                    BenchmarkMeasurement(
                        tenant_id=principal.tenant_id,
                        benchmark_run_id=run.id,
                        tool_id=tool_id,
                        version=version_str,
                        category=row["category"],
                        metric=row["metric"],
                        value=float(row["value"]),
                        unit=row["unit"],
                        details=row["details"],
                    )
                )
            db.add(
                EvaluationRun(
                    tenant_id=principal.tenant_id,
                    target_type="benchmark_tool",
                    target_id=tool_id,
                    suite_name=(suite_name or "benchmark_suite")[:120],
                    status="passed" if r["eligible"] else "failed",
                    score=r["composite_score"],
                    metrics={
                        "reliability": r["reliability"],
                        "composite_score": r["composite_score"],
                        "p50_latency_ms": r["p50_latency_ms"],
                        "p95_latency_ms": r["p95_latency_ms"],
                        "peak_memory_mb": r["peak_memory_mb"],
                        "security_passed": r["security_passed"],
                        **r["scores"],
                    },
                    comparison={
                        "benchmark_run_id": run.id,
                        "canonical_id": canonical,
                        "eligible": r["eligible"],
                        "winner": bool(r.get("winner")),
                        "disqualification_reasons": r["disqualification_reasons"],
                    },
                )
            )

        run.results = raw_results
        run.winner_tool_id = winner_id
        run.recommendation = recommendation
        run.status = "completed" if winner is not None else "completed_no_eligible_candidate"
        run.finished_at = utc_now()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.benchmark_run",
            resource_type="benchmark_run",
            resource_id=run.id,
            outcome="completed",
            details={
                "canonical_id": canonical,
                "tool_ids": [t.id for t in tools],
                "winner_tool_id": winner_id,
                "runs": effective_runs,
                "eligible_count": len(eligible_results),
                "disqualified_count": len([r for r in raw_results if not r["eligible"]]),
                "weights": effective_weights,
                "auto_activated": False,
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="benchmark.completed",
            aggregate_type="benchmark_run",
            aggregate_id=run.id,
            idempotency_key=f"benchmark:{run.id}:completed",
            payload={
                "benchmark_run_id": run.id,
                "canonical_id": canonical,
                "winner_tool_id": winner_id,
                "auto_activated": False,
            },
        )
        db.flush()
        return run

    def get_run(self, db: Session, *, principal: Principal, benchmark_run_id: str) -> BenchmarkRun:
        run = db.get(BenchmarkRun, benchmark_run_id)
        if run is None:
            raise NotFoundError(f"Benchmark run '{benchmark_run_id}' not found.")
        require_tenant_match(principal, run.tenant_id)
        return run

    def get_measurements(self, db: Session, *, benchmark_run_id: str) -> list[BenchmarkMeasurement]:
        return list(
            db.scalars(
                select(BenchmarkMeasurement)
                .where(BenchmarkMeasurement.benchmark_run_id == benchmark_run_id)
                .order_by(BenchmarkMeasurement.created_at.asc(), BenchmarkMeasurement.metric.asc())
            )
        )

    def list_runs(
        self,
        db: Session,
        *,
        principal: Principal,
        canonical_id: str | None = None,
        limit: int = 50,
        include_measurements: bool = False,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(BenchmarkRun).where(BenchmarkRun.tenant_id == principal.tenant_id)
        if canonical_id:
            stmt = stmt.where(BenchmarkRun.canonical_id == canonical_id)
        rows = list(db.scalars(stmt.order_by(BenchmarkRun.created_at.desc()).limit(max(1, min(limit, 200)))))
        items: list[dict[str, Any]] = []
        for run in rows:
            measurements = self.get_measurements(db, benchmark_run_id=run.id) if include_measurements else None
            items.append(serialize_benchmark(run, measurements=measurements))
        return items
