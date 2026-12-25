"""All 13 specialist agent definitions and real deterministic analysis behaviors."""

from __future__ import annotations

import re
from typing import Any

from core.types import EpistemicLabel, SpecialistRole

SPECIALIST_PROFILES: dict[SpecialistRole, dict[str, Any]] = {
    SpecialistRole.CHIEF_ORCHESTRATOR: {
        "name": "Chief Orchestrator",
        "focus": "Task decomposition, delegation, budget control, and synthesis.",
        "keywords": ["plan", "orchestrate", "coordinate", "multi", "end-to-end"],
    },
    SpecialistRole.RESEARCH: {
        "name": "Research Agent",
        "focus": "Multi-source evidence gathering, citations, and credibility scoring.",
        "keywords": ["research", "paper", "source", "evidence", "citation", "literature"],
    },
    SpecialistRole.SCIENTIST: {
        "name": "Scientist Agent",
        "focus": "Hypothesis formulation, experimental design, and statistical rigor.",
        "keywords": ["hypothesis", "experiment", "science", "stat", "measure", "proof"],
    },
    SpecialistRole.ENGINEERING: {
        "name": "Engineering Agent",
        "focus": "Architecture, reliability, dependencies, and systems design.",
        "keywords": ["architecture", "system", "deploy", "infra", "dependency", "design"],
    },
    SpecialistRole.CODING: {
        "name": "Coding Agent",
        "focus": "Code generation, debugging, refactoring, and static structure.",
        "keywords": ["code", "bug", "python", "typescript", "function", "api", "refactor"],
    },
    SpecialistRole.SECURITY: {
        "name": "Security Agent",
        "focus": "Threat modeling, authorization, sandboxing, and defensive controls.",
        "keywords": ["security", "auth", "vuln", "sandbox", "permission", "secret", "rbac"],
    },
    SpecialistRole.DATA: {
        "name": "Data Agent",
        "focus": "Schema design, pipelines, SQL optimization, and data quality.",
        "keywords": ["data", "sql", "database", "postgres", "vector", "metric", "analytics"],
    },
    SpecialistRole.STRATEGY: {
        "name": "Strategy Agent",
        "focus": "Trade-off matrices, prioritization, risk scoring, and roadmaps.",
        "keywords": ["strategy", "roadmap", "tradeoff", "priority", "cost", "decision"],
    },
    SpecialistRole.CRITIC: {
        "name": "Critic Agent",
        "focus": "Challenging assumptions, spotting gaps, contradictions, and overclaims.",
        "keywords": ["review", "critic", "flaw", "risk", "assumption", "audit"],
    },
    SpecialistRole.VERIFICATION: {
        "name": "Verification Agent",
        "focus": "Evidence verification, schema checks, and test/assertion validation.",
        "keywords": ["verify", "test", "assert", "validate", "check", "qa"],
    },
    SpecialistRole.SIMULATION: {
        "name": "Simulation Agent",
        "focus": "Scenario modeling, sensitivity analysis, and failure-mode forecasting.",
        "keywords": ["simulate", "forecast", "scenario", "model", "predict", "monte carlo"],
    },
    SpecialistRole.MEMORY: {
        "name": "Memory Agent",
        "focus": "Memory consolidation, deduplication, provenance, and retention.",
        "keywords": ["memory", "remember", "recall", "history", "knowledge", "graph"],
    },
    SpecialistRole.TOOL_ARCHITECT: {
        "name": "Tool Architect Agent",
        "focus": "Tool specification, composition DAGs, and MCP interoperability.",
        "keywords": ["tool", "mcp", "compose", "workflow", "schema", "factory", "plugin"],
    },
}


def run_specialist_analysis(
    role: SpecialistRole,
    task: str,
    context_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Execute structured role-specific analysis distinguishing facts/evidence from assumptions."""
    profile = SPECIALIST_PROFILES[role]
    tokens = set(re.findall(r"[a-z0-9]+", task.lower()))
    evidence_refs = [c.get("source", c.get("title", "memory")) for c in context_items if c.get("source") or c.get("title")]
    has_evidence = len(evidence_refs) > 0

    claims: list[dict[str, Any]] = []
    if role == SpecialistRole.SECURITY:
        risks = []
        for risky_word in ("exec", "eval", "shell", "password", "secret", "admin", "bypass", "disable", "untrusted"):
            if risky_word in tokens:
                risks.append(risky_word)
        claims.append(
            {
                "label": EpistemicLabel.EVIDENCE.value if risks else EpistemicLabel.ASSUMPTION.value,
                "statement": (
                    f"Detected security-sensitive term(s): {', '.join(risks)}. Enforce RBAC, sandbox, and approval gates."
                    if risks
                    else "No high-risk keyword flags detected in prompt; still enforce least privilege and runtime limits."
                ),
                "confidence": 0.8 if risks else 0.55,
            }
        )
    elif role == SpecialistRole.CRITIC:
        claims.append(
            {
                "label": EpistemicLabel.HYPOTHESIS.value,
                "statement": (
                    "External evidence sources were attached; verify source credibility and check for contradictions."
                    if has_evidence
                    else "No external evidence attached; treat conclusions as unverified hypotheses until tested."
                ),
                "confidence": 0.78,
            }
        )
    elif role == SpecialistRole.VERIFICATION:
        claims.append(
            {
                "label": EpistemicLabel.FACT.value if has_evidence else EpistemicLabel.ASSUMPTION.value,
                "statement": f"Found {len(evidence_refs)} contextual reference(s); require deterministic tests before marking VERIFIED.",
                "confidence": 0.85 if has_evidence else 0.6,
            }
        )
    else:
        claims.append(
            {
                "label": EpistemicLabel.EVIDENCE.value if has_evidence else EpistemicLabel.HYPOTHESIS.value,
                "statement": f"[{profile['name']}] Evaluated task under focus: {profile['focus']}",
                "confidence": 0.72 if has_evidence else 0.55,
            }
        )

    return {
        "role": role.value,
        "name": profile["name"],
        "focus": profile["focus"],
        "claims": claims,
        "evidence_refs": evidence_refs[:5],
        "recommended_next_step": f"Validate {role.value} output against tests, schemas, or primary evidence.",
    }
