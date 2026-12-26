"""Engine #1 — Cognitive Orchestrator.

Unifies intent analysis, memory lookup, tool discovery, reasoning structure,
strategic planning, context assembly, model routing selection, and bounded
multi-agent analysis into a single transparent orchestration pipeline.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract
from core.context.engine import ContextIntelligenceEngine
from core.planning.engine import StrategicPlanningEngine
from core.reasoning.engine import MetaReasoningEvaluationEngine, ReasoningSupportEngine
from core.types import Principal
from engines.research.engine import ResearchIntelligenceEngine
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from memory.engine import PersistentMemoryEngine
from models.router.engine import ModelIntelligenceRouter, RoutingRequirements


def analyze_intent(objective: str) -> dict[str, Any]:
    """Deterministic keyword-based intent analysis shared by orchestrator and agent pipeline."""
    low = objective.lower()
    intents: list[str] = []
    mapping = {
        "coding": ("code", "python", "typescript", "bug", "refactor", "api", "function"),
        "research": ("research", "evidence", "paper", "source", "citation", "analyze"),
        "security": ("security", "auth", "sandbox", "audit", "vuln", "permission"),
        "tool_creation": ("create tool", "build tool", "new tool", "factory", "mcp"),
        "data_analysis": ("stats", "data", "sql", "metric", "math", "simulate"),
        "planning": ("plan", "roadmap", "strategy", "architecture", "design"),
    }
    for intent, kws in mapping.items():
        if any(k in low for k in kws):
            intents.append(intent)
    return {
        "primary_intent": intents[0] if intents else "general",
        "detected_intents": intents or ["general"],
        "prefer_coding": "coding" in intents,
        "prefer_reasoning": bool({"research", "planning", "security"} & set(intents)),
    }


class CognitiveOrchestrator:
    """Central intelligence coordinator connecting all NEXUS TOOLX layers."""

    def __init__(self) -> None:
        self.reasoning = ReasoningSupportEngine()
        self.meta_reasoning = MetaReasoningEvaluationEngine()
        self.planning = StrategicPlanningEngine()
        self.context = ContextIntelligenceEngine()
        self.memory = PersistentMemoryEngine()
        self.tools = UniversalToolDiscoveryEngine()
        self.research = ResearchIntelligenceEngine()
        self.router = ModelIntelligenceRouter()
        self.multi_agent = MultiAgentOrchestrator()

    def analyze_intent(self, objective: str) -> dict[str, Any]:
        return analyze_intent(objective)

    def orchestrate(
        self,
        db: Session,
        *,
        principal: Principal,
        objective: str,
        max_agents: int = 5,
        include_private_local_only: bool = False,
    ) -> dict[str, Any]:
        intent = self.analyze_intent(objective)
        memories = self.memory.search_memories(db, principal=principal, query=objective, limit=8) if principal.has_scope("memory:read") else []
        recommended_tools = self.tools.recommend(db, principal=principal, intent=objective, limit=6)
        sources = self.research.list_sources(db, principal=principal, limit=10) if principal.has_scope("research:read") else []

        context_packet = self.context.assemble(
            objective=objective,
            memories=memories,
            tools=recommended_tools,
            research_sources=sources,
        )
        reasoning_frame = self.reasoning.structure(
            objective,
            evidence=[s["title"] for s in sources[:5]],
        )
        plan = self.planning.build_plan(goal=objective, constraints=reasoning_frame["constraints"])
        ranked_models = self.router.rank_models(
            db,
            tenant_id=principal.tenant_id,
            req=RoutingRequirements(
                task_type=intent["primary_intent"],
                prefer_coding=intent["prefer_coding"],
                prefer_reasoning=intent["prefer_reasoning"],
                require_private_local=include_private_local_only,
                only_configured=True,
                allow_deterministic_fallback=True,
            ),
        )
        multi_agent_result = self.multi_agent.execute_contract(
            TaskContract(
                objective=objective,
                max_iterations=max(2, min(max_agents, 8)),
                context_items=[
                    *[{"title": m["title"], "source": m.get("source", "")} for m in memories[:4]],
                    *[{"title": s["title"], "source": s.get("url", s["title"])} for s in sources[:4]],
                ],
            )
        )
        meta_eval = self.meta_reasoning.evaluate_trace(
            reasoning_text=f"{objective}. {multi_agent_result['consensus']['verdict']}",
            evidence_count=len(sources),
            claimed_confidence=0.75 if sources else 0.55,
        )
        return {
            "objective": objective,
            "intent": intent,
            "context_packet": context_packet,
            "reasoning": reasoning_frame,
            "plan": plan,
            "model_candidates": [c.model_dump() for c in ranked_models[:4]],
            "recommended_tools": recommended_tools,
            "multi_agent": multi_agent_result,
            "meta_reasoning": meta_eval,
        }
