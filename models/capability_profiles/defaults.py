"""Seed provider adapters and capability profiles without claiming unverified capabilities."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from models.providers.adapters import is_provider_configured
from storage.models import ModelProfile, ModelProvider


def seed_default_providers(db: Session, tenant_id: str) -> int:
    settings = get_settings()
    providers_spec = [
        {
            "name": "openai",
            "provider_type": "openai",
            "base_url": settings.openai_base_url,
            "api_key_env": "OPENAI_API_KEY",
            "is_local": False,
            "privacy_tier": "external_cloud",
            "profiles": [
                {
                    "model_id": "gpt-4.1",
                    "display_name": "OpenAI GPT-4.1",
                    "task_strengths": ["reasoning", "coding", "planning"],
                    "reasoning_score": 0.9,
                    "coding_score": 0.9,
                    "multimodal": True,
                    "context_window": 128000,
                    "cost_per_1k_input": 0.002,
                    "cost_per_1k_output": 0.008,
                }
            ],
        },
        {
            "name": "anthropic",
            "provider_type": "anthropic",
            "base_url": settings.anthropic_base_url,
            "api_key_env": "ANTHROPIC_API_KEY",
            "is_local": False,
            "privacy_tier": "external_cloud",
            "profiles": [
                {
                    "model_id": "claude-sonnet-4-20250514",
                    "display_name": "Anthropic Claude Sonnet 4",
                    "task_strengths": ["reasoning", "coding", "review"],
                    "reasoning_score": 0.92,
                    "coding_score": 0.93,
                    "multimodal": True,
                    "context_window": 200000,
                    "cost_per_1k_input": 0.003,
                    "cost_per_1k_output": 0.015,
                }
            ],
        },
        {
            "name": "gemini",
            "provider_type": "gemini",
            "base_url": settings.gemini_base_url,
            "api_key_env": "GEMINI_API_KEY",
            "is_local": False,
            "privacy_tier": "external_cloud",
            "profiles": [
                {
                    "model_id": "gemini-2.5-pro",
                    "display_name": "Google Gemini 2.5 Pro",
                    "task_strengths": ["reasoning", "research", "multimodal"],
                    "reasoning_score": 0.91,
                    "coding_score": 0.89,
                    "multimodal": True,
                    "context_window": 1000000,
                    "cost_per_1k_input": 0.00125,
                    "cost_per_1k_output": 0.01,
                }
            ],
        },
        {
            "name": "ollama-local",
            "provider_type": "ollama",
            "base_url": settings.ollama_base_url,
            "api_key_env": None,
            "is_local": True,
            "privacy_tier": "private_local",
            "profiles": [
                {
                    "model_id": "llama3.1:8b",
                    "display_name": "Ollama Local Llama 3.1 8B",
                    "task_strengths": ["privacy", "general", "offline"],
                    "reasoning_score": 0.65,
                    "coding_score": 0.62,
                    "multimodal": False,
                    "context_window": 128000,
                    "cost_per_1k_input": 0.0,
                    "cost_per_1k_output": 0.0,
                }
            ],
        },
        {
            "name": "nexus-local-deterministic",
            "provider_type": "local_deterministic",
            "base_url": "local://deterministic",
            "api_key_env": None,
            "is_local": True,
            "privacy_tier": "private_local",
            "profiles": [
                {
                    "model_id": "nexus-deterministic-v1",
                    "display_name": "Local Deterministic Adapter (Non-LLM)",
                    "task_strengths": ["offline_test", "routing_check"],
                    "reasoning_score": 0.25,
                    "coding_score": 0.2,
                    "multimodal": False,
                    "context_window": 32768,
                    "latency_ms_estimate": 5.0,
                    "cost_per_1k_input": 0.0,
                    "cost_per_1k_output": 0.0,
                }
            ],
        },
    ]
    created = 0
    for spec in providers_spec:
        prov = db.scalar(
            select(ModelProvider).where(
                ModelProvider.tenant_id == tenant_id,
                ModelProvider.name == spec["name"],
            )
        )
        configured = is_provider_configured(spec["provider_type"], spec["api_key_env"], spec["is_local"])
        health = "ready" if spec["provider_type"] == "local_deterministic" else ("configured" if configured and not spec["is_local"] else "unverified")
        if prov is None:
            prov = ModelProvider(
                tenant_id=tenant_id,
                name=spec["name"],
                provider_type=spec["provider_type"],
                base_url=spec["base_url"],
                api_key_env=spec["api_key_env"],
                is_local=spec["is_local"],
                privacy_tier=spec["privacy_tier"],
                health_status=health,
                metadata_json={"configured": configured},
            )
            db.add(prov)
            db.flush()
            created += 1

        for prof in spec["profiles"]:
            exists = db.scalar(
                select(ModelProfile).where(
                    ModelProfile.provider_id == prov.id,
                    ModelProfile.model_id == prof["model_id"],
                )
            )
            if exists is None:
                db.add(
                    ModelProfile(
                        tenant_id=tenant_id,
                        provider_id=prov.id,
                        model_id=prof["model_id"],
                        display_name=prof["display_name"],
                        task_strengths=prof["task_strengths"],
                        reasoning_score=prof["reasoning_score"],
                        coding_score=prof["coding_score"],
                        multimodal=prof["multimodal"],
                        context_window=prof["context_window"],
                        latency_ms_estimate=prof.get("latency_ms_estimate", 1200.0),
                        cost_per_1k_input=prof["cost_per_1k_input"],
                        cost_per_1k_output=prof["cost_per_1k_output"],
                        verified_capabilities=(spec["provider_type"] == "local_deterministic"),
                    )
                )
    db.flush()
    return created
