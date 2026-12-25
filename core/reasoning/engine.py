"""Engines #2 & #3 — Reasoning Support Engine & Meta-Reasoning Evaluation Engine."""

from __future__ import annotations

import re
from typing import Any

from core.types import EpistemicLabel


class ReasoningSupportEngine:
    """Engine #2 — Structures problems into premises, constraints, hypotheses, and test plans."""

    def structure(self, problem: str, *, evidence: list[str] | None = None) -> dict[str, Any]:
        ev = [e.strip() for e in (evidence or []) if e.strip()]
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", problem.strip()) if s.strip()]
        constraints = [s for s in sentences if re.search(r"\b(must|never|cannot|limit|budget|require|only)\b", s, re.I)]
        assumptions = [s for s in sentences if re.search(r"\b(assume|assuming|suppose|probably|likely|if)\b", s, re.I)]
        questions = [s for s in sentences if s.endswith("?")]

        steps = [
            {"step": 1, "phase": "problem_framing", "label": EpistemicLabel.FACT.value, "summary": sentences[0] if sentences else problem},
            {"step": 2, "phase": "constraint_extraction", "label": EpistemicLabel.FACT.value, "items": constraints or ["No explicit hard constraints detected; confirm safety and budget limits."]},
            {"step": 3, "phase": "evidence_inventory", "label": EpistemicLabel.EVIDENCE.value if ev else EpistemicLabel.ASSUMPTION.value, "items": ev or ["No primary evidence provided yet."]},
            {"step": 4, "phase": "hypothesis_check", "label": EpistemicLabel.HYPOTHESIS.value, "summary": "Form falsifiable hypotheses and verify against executable tests or authoritative sources."},
            {"step": 5, "phase": "verification_gate", "label": EpistemicLabel.CONCLUSION.value, "summary": "Accept conclusion only after deterministic checks pass and risks are disclosed."},
        ]
        return {
            "problem": problem,
            "constraints": constraints,
            "explicit_assumptions": assumptions,
            "open_questions": questions,
            "evidence_count": len(ev),
            "structured_steps": steps,
        }


class MetaReasoningEvaluationEngine:
    """Engine #3 — Audits reasoning traces for unsupported claims, missing evidence, and overconfidence."""

    def evaluate_trace(self, *, reasoning_text: str, evidence_count: int = 0, claimed_confidence: float = 0.7) -> dict[str, Any]:
        low = reasoning_text.lower()
        overclaim_terms = [t for t in ("guaranteed", "100%", "always", "never fails", "proven beyond doubt", "perfect", "superintelligent") if t in low]
        hedging_terms = [t for t in ("probably", "might", "uncertain", "estimate", "hypothesis", "assume") if t in low]

        issues: list[str] = []
        penalty = 0.0
        if evidence_count == 0:
            issues.append("No primary evidence attached to support reasoning claims.")
            penalty += 0.25
        if overclaim_terms:
            issues.append(f"Detected potentially overconfident language: {', '.join(overclaim_terms)}.")
            penalty += 0.2
        if claimed_confidence > 0.85 and evidence_count < 2:
            issues.append("High confidence claimed (>0.85) with fewer than 2 evidence items.")
            penalty += 0.2
        if len(reasoning_text.strip()) < 40:
            issues.append("Reasoning trace is too brief to verify logical transitions.")
            penalty += 0.15

        calibrated_confidence = round(max(0.05, min(0.99, claimed_confidence - penalty)), 3)
        quality_score = round(max(0.0, 1.0 - penalty), 3)
        return {
            "quality_score": quality_score,
            "claimed_confidence": claimed_confidence,
            "calibrated_confidence": calibrated_confidence,
            "evidence_count": evidence_count,
            "overclaim_flags": overclaim_terms,
            "uncertainty_markers": hedging_terms,
            "issues": issues,
            "recommendation": "revise_with_evidence" if quality_score < 0.7 else "acceptable_with_verification",
        }
