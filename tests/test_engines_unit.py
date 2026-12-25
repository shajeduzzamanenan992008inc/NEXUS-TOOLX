"""Unit tests covering core cognitive, reasoning, planning, memory, multi-agent, and ops engines."""

from __future__ import annotations

import pytest

from agents.collaboration.engine import (
    AgentCollaborationEngine,
    MultiAgentOrchestrator,
    TaskContract,
)
from core.context.engine import ContextIntelligenceEngine
from core.errors import BudgetExceededError
from core.intelligence.catalog import ALL_30_ENGINES
from core.planning.engine import DecisionIntelligenceEngine, DecisionOption, StrategicPlanningEngine
from core.reasoning.engine import MetaReasoningEvaluationEngine, ReasoningSupportEngine
from core.types import SpecialistRole
from engines.research.engine import KnowledgeSynthesisEngine
from engines.simulation.engine import PredictionSimulationEngine
from memory.engine import compute_local_embedding, contains_secret, cosine_similarity


@pytest.mark.unit
def test_all_30_engines_registered_and_unique():
    assert len(ALL_30_ENGINES) == 30
    nums = [e.engine_number for e in ALL_30_ENGINES]
    ids = [e.engine_id for e in ALL_30_ENGINES]
    assert nums == list(range(1, 31))
    assert len(set(ids)) == 30


@pytest.mark.unit
def test_reasoning_and_meta_reasoning():
    rs = ReasoningSupportEngine()
    framed = rs.structure(
        "We must isolate untrusted code. Assume memory is bounded?",
        evidence=["OWASP Sandbox Guide"],
    )
    assert len(framed["constraints"]) >= 1
    assert framed["evidence_count"] == 1
    assert len(framed["structured_steps"]) == 5

    meta = MetaReasoningEvaluationEngine()
    audit = meta.evaluate_trace(
        reasoning_text="This is guaranteed to be 100% perfect and never fails.",
        evidence_count=0,
        claimed_confidence=0.95,
    )
    assert audit["calibrated_confidence"] < 0.5
    assert len(audit["overclaim_flags"]) >= 2
    assert audit["recommendation"] == "revise_with_evidence"


@pytest.mark.unit
def test_strategic_planning_and_decision_analysis():
    plan = StrategicPlanningEngine().build_plan(goal="Launch NEXUS v1", constraints=["zero secret leaks"])
    assert plan["total_phases"] == 5
    assert plan["phases"][1]["depends_on"] == [1]

    dec = DecisionIntelligenceEngine().analyze(
        question="Select vector store",
        criteria_weights={"cost": 0.4, "simplicity": 0.6},
        options=[
            DecisionOption(name="pgvector", scores={"cost": 0.9, "simplicity": 0.95}),
            DecisionOption(name="separate_cluster", scores={"cost": 0.4, "simplicity": 0.3}),
        ],
    )
    assert dec["top_option"] == "pgvector"
    assert dec["decision_margin"] > 0.4


@pytest.mark.unit
def test_context_packing_dedup_and_budget():
    ctx = ContextIntelligenceEngine().assemble(
        objective="Build API",
        memories=[
            {"id": "1", "category": "semantic", "title": "Auth rule", "content": "Use Argon2"},
            {"id": "2", "category": "semantic", "title": "Auth rule", "content": "Duplicate ignored"},
            {"id": "3", "category": "semantic", "title": "Huge note", "content": "x" * 1000},
        ],
        tools=[],
        max_chars=120,
    )
    assert len(ctx["memories"]) == 1
    assert ctx["used_chars"] <= 120


@pytest.mark.unit
def test_knowledge_synthesis_contradiction_detection():
    out = KnowledgeSynthesisEngine().synthesize(
        topic="Index latency",
        sources=[
            {"title": "Bench A", "epistemic_label": "evidence", "credibility_score": 0.9, "excerpt": "HNSW vector index improves latency queries consistently under load."},
            {"title": "Bench B", "epistemic_label": "evidence", "credibility_score": 0.8, "excerpt": "HNSW vector index does not improve latency queries consistently under load."},
        ],
    )
    assert len(out["contradictions"]) == 1
    assert out["status"] == "synthesized_with_contradictions"


@pytest.mark.unit
def test_monte_carlo_reproducibility():
    sim = PredictionSimulationEngine()
    r1 = sim.monte_carlo(scenario_name="S", base_value=100, seed=7, trials=100, steps=6)
    r2 = sim.monte_carlo(scenario_name="S", base_value=100, seed=7, trials=100, steps=6)
    assert r1["summary"] == r2["summary"]
    assert r1["summary"]["p10"] <= r1["summary"]["median"] <= r1["summary"]["p90"]


@pytest.mark.unit
def test_embedding_similarity_and_secret_scanner():
    v1 = compute_local_embedding("postgresql pgvector semantic memory search")
    v2 = compute_local_embedding("postgresql pgvector vector search")
    v3 = compute_local_embedding("audio waveform microphone transcription")
    assert cosine_similarity(v1, v2) > cosine_similarity(v1, v3)
    assert contains_secret("api_key = 'sk-1234567890abcdefghijklmnop'") is True
    assert contains_secret("Use Argon2id for hashing user passwords safely.") is False


@pytest.mark.unit
def test_multi_agent_budgets_loop_detection_and_consensus():
    ma = MultiAgentOrchestrator()
    out = ma.execute_contract(TaskContract(objective="Review security architecture and code", max_iterations=6))
    assert out["consensus"]["majority_is_proof"] is False
    assert SpecialistRole.CRITIC.value in out["specialists"]
    assert SpecialistRole.VERIFICATION.value in out["specialists"]

    with pytest.raises(BudgetExceededError):
        ma.execute_contract(TaskContract(objective="Too deep", max_depth=99))

    collab = AgentCollaborationEngine()
    collab.build_message(sender="a", recipient="b", task_id="t1", payload={"x": 1}, iteration=1)
    with pytest.raises(BudgetExceededError):
        collab.build_message(sender="a", recipient="b", task_id="t1", payload={"x": 1}, iteration=2)
