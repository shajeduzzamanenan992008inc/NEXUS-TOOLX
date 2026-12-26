"""Independent candidate verification pipeline for Mission 27.

Generated, delegated, harvested or manually submitted candidate code is never
trusted on the claims of the producer. Every candidate goes through manifest
validation, static security analysis, dependency policy, secret scanning and
isolated subprocess execution against independently supplied test cases before
it can be registered (at ``VERIFIED`` trust at most) or considered for explicit
activation.
"""

from __future__ import annotations

import time
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import (
    ConflictError,
    NotFoundError,
    SecurityViolationError,
    ValidationFailureError,
)
from core.types import Principal, RegistryScope, ToolSource, TrustStatus, utc_now
from engines.tool_intelligence.common import (
    behavior_signature,
    code_metrics,
    iso,
    mean,
    percentile,
    sha256_text,
)
from engines.tool_intelligence.events import event_bus
from engines.tool_storage.common import (
    contains_secret,
    normalize_dependencies,
    redact_secrets,
    suspicious_markers,
    validate_manifest,
)
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.sandbox.runner import execute_python_in_sandbox
from execution.sandbox.static_analyzer import analyze_python_code
from registry.service import ToolRegistryService
from storage.models import (
    EvaluationRun,
    SecurityFinding,
    ToolProvenance,
    ToolRegistryRecord,
    ToolTest,
    VerificationRun,
)

_BLOCKING_SEVERITIES = {"critical", "high"}
_MAX_TEST_CASES = 50


def serialize_finding(finding: SecurityFinding) -> dict[str, Any]:
    return {
        "id": finding.id,
        "verification_run_id": finding.verification_run_id,
        "tool_id": finding.tool_id,
        "severity": finding.severity,
        "category": finding.category,
        "rule": finding.rule,
        "message": finding.message,
        "blocking": finding.blocking,
        "details": finding.details or {},
        "created_at": iso(finding.created_at),
    }


def serialize_verification(run: VerificationRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "tenant_id": run.tenant_id,
        "subject_type": run.subject_type,
        "subject_id": run.subject_id,
        "tool_id": run.tool_id,
        "task_id": run.task_id,
        "delegation_id": run.delegation_id,
        "status": run.status,
        "passed": run.passed,
        "eligible_for_registration": run.eligible_for_registration,
        "approval_required": run.approval_required,
        "risk_level": run.risk_level,
        "score": run.score,
        "stages": run.stages or [],
        "security_summary": run.security_summary or {},
        "latency": run.latency or {},
        "candidate_manifest": run.candidate_manifest or {},
        "source_code_hash": run.source_code_hash,
        "report": run.report or {},
        "created_by": run.created_by,
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
    }


