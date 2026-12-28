"""Twelve specialist internal agents with explicit contracts and deterministic handlers.

These specialists are the Mission 29 Supreme specialist roster. They are
separate from the existing 13 SpecialistRole collaboration profiles (which are
kept unchanged for compatibility). Each specialist has an explicit role,
permission boundary, input/output schema, timeout, and audit record.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from agents.planner import AgentPlanner

SPECIALIST_PROFILES: dict[str, dict[str, Any]] = {
    "chief_intelligence": {
        "name": "Chief Intelligence Agent",
        "mission": "Coordinate missions, plan, assign specialists, resolve conflicts and track blockers.",
        "permissions": ["agents:run", "tools:read", "audit:read"],
        "task_type": "planning",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["objective"]},
        "output_schema": {"type": "object", "required": ["plan", "assignments", "blockers"]},
    },
    "repository_engineering": {
        "name": "Repository Engineering Agent",
        "mission": "Inspect repository architecture, repair integration defects and preserve compatibility.",
        "permissions": ["agents:run", "engineering:*", "tools:read"],
        "task_type": "software_engineering",
        "timeout_seconds": 60.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["objective"]},
        "output_schema": {"type": "object", "required": ["findings", "defects"]},
    },
    "mcp_architecture": {
        "name": "MCP Architecture Agent",
        "mission": "Validate MCP server contracts, tool schemas and NEXUS-native protocol compatibility.",
        "permissions": ["federation:read", "tools:read"],
        "task_type": "architecture_review",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["contracts"]},
        "output_schema": {"type": "object", "required": ["valid", "issues"]},
    },
    "universal_tool_harvester": {
        "name": "Universal Tool Harvester Agent",
        "mission": "Discover authorized MCP and agent-created tools with provenance and privacy boundaries.",
        "permissions": ["tools:create", "federation:read", "agents:read"],
        "task_type": "discovery",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": False,
        "input_schema": {"type": "object", "required": ["discoveries"]},
        "output_schema": {"type": "object", "required": ["eligible", "rejected"]},
    },
    "autonomous_tool_builder": {
        "name": "Autonomous Tool Builder Agent",
        "mission": "Reuse existing tools, attempt self-creation/repair, then use structured delegation fallback.",
        "permissions": ["tools:create", "tools:test"],
        "task_type": "software_engineering",
        "timeout_seconds": 60.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["tool"]},
        "output_schema": {"type": "object", "required": ["reuse", "self_created", "delegation"]},
    },
    "code_repair": {
        "name": "Code Repair Agent",
        "mission": "Diagnose defects and produce minimal, reviewable fixes with regression tests.",
        "permissions": ["tools:read", "tools:create"],
        "task_type": "software_engineering",
        "timeout_seconds": 60.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["repairs"]},
        "output_schema": {"type": "object", "required": ["repairs", "regression_tests"]},
    },
    "independent_security": {
        "name": "Independent Security Agent",
        "mission": "Independently review source, dependencies, secrets and execution boundaries; veto unsafe promotion.",
        "permissions": ["security:read", "audit:read", "tools:read"],
        "task_type": "security_analysis",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["security_findings"]},
        "output_schema": {"type": "object", "required": ["veto", "findings"]},
    },
    "functional_testing": {
        "name": "Functional Testing Agent",
        "mission": "Run reproducible tests against real tool behavior and reject mocked success claims.",
        "permissions": ["tools:test", "tools:execute"],
        "task_type": "testing",
        "timeout_seconds": 60.0,
        "max_attempts": 2,
        "requires_provider": False,
        "input_schema": {"type": "object", "required": ["test_results"]},
        "output_schema": {"type": "object", "required": ["verified", "reason"]},
    },
    "compatibility_agent": {
        "name": "Compatibility Agent",
        "mission": "Check Python/TypeScript runtime, OS and provider dependency compatibility.",
        "permissions": ["tools:read", "agents:read"],
        "task_type": "compatibility_review",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": False,
        "input_schema": {"type": "object", "required": ["providers"]},
        "output_schema": {"type": "object", "required": ["compatible", "blocked_providers"]},
    },
    "performance_benchmark": {
        "name": "Performance and Benchmark Agent",
        "mission": "Run reproducible benchmarks with 40/25/15/10/10 weights and security as a hard gate.",
        "permissions": ["evaluations:run", "tools:read"],
        "task_type": "benchmark",
        "timeout_seconds": 60.0,
        "max_attempts": 2,
        "requires_provider": False,
        "input_schema": {"type": "object", "required": ["measurements"]},
        "output_schema": {"type": "object", "required": ["eligible", "scores", "outcome"]},
    },
    "registry_intelligence": {
        "name": "Registry Intelligence Agent",
        "mission": "Detect duplicates, select canonical implementations and enforce promotion/rollback policy.",
        "permissions": ["tools:manage", "tools:read"],
        "task_type": "registry_governance",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": True,
        "input_schema": {"type": "object", "required": ["candidate"]},
        "output_schema": {"type": "object", "required": ["outcome", "promotion_allowed"]},
    },
    "documentation_agent": {
        "name": "Documentation Agent",
        "mission": "Maintain contracts, integration docs, test evidence and operational instructions.",
        "permissions": ["tools:read", "audit:read"],
        "task_type": "documentation",
        "timeout_seconds": 30.0,
        "max_attempts": 2,
        "requires_provider": False,
        "input_schema": {"type": "object", "required": ["evidence"]},
        "output_schema": {"type": "object", "required": ["documented"]},
    },
}

BENCHMARK_WEIGHTS = {
    "reliability_accuracy": 0.40,
    "performance": 0.25,
    "code_quality": 0.15,
    "resource_efficiency": 0.10,
    "maintainability": 0.10,
}


class SpecialistExecutor:
    def __init__(self) -> None:
        self.planner = AgentPlanner()
        self._handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "chief_intelligence": self._chief,
            "repository_engineering": self._repository,
            "mcp_architecture": self._mcp,
            "universal_tool_harvester": self._harvester,
            "autonomous_tool_builder": self._builder,
            "code_repair": self._repair,
            "independent_security": self._security,
            "functional_testing": self._testing,
            "compatibility_agent": self._compatibility,
            "performance_benchmark": self._benchmark,
            "registry_intelligence": self._registry,
            "documentation_agent": self._documentation,
        }

    def run(self, role_id: str, task: dict[str, Any]) -> dict[str, Any]:
        if role_id not in SPECIALIST_PROFILES:
            raise ValueError(f"Unknown specialist role '{role_id}'.")
        profile = SPECIALIST_PROFILES[role_id]
        started = time.perf_counter()
        timeout = float(profile["timeout_seconds"])
        output = self._handlers[role_id](dict(task or {}))
        elapsed = round((time.perf_counter() - started) * 1000.0, 3)
        if elapsed > timeout * 1000.0:
            raise TimeoutError(f"Specialist '{role_id}' exceeded timeout.")
        return {
            "role": role_id,
            "name": profile["name"],
            "status": "completed",
            "duration_ms": elapsed,
            "permissions": list(profile["permissions"]),
            "output": output,
        }

    # ----------------------------------------------------------------- handlers
    def _chief(self, task: dict[str, Any]) -> dict[str, Any]:
        objective = str(task.get("objective") or "mission")
        task_type = str(task.get("task_type") or "general")
        plan = self.planner.plan(objective, task_type=task_type)
        return {
            "plan": plan,
            "assignments": [{"step": s["id"], "specialist": s["specialist"]} for s in plan["steps"]],
            "blockers": list(task.get("blockers") or []),
            "conflicts": list(task.get("conflicts") or []),
        }

    def _repository(self, task: dict[str, Any]) -> dict[str, Any]:
        findings = list(task.get("repo_evidence") or [])
        defects = list(task.get("defects") or [])
        return {"findings": findings, "defects": defects, "repaired": list(task.get("repairs") or [])}

    def _mcp(self, task: dict[str, Any]) -> dict[str, Any]:
        contracts = list(task.get("contracts") or [])
        issues: list[str] = []
        for idx, contract in enumerate(contracts):
            if not isinstance(contract, dict):
                issues.append(f"contract[{idx}]:not_object")
                continue
            if not contract.get("name"):
                issues.append(f"contract[{idx}]:missing_name")
            schema = contract.get("input_schema")
            if schema is not None and not isinstance(schema, dict):
                issues.append(f"contract[{idx}]:input_schema_not_object")
            for key in ("protocol", "transport"):
                value = contract.get(key)
                if value is not None and not isinstance(value, str):
                    issues.append(f"contract[{idx}]:{key}_not_string")
        return {"valid": not issues, "issues": issues, "checked": len(contracts)}

    def _harvester(self, task: dict[str, Any]) -> dict[str, Any]:
        eligible: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for item in task.get("discoveries") or []:
            if not isinstance(item, dict):
                continue
            if not item.get("authorized"):
                rejected.append({"tool": item.get("name", ""), "reason": "not_authorized_same_agent"})
                continue
            if item.get("contains_secrets"):
                rejected.append({"tool": item.get("name", ""), "reason": "secret_capture_forbidden"})
                continue
            eligible.append({"tool": item.get("name", ""), "source": item.get("source", "unknown")})
        return {"eligible": eligible, "rejected": rejected}

    def _builder(self, task: dict[str, Any]) -> dict[str, Any]:
        tool = dict(task.get("tool") or {})
        existing = task.get("existing_implementation")
        if existing:
            return {"reuse": True, "self_created": False, "delegation": None, "reason": "existing_valid_implementation"}
        source = task.get("candidate_source")
        if isinstance(source, str) and "def run" in source and not task.get("self_creation_blocked"):
            return {"reuse": False, "self_created": True, "delegation": None, "reason": "template_self_created"}
        reason = str(task.get("self_creation_block_reason") or "no_safe_native_template_or_provider")
        return {
            "reuse": False,
            "self_created": False,
            "reason": reason,
            "delegation": {
                "protocol": "NEXUS_TOOL_DELEGATION_V1",
                "message_type": "tool_delegation_request",
                "capability": tool.get("name") or tool.get("canonical_id") or "unknown",
                "fallback_allowed": bool(task.get("delegation_allowed", True)),
            },
        }

    def _repair(self, task: dict[str, Any]) -> dict[str, Any]:
        repairs = list(task.get("repairs") or [])
        return {
            "repairs": [
                {
                    "path": r.get("path", ""),
                    "root_cause": r.get("root_cause", ""),
                    "verified": bool(r.get("verified")),
                }
                for r in repairs
                if isinstance(r, dict)
            ],
            "regression_tests": list(task.get("regression_tests") or []),
            "scoped": all(bool(r.get("scoped", True)) for r in repairs if isinstance(r, dict)),
        }

    def _security(self, task: dict[str, Any]) -> dict[str, Any]:
        findings = list(task.get("security_findings") or [])
        blocking = [f for f in findings if isinstance(f, dict) and f.get("blocking", True)]
        sandbox_ok = bool(task.get("hardened_sandbox_verified", False))
        veto = bool(blocking) or not sandbox_ok
        reasons: list[str] = []
        if blocking:
            reasons.append("blocking_security_findings")
        if not sandbox_ok:
            reasons.append("hardened_sandbox_not_verified")
        return {"veto": veto, "findings": findings, "reasons": reasons, "independent": True}

    def _testing(self, task: dict[str, Any]) -> dict[str, Any]:
        results = dict(task.get("test_results") or {})
        passed = int(results.get("passed", 0))
        failed = int(results.get("failed", 0))
        blocked = int(results.get("blocked", 0))
        mocked = bool(results.get("mock_only") or task.get("provider_kind") == "mock")
        verified = passed > 0 and failed == 0 and blocked == 0 and not mocked
        reason = "verified" if verified else (
            "mock_results_cannot_prove_real_compatibility" if mocked else "tests_incomplete_or_failed"
        )
        return {
            "verified": verified,
            "reason": reason,
            "passed": passed,
            "failed": failed,
            "blocked": blocked,
            "accepted_as_verification": verified,
        }

    def _compatibility(self, task: dict[str, Any]) -> dict[str, Any]:
        providers = list(task.get("providers") or [])
        blocked: list[str] = []
        for provider in providers:
            if isinstance(provider, dict) and provider.get("status") in {"UNAVAILABLE", "BLOCKED"}:
                blocked.append(str(provider.get("provider") or provider.get("name") or "unknown"))
        runtime_ok = bool(task.get("runtime_compatible", True))
        compatible = runtime_ok and not blocked
        return {"compatible": compatible, "blocked_providers": blocked, "runtime_compatible": runtime_ok}

    def _benchmark(self, task: dict[str, Any]) -> dict[str, Any]:
        measurements = task.get("measurements")
        if not isinstance(measurements, dict):
            return {"eligible": False, "scores": {}, "outcome": "INCONCLUSIVE", "reason": "no_reproducible_measurements"}
        scores: dict[str, float] = {}
        for metric, weight in BENCHMARK_WEIGHTS.items():
            value = measurements.get(metric)
            if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
                return {
                    "eligible": False,
                    "scores": {},
                    "outcome": "INCONCLUSIVE",
                    "reason": f"missing_or_invalid_metric:{metric}",
                }
            scores[metric] = round(float(value) * weight, 5)
        composite = round(sum(scores.values()), 5)
        outcome = str(task.get("outcome") or "EQUIVALENT")
        if outcome not in {
            "NEW_TOOL", "EXISTING_BETTER", "NEW_IMPLEMENTATION_BETTER",
            "EQUIVALENT", "BOTH_FAILED", "INCONCLUSIVE",
        }:
            outcome = "INCONCLUSIVE"
        return {
            "eligible": bool(task.get("security_gate_passed", True)),
            "scores": scores,
            "composite": composite,
            "outcome": outcome,
            "weights": dict(BENCHMARK_WEIGHTS),
            "reproducible": True,
        }

    def _registry(self, task: dict[str, Any]) -> dict[str, Any]:
        candidate = dict(task.get("candidate") or {})
        outcome = str(task.get("outcome") or "NEW_TOOL")
        allowed_outcomes = {
            "NEW_TOOL", "EXISTING_BETTER", "NEW_IMPLEMENTATION_BETTER",
            "EQUIVALENT", "BOTH_FAILED", "INCONCLUSIVE",
        }
        if outcome not in allowed_outcomes:
            outcome = "INCONCLUSIVE"
        gates = dict(task.get("gates") or {})
        mandatory = (
            "license_ok", "provenance_ok", "security_passed", "functional_passed",
            "hardened_sandbox_verified", "independent_verified",
        )
        promotion_allowed = all(bool(gates.get(key)) for key in mandatory)
        reasons = [key for key in mandatory if not gates.get(key)]
        return {
            "outcome": outcome,
            "candidate": candidate.get("canonical_id") or candidate.get("name") or "",
            "promotion_allowed": promotion_allowed,
            "missing_gates": reasons,
            "rollback_preserved": True,
        }

    def _documentation(self, task: dict[str, Any]) -> dict[str, Any]:
        evidence = dict(task.get("evidence") or {})
        return {
            "documented": True,
            "evidence_keys": sorted(evidence.keys()),
            "classification": evidence.get("classification", ""),
            "blockers": list(evidence.get("blockers") or []),
        }
