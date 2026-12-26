"""Engine #16 — Model Intelligence Router.

Selects models based on task type, reasoning/coding/multimodal requirements,
context window, latency, cost, privacy tier, availability, and failover policies.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ExternalProviderError, ValidationFailureError
from models.providers.adapters import (
    CompletionRequest,
    CompletionResponse,
    classify_provider_error,
    invoke_provider_with_retry,
    is_provider_configured,
)
from storage.models import ModelProfile, ModelProvider, UsageMetric


class RoutingRequirements(BaseModel):
    task_type: str = "general"
    require_multimodal: bool = False
    min_context_window: int = 2048
    require_private_local: bool = False
    max_cost_per_1k_output: float | None = None
    max_latency_ms: float | None = None
    prefer_coding: bool = False
    prefer_reasoning: bool = False
    only_configured: bool = True
    allow_deterministic_fallback: bool = True


class RoutingCandidate(BaseModel):
    provider_id: str
    provider_name: str
    provider_type: str
    model_id: str
    display_name: str
    is_local: bool
    configured: bool
    score: float
    verified_capabilities: bool
    reasons: list[str] = Field(default_factory=list)


class _RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str, rpm: int) -> bool:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            bucket = [t for t in self._hits.get(key, []) if t > cutoff]
            if len(bucket) >= max(rpm, 1):
                self._hits[key] = bucket
                return False
            bucket.append(now)
            self._hits[key] = bucket
            return True


class ModelIntelligenceRouter:
    """Scores configured providers, enforces rate limits, and handles failover."""

    def __init__(self) -> None:
        self._limiter = _RateLimiter()

    def rank_models(
        self,
        db: Session,
        *,
        tenant_id: str,
        req: RoutingRequirements,
    ) -> list[RoutingCandidate]:
        rows = db.execute(
            select(ModelProfile, ModelProvider)
            .join(ModelProvider, ModelProfile.provider_id == ModelProvider.id)
            .where(
                ModelProfile.tenant_id == tenant_id,
                ModelProfile.enabled.is_(True),
                ModelProvider.enabled.is_(True),
            )
        ).all()

        candidates: list[RoutingCandidate] = []
        for profile, provider in rows:
            configured = is_provider_configured(provider.provider_type, provider.api_key_env, provider.is_local)
            if req.only_configured and not configured:
                continue
            if provider.provider_type == "local_deterministic" and not req.allow_deterministic_fallback:
                continue
            if req.require_private_local and not provider.is_local:
                continue
            if req.require_multimodal and not profile.multimodal:
                continue
            if profile.context_window < req.min_context_window:
                continue
            if req.max_cost_per_1k_output is not None and profile.cost_per_1k_output > req.max_cost_per_1k_output:
                continue
            if req.max_latency_ms is not None and profile.latency_ms_estimate > req.max_latency_ms:
                continue

            reasons: list[str] = []
            score = profile.reliability_score * 2.0
            if req.task_type.lower() in [s.lower() for s in (profile.task_strengths or [])]:
                score += 2.5
                reasons.append(f"strength_match:{req.task_type}")
            if req.prefer_reasoning:
                score += profile.reasoning_score * 3.0
                reasons.append("reasoning_weighted")
            if req.prefer_coding:
                score += profile.coding_score * 3.0
                reasons.append("coding_weighted")
            # Mild cost & latency efficiency bonuses
            score += max(0.0, 1.5 - profile.cost_per_1k_output * 50.0)
            score += max(0.0, 1.0 - profile.latency_ms_estimate / 5000.0)
            if provider.is_local:
                score += 0.3
                reasons.append("local_privacy")
            if provider.provider_type == "local_deterministic":
                score -= 2.0
                reasons.append("deterministic_fallback")

            candidates.append(
                RoutingCandidate(
                    provider_id=provider.id,
                    provider_name=provider.name,
                    provider_type=provider.provider_type,
                    model_id=profile.model_id,
                    display_name=profile.display_name,
                    is_local=provider.is_local,
                    configured=configured,
                    score=round(score, 3),
                    verified_capabilities=profile.verified_capabilities,
                    reasons=reasons,
                )
            )
        candidates.sort(key=lambda c: c.score, reverse=True)
        return candidates

    async def route_and_invoke(
        self,
        db: Session,
        *,
        tenant_id: str,
        prompt: str,
        requirements: RoutingRequirements,
        system: str = "",
        max_tokens: int = 1024,
    ) -> dict[str, Any]:
        candidates = self.rank_models(db, tenant_id=tenant_id, req=requirements)
        if not candidates:
            raise ValidationFailureError("No configured models satisfy the requested routing policy.")

        errors: list[dict[str, str]] = []
        for cand in candidates:
            provider = db.get(ModelProvider, cand.provider_id)
            if provider is None:
                continue
            if not self._limiter.allow(provider.id, provider.rate_limit_rpm):
                errors.append({"provider": provider.name, "error": "rate_limit_exceeded"})
                continue
            try:
                resp: CompletionResponse = await invoke_provider_with_retry(
                    provider_type=provider.provider_type,
                    base_url=provider.base_url,
                    api_key_env=provider.api_key_env,
                    timeout_seconds=provider.timeout_seconds,
                    req=CompletionRequest(
                        prompt=prompt,
                        system=system,
                        model_id=cand.model_id,
                        max_tokens=max_tokens,
                    ),
                )
                provider.health_status = "healthy"
                db.add(
                    UsageMetric(
                        tenant_id=tenant_id,
                        metric_name="model_invocation",
                        metric_value=resp.latency_ms,
                        unit="ms",
                        dimensions={
                            "provider": provider.name,
                            "model": resp.model_id,
                            "prompt_tokens": resp.prompt_tokens,
                            "completion_tokens": resp.completion_tokens,
                        },
                    )
                )
                db.flush()
                is_deterministic = provider.provider_type == "local_deterministic"
                return {
                    "selected": cand.model_dump(),
                    "response": {
                        "text": resp.text,
                        "model_id": resp.model_id,
                        "provider_type": resp.provider_type,
                        "latency_ms": resp.latency_ms,
                        "prompt_tokens": resp.prompt_tokens,
                        "completion_tokens": resp.completion_tokens,
                        "metadata": resp.raw_metadata or {},
                        "deterministic_fallback": is_deterministic,
                        "fallback_note": (
                            "Deterministic local adapter (not an LLM response) because no live provider was selected."
                            if is_deterministic
                            else "Live provider response."
                        ),
                    },
                    "failover_errors": errors,
                }
            except Exception as exc:
                kind = classify_provider_error(exc)
                if kind in {"authentication", "not_configured"}:
                    provider.health_status = "unconfigured"
                elif kind in {"rate_limit", "timeout", "network", "provider_error"}:
                    provider.health_status = "degraded"
                else:
                    provider.health_status = "unhealthy"
                errors.append({"provider": provider.name, "error_kind": kind, "error": str(exc)})
                continue

        raise ExternalProviderError("All candidate model providers failed.", details={"errors": errors})