class CandidateVerifier:
    """Runs the full independent verification pipeline for one candidate."""

    def __init__(self) -> None:
        self.registry = ToolRegistryService()

    # ------------------------------------------------------------------ public
    def verify_candidate(
        self,
        db: Session,
        *,
        principal: Principal,
        candidate: dict[str, Any],
        test_cases: list[dict[str, Any]] | None = None,
        subject_type: str = "candidate",
        subject_id: str = "",
        task_id: str | None = None,
        delegation_id: str | None = None,
        suite_name: str = "independent_verification",
        register: bool = False,
        source_override: ToolSource | None = None,
        persist: bool = True,
    ) -> VerificationRun:
        require_scope(principal, "tools:test")
        settings = get_settings()
        started = time.perf_counter()
        candidate = dict(candidate or {})
        stages: list[dict[str, Any]] = []
        finding_specs: list[dict[str, Any]] = []

        raw_source = candidate.get("source_code")
        source_code = raw_source if isinstance(raw_source, str) else ""
        code_hash = sha256_text(source_code) if source_code else ""

        # Reported/self-declared tests from the producer are never trusted.
        reported_tests_present = any(
            key in candidate for key in ("reported_tests", "test_results", "agent_tests", "self_reported_tests")
        )
        reported_summary = {
            "ignored": True,
            "present": reported_tests_present,
            "note": "Producer/agent-reported test results are untrusted and never used for verification.",
        }

        run = VerificationRun(
            tenant_id=principal.tenant_id,
            subject_type=(subject_type or "candidate")[:40],
            subject_id=(subject_id or "")[:80],
            task_id=task_id,
            delegation_id=delegation_id,
            status="running",
            passed=False,
            eligible_for_registration=False,
            approval_required=False,
            risk_level="medium",
            score=0.0,
            stages=[],
            security_summary={},
            latency={},
            candidate_manifest={
                "namespace": str(candidate.get("namespace") or ""),
                "name": str(candidate.get("name") or ""),
                "description": str(candidate.get("description") or ""),
                "category": str(candidate.get("category") or ""),
                "version": str(candidate.get("version") or "1.0.0"),
                "source_type": str(candidate.get("source_type") or candidate.get("source") or "ai_generated"),
                "license_spdx": str(candidate.get("license_spdx") or "UNLICENSED"),
                "has_source": bool(source_code),
            },
            source_code_hash=code_hash,
            report={},
            created_by=principal.actor_id,
            started_at=utc_now(),
        )
        if persist:
            db.add(run)
            db.flush()

        def add_stage(name: str, status: str, details: dict[str, Any], elapsed_ms: float) -> None:
            stages.append(
                {
                    "stage": name,
                    "status": status,
                    "duration_ms": round(elapsed_ms, 3),
                    "details": details,
                }
            )

        def add_finding(severity: str, category: str, rule: str, message: str, details: dict[str, Any] | None = None) -> None:
            finding_specs.append(
                {
                    "severity": severity,
                    "category": category,
                    "rule": rule,
                    "message": redact_secrets(message)[:2000],
                    "blocking": severity in _BLOCKING_SEVERITIES,
                    "details": details or {},
                }
            )

        # ------------------------------------------------------- stage: manifest
        stage_t0 = time.perf_counter()
        manifest_input = {
            "manifest_version": "nexus.tool/1.0",
            "namespace": candidate.get("namespace"),
            "name": candidate.get("name"),
            "description": candidate.get("description"),
            "category": candidate.get("category") or "custom_ai_tools",
            "version": candidate.get("version") or "1.0.0",
            "input_schema": candidate.get("input_schema") or {"type": "object", "properties": {}, "additionalProperties": True},
            "output_schema": candidate.get("output_schema") or {"type": "object"},
            "source_type": candidate.get("source_type") or candidate.get("source") or "ai_generated",
            "source_code": source_code or None,
            "dependencies": candidate.get("dependencies") or [],
            "permissions": candidate.get("permissions") or [],
            "license_spdx": candidate.get("license_spdx") or "UNLICENSED",
            "canonical_id": candidate.get("canonical_id"),
            "tags": candidate.get("tags") or [],
            "source_repository": candidate.get("source_repository") or "",
            "source_mcp_server": candidate.get("source_mcp_server") or "",
            "original_tool_id": candidate.get("original_tool_id") or "",
            "runtime_requirements": candidate.get("runtime_requirements") or {},
            "origin_ref": candidate.get("origin_ref") or "",
        }
        validation = validate_manifest(manifest_input)
        manifest = validation["manifest"] or {}
        manifest_errors = list(validation["errors"])
        manifest_warnings = list(validation["warnings"])

        explicit_tests = test_cases if test_cases is not None else candidate.get("test_cases")
        normalized_tests: list[dict[str, Any]] = []
        test_errors: list[str] = []
        if explicit_tests is None or not isinstance(explicit_tests, list) or not explicit_tests:
            test_errors.append("At least one independent test case is required (test_cases).")
        elif len(explicit_tests) > _MAX_TEST_CASES:
            test_errors.append(f"Too many test cases supplied (max {_MAX_TEST_CASES}).")
        else:
            for idx, raw_case in enumerate(explicit_tests, start=1):
                if not isinstance(raw_case, dict):
                    test_errors.append(f"Test case {idx} must be an object.")
                    continue
                inp = raw_case.get("input", raw_case.get("params", {}))
                if not isinstance(inp, dict):
                    test_errors.append(f"Test case {idx} input must be an object.")
                    continue
                expect_keys = raw_case.get("expect_keys") or []
                if not isinstance(expect_keys, list):
                    test_errors.append(f"Test case {idx} expect_keys must be a list.")
                    continue
                expect_equals = raw_case.get("expect_equals") or {}
                if not isinstance(expect_equals, dict):
                    test_errors.append(f"Test case {idx} expect_equals must be an object.")
                    continue
                normalized_tests.append(
                    {
                        "case": idx,
                        "name": str(raw_case.get("name") or f"case_{idx}")[:80],
                        "input": inp,
                        "expect_keys": [str(k) for k in expect_keys[:50]],
                        "expect_equals": expect_equals,
                    }
                )
            if not normalized_tests:
                test_errors.append("No valid test cases were supplied.")

        if not source_code.strip():
            manifest_errors.append("source_code is required for independent sandbox verification.")
        if manifest_errors:
            for err in manifest_errors:
                add_finding("high", "manifest", "invalid_manifest", err)
        manifest_ok = not manifest_errors and not test_errors
        add_stage(
            "manifest",
            "passed" if manifest_ok else "failed",
            {
                "errors": manifest_errors,
                "warnings": manifest_warnings,
                "test_errors": test_errors,
                "test_cases": len(normalized_tests),
                "canonical_id": manifest.get("canonical_id") or "",
            },
            (time.perf_counter() - stage_t0) * 1000.0,
        )

        # ------------------------------------------------ stage: static security
        stage_t0 = time.perf_counter()
        static_dict: dict[str, Any] = {"passed": False, "findings": [], "skipped": True}
        static_ok = False
        secret_detected = False
        markers: list[str] = []
        deps: list[dict[str, str]] = []
        dependency_ok = False
        metrics = code_metrics(source_code) if source_code else code_metrics(None)

        if source_code.strip():
            analysis = analyze_python_code(
                source_code,
                require_run_entrypoint=True,
                max_code_bytes=settings.tool_generation_max_code_bytes,
            )
            static_dict = analysis.to_dict()
            static_ok = analysis.passed
            for finding in analysis.findings:
                add_finding(finding.severity, "static_analysis", finding.rule, finding.message, {"line": finding.line})
            secret_detected = contains_secret(source_code)
            if secret_detected:
                add_finding("critical", "secret_scan", "hardcoded_secret", "Candidate source contains a hardcoded secret/credential pattern.")
            markers = suspicious_markers(source_code)
            for marker in markers:
                add_finding("medium", "suspicious_marker", "suspicious_source_marker", f"Suspicious shell/script marker found: {marker}")
            try:
                deps, dep_errors = normalize_dependencies(candidate.get("dependencies") or [])
            except Exception as exc:  # noqa: BLE001
                deps, dep_errors = [], [f"Invalid dependencies: {exc}"]
            dependency_ok = not dep_errors and len(deps) <= settings.tool_verification_max_dependencies
            if deps and not settings.tool_allow_external_dependencies:
                dependency_ok = False
                add_finding(
                    "high",
                    "supply_chain",
                    "unapproved_dependencies",
                    "Candidate declares external dependencies which are disallowed by the verification policy.",
                    {"dependencies": [d.get("package_name") for d in deps]},
                )
            for err in dep_errors:
                dependency_ok = False
                add_finding("high", "supply_chain", "invalid_dependency", err)
            if len(deps) > settings.tool_verification_max_dependencies:
                dependency_ok = False
                add_finding("high", "supply_chain", "dependency_limit_exceeded", "Dependency count exceeds policy limit.")
        else:
            manifest_warnings.append("Static analysis skipped because source_code is empty.")

        static_stage_ok = static_ok and not secret_detected and dependency_ok
        add_stage(
            "static_security",
            "passed" if static_stage_ok else "failed",
            {
                "static_analysis": static_dict,
                "static_passed": static_ok,
                "secret_detected": secret_detected,
                "suspicious_markers": markers,
                "dependencies": deps,
                "dependency_policy_ok": dependency_ok,
                "allow_external_dependencies": settings.tool_allow_external_dependencies,
            },
            (time.perf_counter() - stage_t0) * 1000.0,
        )

        # ------------------------------------------------- stage: sandbox tests
        stage_t0 = time.perf_counter()
        case_results: list[dict[str, Any]] = []
        probe_outputs: list[Any] = []
        durations: list[float] = []
        peak_memory = 0.0
        sandbox_ok = False
        deterministic = True
        tests_ok = False
        passed_cases = 0
        failed_cases = 0
        schema_ok = True
        sandbox_mode = "isolated_subprocess_ast_sandbox"

        prior_ok = manifest_ok and static_stage_ok
        if not prior_ok:
            add_stage(
                "sandbox_execution",
                "blocked",
                {"reason": "Candidate did not pass manifest/static security gates; code was not executed."},
                (time.perf_counter() - stage_t0) * 1000.0,
            )
        else:
            for case in normalized_tests:
                try:
                    try:
                        jsonschema.validate(instance=case["input"], schema=manifest.get("input_schema") or {})
                    except jsonschema.ValidationError as exc:
                        schema_ok = False
                        raise ValidationFailureError(f"Input schema validation failed: {exc.message}") from exc

                    result = execute_python_in_sandbox(
                        source_code,
                        case["input"],
                        timeout_seconds=settings.tool_verification_timeout_seconds,
                        memory_limit_mb=settings.tool_verification_memory_mb,
                    )
                    sandbox_mode = result.sandbox_mode
                    durations.append(result.duration_ms)
                    peak_memory = max(peak_memory, result.peak_memory_mb or 0.0)
                    output_raw = result.output
                    output = output_raw if isinstance(output_raw, dict) else {"result": output_raw}
                    ok = bool(result.ok)
                    reason = result.error or ""
                    if ok:
                        try:
                            out_schema = manifest.get("output_schema") or {}
                            if out_schema.get("type"):
                                jsonschema.validate(instance=output, schema=out_schema)
                        except jsonschema.ValidationError as exc:
                            ok = False
                            reason = f"Output schema validation failed: {exc.message}"
                    if ok:
                        for key in case["expect_keys"]:
                            if key not in output:
                                ok = False
                                reason = f"Missing expected key '{key}'."
                                break
                    if ok:
                        for key, expected in case["expect_equals"].items():
                            if key not in output:
                                ok = False
                                reason = f"Expected key '{key}' was not returned."
                                break
                            if output.get(key) != expected:
                                ok = False
                                reason = f"Expected {key}={expected!r}, got {output.get(key)!r}."
                                break
                    if ok:
                        passed_cases += 1
                        probe_outputs.append(output)
                    else:
                        failed_cases += 1
                        severity = "high" if (result.timed_out or result.memory_exceeded) else "medium"
                        add_finding(severity, "sandbox_runtime", "test_case_failed", f"Test case {case['case']} failed: {reason}"[:1000], {"case": case["case"]})
                    case_results.append(
                        {
                            "case": case["case"],
                            "name": case["name"],
                            "ok": ok,
                            "reason": reason,
                            "duration_ms": round(result.duration_ms, 3),
                            "peak_memory_mb": result.peak_memory_mb,
                            "timed_out": result.timed_out,
                            "memory_exceeded": result.memory_exceeded,
                            "output_keys": sorted(output.keys()) if isinstance(output, dict) else [],
                        }
                    )
                except SecurityViolationError as exc:
                    schema_ok = False if "schema" in exc.message.lower() else schema_ok
                    failed_cases += 1
                    add_finding("high", "sandbox_runtime", "sandbox_blocked", str(exc.message)[:1000], {"case": case["case"]})
                    case_results.append({"case": case["case"], "name": case["name"], "ok": False, "reason": str(exc.message)})
                except Exception as exc:  # noqa: BLE001
                    failed_cases += 1
                    if isinstance(exc, ValidationFailureError):
                        schema_ok = False
                    add_finding(
                        "medium",
                        "sandbox_runtime",
                        "execution_error",
                        f"Test case {case['case']} raised {type(exc).__name__}: {exc}"[:1000],
                        {"case": case["case"]},
                    )
                    case_results.append(
                        {
                            "case": case["case"],
                            "name": case["name"],
                            "ok": False,
                            "reason": f"{type(exc).__name__}: {exc}"[:500],
                        }
                    )

            # Extra repeated runs of the first case check determinism and latency.
            repeats = max(0, int(settings.tool_verification_latency_runs) - 1)
            if case_results and case_results[0].get("ok") and repeats:
                first_output = probe_outputs[0] if probe_outputs else None
                for rep in range(repeats):
                    try:
                        repeat_result = execute_python_in_sandbox(
                            source_code,
                            normalized_tests[0]["input"],
                            timeout_seconds=settings.tool_verification_timeout_seconds,
                            memory_limit_mb=settings.tool_verification_memory_mb,
                        )
                        durations.append(repeat_result.duration_ms)
                        peak_memory = max(peak_memory, repeat_result.peak_memory_mb or 0.0)
                        if not repeat_result.ok:
                            deterministic = False
                            failed_cases += 1
                            add_finding("medium", "determinism", "repeat_failed", f"Repeat run {rep + 2} failed: {repeat_result.error}"[:500])
                        else:
                            out_raw = repeat_result.output
                            out_norm = out_raw if isinstance(out_raw, dict) else {"result": out_raw}
                            if out_norm != first_output:
                                deterministic = False
                                add_finding("high", "determinism", "nondeterministic_output", "Repeated execution produced different outputs.")
                    except Exception as exc:  # noqa: BLE001
                        deterministic = False
                        failed_cases += 1
                        add_finding("medium", "determinism", "repeat_error", f"Repeat run {rep + 2} raised {type(exc).__name__}: {exc}"[:500])

            sandbox_ok = True
            tests_ok = passed_cases > 0 and failed_cases == 0 and deterministic and schema_ok
            add_stage(
                "sandbox_execution",
                "passed" if tests_ok else "failed",
                {
                    "sandbox_mode": sandbox_mode,
                    "passed_cases": passed_cases,
                    "failed_cases": failed_cases,
                    "deterministic": deterministic,
                    "input_output_schema_ok": schema_ok,
                    "cases": case_results,
                },
                (time.perf_counter() - stage_t0) * 1000.0,
            )

        # -------------------------------------------------- stage: risk policy
        risk_t0 = time.perf_counter()
        source_type_norm = str(manifest.get("source_type") or candidate.get("source_type") or "imported").lower()
        medium_count = sum(1 for f in finding_specs if f["severity"] == "medium")
        low_count = sum(1 for f in finding_specs if f["severity"] == "low")
        risk_points = medium_count * 2 + low_count
        if markers:
            risk_points += 2
        if source_type_norm == "agent_generated":
            risk_points += 2
        elif source_type_norm in {"ai_generated", "external_mcp"}:
            risk_points += 1
        risk_level = "high" if risk_points >= 3 else "medium" if risk_points >= 1 else "low"
        # Policy risk floors: agent submissions never drop below medium.
        if source_type_norm == "agent_generated" and risk_level == "low":
            risk_level = "medium"
        approval_required = bool(risk_level == "high" and settings.tool_require_approval_for_high_risk)
        add_stage(
            "risk_policy",
            "passed",
            {
                "risk_level": risk_level,
                "risk_points": risk_points,
                "source_type": source_type_norm,
                "approval_required": approval_required,
                "require_approval_for_high_risk": settings.tool_require_approval_for_high_risk,
            },
            (time.perf_counter() - risk_t0) * 1000.0,
        )

        # ------------------------------------------------------- final verdict
        blocking_findings = [f for f in finding_specs if f["blocking"]]
        passed = bool(
            manifest_ok
            and static_stage_ok
            and tests_ok
            and passed_cases > 0
            and failed_cases == 0
            and deterministic
            and not blocking_findings
            and len(stages) == 4
        )
        add_stage(
            "final_verdict",
            "passed" if passed else "failed",
            {
                "manifest_ok": manifest_ok,
                "static_stage_ok": static_stage_ok,
                "tests_ok": tests_ok,
                "passed_cases": passed_cases,
                "failed_cases": failed_cases,
                "deterministic": deterministic,
                "blocking_findings": len(blocking_findings),
            },
            0.0,
        )
        # Local templates (no risk media/agent origin) that pass all gates are low/medium
        # risk but eligible for registration at VERIFIED trust.
        eligible_for_registration = passed

        test_pass_rate = passed_cases / max(passed_cases + failed_cases, 1)
        score = round(
            (0.20 if manifest_ok else 0.0)
            + (0.25 if static_stage_ok else 0.0)
            + 0.55 * test_pass_rate
            - min(0.25, 0.05 * len(blocking_findings)),
            4,
        )
        score = max(0.0, min(1.0, score))

        latency_stats = {
            "runs": len(durations),
            "avg_ms": mean(durations),
            "p50_ms": percentile(durations, 50),
            "p95_ms": percentile(durations, 95),
            "max_ms": round(max(durations), 3) if durations else 0.0,
            "peak_memory_mb": round(peak_memory, 2),
        }
        security_summary = {
            "passed": static_stage_ok and not blocking_findings,
            "blocking_findings": len(blocking_findings),
            "findings_total": len(finding_specs),
            "findings_by_severity": {
                sev: sum(1 for f in finding_specs if f["severity"] == sev)
                for sev in ("critical", "high", "medium", "low")
            },
            "static_analysis_passed": static_ok,
            "secret_detected": secret_detected,
            "suspicious_markers": markers,
            "dependency_policy_ok": dependency_ok,
            "sandbox_mode": sandbox_mode,
            "risk_level": risk_level,
            "approval_required": approval_required,
        }
        failure_reasons: list[str] = []
        if manifest_errors:
            failure_reasons.extend(manifest_errors)
        if test_errors:
            failure_reasons.extend(test_errors)
        if source_code.strip() and not static_ok:
            failure_reasons.append("Static security analysis failed.")
        if secret_detected:
            failure_reasons.append("Hardcoded secret detected.")
        if not dependency_ok:
            failure_reasons.append("Dependency policy failed.")
        if manifest_ok and static_stage_ok and not tests_ok:
            failure_reasons.append(f"Independent test verification failed ({passed_cases} passed, {failed_cases} failed).")
        if not manifest_ok or not static_stage_ok:
            failure_reasons.append("Sandbox execution was not attempted because pre-execution gates failed.")

        report = {
            "manifest_validation": {"errors": manifest_errors, "warnings": manifest_warnings, "test_errors": test_errors},
            "cases_spec": normalized_tests,
            "case_results": case_results,
            "probe_outputs": probe_outputs,
            "code_metrics": metrics,
            "behavior_signature": behavior_signature(source_code) if source_code else {},
            "reported_tests": reported_summary,
            "failure_reasons": failure_reasons,
            "sandbox_executed": bool(manifest_ok and static_stage_ok and normalized_tests),
            "decisions": {
                "passed": passed,
                "eligible_for_registration": eligible_for_registration,
                "approval_required": approval_required,
                "risk_level": risk_level,
            },
        }

        run.status = "passed" if passed else "failed"
        run.passed = passed
        run.eligible_for_registration = eligible_for_registration
        run.approval_required = approval_required
        run.risk_level = risk_level
        run.score = score
        run.stages = stages
        run.security_summary = security_summary
        run.latency = latency_stats
        run.candidate_manifest = {**run.candidate_manifest, "manifest": manifest}
        run.report = report
        run.finished_at = utc_now()
        if persist:
            db.flush()
            self._persist_findings(db, run, finding_specs)
            # Update cumulative latency in stage details for auditability.
            run.status = "passed" if passed else "failed"
            if not passed:
                record_security_event(
                    db,
                    tenant_id=principal.tenant_id,
                    severity="high" if blocking_findings else "medium",
                    event_type="candidate_verification_failed",
                    actor_id=principal.actor_id,
                    target=f"{run.subject_type}:{run.subject_id or run.id}",
                    message="; ".join(failure_reasons[:3])[:1000] or "Independent verification failed.",
                )
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.verify_candidate",
                resource_type="verification_run",
                resource_id=run.id,
                outcome="passed" if passed else "failed",
                details={
                    "subject_type": run.subject_type,
                    "risk_level": risk_level,
                    "score": score,
                    "approval_required": approval_required,
                },
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="candidate.verification.passed" if passed else "candidate.verification.failed",
                aggregate_type="verification_run",
                aggregate_id=run.id,
                idempotency_key=f"verification:{run.id}",
                payload={"verification_run_id": run.id, "passed": passed, "risk_level": risk_level},
            )
            db.flush()

        if register:
            if not (passed and eligible_for_registration):
                raise ValidationFailureError(
                    "Candidate failed independent verification and cannot be registered.",
                    details={"verification_run_id": run.id, "failure_reasons": failure_reasons},
                )
            source = source_override or self._resolve_source(source_type_norm)
            self.register_verified_candidate(
                db,
                principal=principal,
                candidate=candidate,
                manifest=manifest,
                verification=run,
                source=source,
                suite_name=suite_name,
                test_cases=normalized_tests,
            )
            if persist:
                db.flush()
            # Restore status after registration helper if needed.
            run.status = "passed"
        return run

    # --------------------------------------------------------------- internals
    @staticmethod
    def _resolve_source(source_type_norm: str) -> ToolSource:
        aliases = {"custom": "imported", "mcp": "external_mcp"}
        value = aliases.get(source_type_norm, source_type_norm)
        try:
            return ToolSource(value)
        except ValueError:
            return ToolSource.IMPORTED

    def _persist_findings(self, db: Session, run: VerificationRun, finding_specs: list[dict[str, Any]]) -> list[SecurityFinding]:
        rows: list[SecurityFinding] = []
        for spec in finding_specs:
            row = SecurityFinding(
                tenant_id=run.tenant_id,
                verification_run_id=run.id,
                severity=spec["severity"],
                category=spec["category"],
                rule=spec["rule"][:120],
                message=spec["message"],
                blocking=spec["blocking"],
                details=spec.get("details") or {},
            )
            db.add(row)
            rows.append(row)
        db.flush()
        return rows

    def register_verified_candidate(
        self,
        db: Session,
        *,
        principal: Principal,
        candidate: dict[str, Any],
        manifest: dict[str, Any],
        verification: VerificationRun,
        source: ToolSource,
        suite_name: str = "independent_verification",
        test_cases: list[dict[str, Any]] | None = None,
    ) -> ToolRegistryRecord:
        """Register a passed candidate at VERIFIED trust without enabling execution."""
        require_scope(principal, "tools:create")
        if not verification.passed or not verification.eligible_for_registration:
            raise ValidationFailureError("Only independently verified candidates can be registered.")
        if verification.approval_required and source == ToolSource.AGENT_GENERATED:
            # Still allowed to register as VERIFIED, but never auto-activated.
            pass

        scope_value = candidate.get("registry_scope") or "personal"
        try:
            registry_scope = scope_value if isinstance(scope_value, RegistryScope) else RegistryScope(str(scope_value))
        except ValueError:
            registry_scope = RegistryScope.PERSONAL

        tool = self.registry.register_tool(
            db,
            principal=principal,
            namespace=manifest["namespace"],
            name=manifest["name"],
            description=manifest["description"],
            category=manifest["category"],
            registry_scope=registry_scope,
            source=source,
            project_id=candidate.get("project_id"),
            version=manifest["version"],
            input_schema=manifest["input_schema"],
            output_schema=manifest["output_schema"],
            source_code=manifest.get("source_code"),
            tags=manifest.get("tags") or [],
            dependencies=manifest.get("dependencies") or [],
            permissions=manifest.get("permissions") or [],
            license_spdx=manifest.get("license_spdx") or "UNLICENSED",
            origin_ref=str(candidate.get("origin_ref") or ""),
            trust_status=TrustStatus.VERIFIED,
            canonical_id=manifest.get("canonical_id"),
            source_repository=str(candidate.get("source_repository") or ""),
            source_mcp_server=str(candidate.get("source_mcp_server") or ""),
            original_tool_id=str(candidate.get("original_tool_id") or ""),
            runtime_requirements={
                **(candidate.get("runtime_requirements") or {}),
                "sandbox_mode": "isolated_subprocess_ast_sandbox",
                "verification_run_id": verification.id,
                "risk_level": verification.risk_level,
            },
            source_revision=str(candidate.get("source_revision") or ""),
        )
        # Registration creates UNTRUSTED/ANALYZED-style metadata; promote to VERIFIED only
        # because independent verification genuinely passed. Execution remains disabled
        # until an explicit lifecycle activation decision.
        tool.trust_status = TrustStatus.VERIFIED.value
        tool.security_status = "verified"
        tool.test_status = "passed"
        tool.execution_status = "not_verified"
        tool.lifecycle_status = "active"
        tool.deprecated_at = None
        tool.source = source.value

        provenance = db.scalar(
            select(ToolProvenance).where(ToolProvenance.tool_id == tool.id).order_by(ToolProvenance.created_at.desc()).limit(1)
        )
        if provenance is not None:
            provenance.license_spdx = manifest.get("license_spdx") or provenance.license_spdx
            provenance.author_identity = str(candidate.get("author") or principal.actor_id)[:200]
            provenance.artifact_sha256 = verification.source_code_hash
            provenance.verified_at = utc_now()
            provenance.notes = {
                "verification_run_id": verification.id,
                "task_id": verification.task_id,
                "delegation_id": verification.delegation_id,
                "risk_level": verification.risk_level,
                "approval_required": verification.approval_required,
                "source_type": source.value,
            }

        cases_passed = int((verification.security_summary or {}).get("findings_total", 0))  # informational only
        report = verification.report or {}
        passed_cases = len([c for c in report.get("case_results", []) if c.get("ok")])
        failed_cases = len([c for c in report.get("case_results", []) if not c.get("ok")])
        db.add(
            ToolTest(
                tenant_id=principal.tenant_id,
                tool_id=tool.id,
                version=tool.version,
                test_suite=suite_name[:120],
                status="passed",
                passed_count=passed_cases,
                failed_count=failed_cases,
                duration_ms=float((verification.latency or {}).get("avg_ms", 0.0) or 0.0),
                details={
                    "verification_run_id": verification.id,
                    "independent": True,
                    "reported_tests_ignored": True,
                    "cases": report.get("case_results", []),
                    "cases_passed_marker": cases_passed,
                },
            )
        )
        db.add(
            EvaluationRun(
                tenant_id=principal.tenant_id,
                target_type="tool",
                target_id=tool.id,
                suite_name=suite_name[:120],
                status="passed",
                score=verification.score,
                metrics={
                    "verification_score": verification.score,
                    "passed_cases": passed_cases,
                    "failed_cases": failed_cases,
                    **{k: v for k, v in (verification.latency or {}).items() if k in {"p50_ms", "p95_ms", "peak_memory_mb"}},
                },
                comparison={"verification_run_id": verification.id, "risk_level": verification.risk_level},
            )
        )

        verification.tool_id = tool.id
        for finding in db.scalars(select(SecurityFinding).where(SecurityFinding.verification_run_id == verification.id)):
            finding.tool_id = tool.id

        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool_intelligence.register_verified",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "canonical_id": tool.canonical_id,
                "verification_run_id": verification.id,
                "source": source.value,
                "risk_level": verification.risk_level,
                "execution_status": tool.execution_status,
            },
        )
        event_bus.publish(
            db,
            tenant_id=principal.tenant_id,
            event_type="tool.registered.verified",
            aggregate_type="tool",
            aggregate_id=tool.id,
            idempotency_key=f"tool-verified:{verification.id}",
            payload={
                "tool_id": tool.id,
                "canonical_id": tool.canonical_id,
                "source": source.value,
                "trust_status": tool.trust_status,
                "execution_status": tool.execution_status,
            },
        )
        db.flush()
        return tool

    def get_run(self, db: Session, *, principal: Principal, run_id: str) -> VerificationRun:
        run = db.get(VerificationRun, run_id)
        if run is None:
            raise NotFoundError(f"Verification run '{run_id}' not found.")
        require_tenant_match(principal, run.tenant_id)
        return run

    def list_runs(
        self,
        db: Session,
        *,
        principal: Principal,
        status: str | None = None,
        tool_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(VerificationRun).where(VerificationRun.tenant_id == principal.tenant_id)
        if status:
            stmt = stmt.where(VerificationRun.status == status)
        if tool_id:
            stmt = stmt.where(VerificationRun.tool_id == tool_id)
        rows = db.scalars(stmt.order_by(VerificationRun.started_at.desc()).limit(max(1, min(limit, 200))))
        return [serialize_verification(run) for run in rows]

    def list_findings(
        self,
        db: Session,
        *,
        principal: Principal,
        verification_run_id: str | None = None,
        tool_id: str | None = None,
        blocking: bool | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(SecurityFinding).where(SecurityFinding.tenant_id == principal.tenant_id)
        if verification_run_id:
            stmt = stmt.where(SecurityFinding.verification_run_id == verification_run_id)
        if tool_id:
            stmt = stmt.where(SecurityFinding.tool_id == tool_id)
        if blocking is not None:
            stmt = stmt.where(SecurityFinding.blocking.is_(blocking))
        rows = db.scalars(stmt.order_by(SecurityFinding.created_at.desc()).limit(max(1, min(limit, 500))))
        return [serialize_finding(row) for row in rows]
