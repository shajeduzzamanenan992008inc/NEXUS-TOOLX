"""Engines #14, #15, #18 — Multi-Agent Orchestrator, Collaboration & Consensus/Critic.

Strictly enforces execution budgets: max depth, max iterations, timeout,
cancellation checks, loop detection, and epistemic separation (majority != proof).
"""

from __future__ import annotations

import hashlib
import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

from agents.specialists.roster import SPECIALIST_PROFILES, run_specialist_analysis
from core.config import get_settings
from core.errors import BudgetExceededError, SecurityViolationError
from core.types import EpistemicLabel, SpecialistRole
from execution.monitoring.monitor import runtime_monitor


class TaskContract(BaseModel):
    task_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    objective: str
    max_depth: int = 3
    max_iterations: int = 8
    timeout_seconds: float = 30.0
    max_tokens: int = 16000
    selected_roles: list[SpecialistRole] = Field(default_factory=list)
    context_items: list[dict[str, Any]] = Field(default_factory=list)


class ConsensusCriticEngine:
    """Engine #18 — Separates evidence from opinions; never treats majority as proof."""

    def evaluate(self, contributions: list[dict[str, Any]]) -> dict[str, Any]:
        evidence_backed = 0
        assumption_only = 0
        disagreements: list[str] = []
        total_claims = 0

        for item in contributions:
            for claim in item.get("claims", []):
                total_claims += 1
                if claim.get("label") in {EpistemicLabel.FACT.value, EpistemicLabel.EVIDENCE.value}:
                    evidence_backed += 1
                else:
                    assumption_only += 1
            if item.get("role") == SpecialistRole.CRITIC.value:
                disagreements.append(item["claims"][0]["statement"]) if item.get("claims") else None

        evidence_ratio = round(evidence_backed / max(total_claims, 1), 3)
        status = "evidence_supported" if evidence_ratio >= 0.5 else "requires_verification"
        return {
            "status": status,
            "total_claims": total_claims,
            "evidence_backed_claims": evidence_backed,
            "assumption_or_hypothesis_claims": assumption_only,
            "evidence_ratio": evidence_ratio,
            "critic_notes": disagreements,
            "majority_is_proof": False,
            "verdict": (
                "Partial evidence support found; verify critical assertions with executable tests."
                if status == "evidence_supported"
                else "Insufficient empirical evidence; majority agreement alone is NOT accepted as proof."
            ),
        }


class AgentCollaborationEngine:
    """Engine #15 — Typed message passing with cycle/loop detection."""

    def __init__(self) -> None:
        self._seen_signatures: set[str] = set()

    def build_message(
        self,
        *,
        sender: str,
        recipient: str,
        task_id: str,
        payload: dict[str, Any],
        iteration: int,
    ) -> dict[str, Any]:
        sig = hashlib.sha256(f"{sender}:{recipient}:{task_id}:{sorted(payload.keys())}:{str(payload)}".encode()).hexdigest()
        if sig in self._seen_signatures:
            raise BudgetExceededError(f"Loop detected between '{sender}' and '{recipient}' on task '{task_id}'.")
        self._seen_signatures.add(sig)
        return {
            "message_id": uuid.uuid4().hex[:12],
            "task_id": task_id,
            "sender": sender,
            "recipient": recipient,
            "iteration": iteration,
            "signature": sig[:16],
            "payload": payload,
        }


class MultiAgentOrchestrator:
    """Engine #14 — Decomposes tasks across specialist agents with strict budgets."""

    def __init__(self) -> None:
        self._critic = ConsensusCriticEngine()

    def select_specialists(self, objective: str) -> list[SpecialistRole]:
        low = objective.lower()
        chosen: list[SpecialistRole] = [SpecialistRole.CHIEF_ORCHESTRATOR]
        for role, info in SPECIALIST_PROFILES.items():
            if role in {SpecialistRole.CHIEF_ORCHESTRATOR, SpecialistRole.CRITIC, SpecialistRole.VERIFICATION}:
                continue
            if any(kw in low for kw in info["keywords"]):
                chosen.append(role)
        # Always append independent critic and verification roles.
        if len(chosen) == 1:
            chosen.extend([SpecialistRole.RESEARCH, SpecialistRole.ENGINEERING])
        chosen.extend([SpecialistRole.CRITIC, SpecialistRole.VERIFICATION])
        return chosen[:8]

    def execute_contract(self, contract: TaskContract) -> dict[str, Any]:
        settings = get_settings()
        max_iter = min(contract.max_iterations, settings.max_agent_iterations)
        max_timeout = min(contract.timeout_seconds, settings.max_workflow_timeout_seconds)
        if contract.max_depth > settings.max_agent_depth:
            raise BudgetExceededError(
                f"Requested depth {contract.max_depth} exceeds policy limit {settings.max_agent_depth}."
            )

        roles = contract.selected_roles or self.select_specialists(contract.objective)
        if len(roles) > max_iter:
            roles = roles[:max_iter]

        exec_id = f"ma_{contract.task_id}"
        runtime_monitor.register_execution(exec_id, "multi_agent", "orchestrator")
        collab = AgentCollaborationEngine()
        start = time.perf_counter()
        contributions: list[dict[str, Any]] = []
        messages: list[dict[str, Any]] = []

        try:
            for idx, role in enumerate(roles, start=1):
                if runtime_monitor.is_cancelled(exec_id):
                    raise SecurityViolationError(f"Multi-agent task '{contract.task_id}' was cancelled.")
                if (time.perf_counter() - start) > max_timeout:
                    raise BudgetExceededError(f"Multi-agent task exceeded timeout ({max_timeout}s).")

                analysis = run_specialist_analysis(role, contract.objective, contract.context_items)
                contributions.append(analysis)
                msg = collab.build_message(
                    sender=role.value,
                    recipient=SpecialistRole.CHIEF_ORCHESTRATOR.value,
                    task_id=contract.task_id,
                    payload={"claims_count": len(analysis["claims"])},
                    iteration=idx,
                )
                messages.append(msg)
        finally:
            runtime_monitor.finish_execution(exec_id)

        consensus = self._critic.evaluate(contributions)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return {
            "task_id": contract.task_id,
            "objective": contract.objective,
            "budget": {
                "max_depth": contract.max_depth,
                "max_iterations": max_iter,
                "timeout_seconds": max_timeout,
                "iterations_used": len(contributions),
            },
            "specialists": [r.value for r in roles],
            "contributions": contributions,
            "messages": messages,
            "consensus": consensus,
            "duration_ms": elapsed_ms,
        }
