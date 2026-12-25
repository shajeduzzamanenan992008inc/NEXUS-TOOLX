"""Engines #4 & #5 — Strategic Planning Engine & Decision Intelligence Engine."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DecisionOption(BaseModel):
    name: str
    scores: dict[str, float] = Field(default_factory=dict)
    risks: list[str] = Field(default_factory=list)


class StrategicPlanningEngine:
    """Engine #4 — Builds phased dependency-aware plans with risks and exit criteria."""

    def build_plan(
        self,
        *,
        goal: str,
        constraints: list[str] | None = None,
        phases: list[str] | None = None,
    ) -> dict[str, Any]:
        default_phases = phases or [
            "Discovery & Audit",
            "Design & Security Review",
            "Incremental Implementation",
            "Verification & Benchmarking",
            "Controlled Rollout & Monitoring",
        ]
        plan_phases = []
        for i, title in enumerate(default_phases, start=1):
            plan_phases.append(
                {
                    "order": i,
                    "title": title,
                    "depends_on": [i - 1] if i > 1 else [],
                    "exit_criteria": f"Objective verification evidence recorded for '{title}'.",
                    "rollback_ready": i >= 3,
                }
            )
        return {
            "goal": goal,
            "constraints": constraints or [],
            "phases": plan_phases,
            "total_phases": len(plan_phases),
            "key_risks": [
                "Unverified assumptions may cause rework.",
                "Unbounded scope can delay verification milestones.",
                "External dependencies require failover and isolation.",
            ],
        }


class DecisionIntelligenceEngine:
    """Engine #5 — Weighted multi-criteria decision analysis (MCDA) with sensitivity info."""

    def analyze(
        self,
        *,
        question: str,
        criteria_weights: dict[str, float],
        options: list[DecisionOption],
    ) -> dict[str, Any]:
        total_w = sum(max(w, 0.0) for w in criteria_weights.values()) or 1.0
        norm_weights = {k: max(v, 0.0) / total_w for k, v in criteria_weights.items()}

        ranked = []
        for opt in options:
            breakdown: dict[str, float] = {}
            total = 0.0
            for crit, w in norm_weights.items():
                raw = float(opt.scores.get(crit, 0.0))
                contrib = round(raw * w, 4)
                breakdown[crit] = contrib
                total += contrib
            ranked.append(
                {
                    "name": opt.name,
                    "weighted_score": round(total, 4),
                    "breakdown": breakdown,
                    "risks": opt.risks,
                }
            )
        ranked.sort(key=lambda r: r["weighted_score"], reverse=True)
        margin = round(ranked[0]["weighted_score"] - ranked[1]["weighted_score"], 4) if len(ranked) > 1 else 0.0
        return {
            "question": question,
            "normalized_weights": {k: round(v, 4) for k, v in norm_weights.items()},
            "ranking": ranked,
            "top_option": ranked[0]["name"] if ranked else None,
            "decision_margin": margin,
            "sensitivity_note": (
                "Narrow margin (<0.05); validate assumptions and run small pilot before committing."
                if len(ranked) > 1 and margin < 0.05
                else "Clear quantitative separation under the stated weights."
            ),
        }
