"""Deterministic task planner for internal agents.

Replaces the broken self-import compatibility stub. Produces an ordered,
dependency-aware plan that the central orchestrator can execute sequentially
or dispatch in parallel when steps are independent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PlanStep:
    id: str
    title: str
    specialist: str
    depends_on: list[str] = field(default_factory=list)
    parallel_safe: bool = False
    timeout_seconds: float = 30.0
    status: str = "pending"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgentPlanner:
    """Builds a bounded, explicit plan from mission objectives or task types."""

    def plan(self, objective: str, *, task_type: str = "general", max_steps: int = 8) -> dict[str, Any]:
        text = str(objective or "").strip()
        if not text:
            raise ValueError("objective is required.")
        bounded = max(1, min(int(max_steps), 12))

        if task_type == "rea_temporary_recovery":
            steps = [
                PlanStep("inspect", "Inspect tool source, license and provider contract", "repository_engineering", parallel_safe=True),
                PlanStep("classify", "Classify provider, license and sandbox eligibility", "compatibility_agent", ["inspect"], parallel_safe=True),
                PlanStep("self_create", "Attempt self-creation or repair before delegation", "autonomous_tool_builder", ["inspect"]),
                PlanStep("test", "Run functional verification or record blocked test", "functional_testing_agent", ["classify", "self_create"]),
                PlanStep("security", "Independently review security and veto unsafe results", "independent_security_agent", ["self_create"], parallel_safe=True),
                PlanStep("benchmark", "Benchmark only verified and comparable implementations", "performance_benchmark_agent", ["test", "security"]),
                PlanStep("document", "Record evidence, classification and blockers", "documentation_agent", ["benchmark"]),
            ]
        elif task_type == "duplicate_comparison":
            steps = [
                PlanStep("normalize", "Normalize contracts and detect semantic duplicates", "registry_intelligence_agent", parallel_safe=True),
                PlanStep("security", "Run independent security gate for both implementations", "independent_security_agent", ["normalize"], parallel_safe=True),
                PlanStep("benchmark", "Run reproducible head-to-head benchmark", "performance_benchmark_agent", ["normalize", "security"]),
                PlanStep("select", "Select canonical implementation with evidence", "registry_intelligence_agent", ["benchmark"]),
            ]
        else:
            steps = [
                PlanStep("research", "Analyze the objective and repository evidence", "repository_engineering", parallel_safe=True),
                PlanStep("plan", "Create bounded implementation plan", "chief_intelligence", ["research"]),
                PlanStep("implement", "Implement or repair in scoped files", "autonomous_tool_builder", ["plan"]),
                PlanStep("verify", "Run tests and independent security review", "functional_testing_agent", ["implement"]),
                PlanStep("report", "Aggregate results and document blockers", "documentation_agent", ["verify"]),
            ]
        steps = steps[:bounded]
        return {
            "objective": text[:4000],
            "task_type": task_type,
            "steps": [s.to_dict() for s in steps],
            "parallel_groups": [
                [s.id for s in steps if s.parallel_safe and not s.depends_on],
                [s.id for s in steps if s.parallel_safe and s.depends_on],
            ],
        }
