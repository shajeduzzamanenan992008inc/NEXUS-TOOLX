"""Provider orchestration for the Supreme Central AI Orchestrator.

Never treats configuration as proof of availability. A live LLM provider is
available only after a real health probe reports healthy. The local
deterministic adapter is reported separately as non-LLM and can never satisfy
an independent-review or security-critical provider requirement.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.providers.adapters import (
    check_provider_health,
    is_provider_configured,
)
from models.router.engine import ModelIntelligenceRouter, RoutingRequirements
from storage.models import ModelProfile, ModelProvider


class ProviderCoordinator:
    def __init__(self, router: ModelIntelligenceRouter | None = None) -> None:
        self.router = router or ModelIntelligenceRouter()

    @staticmethod
    def _is_live(provider: ModelProvider) -> bool:
        return provider.provider_type != "local_deterministic"

    def inventory(self, db: Session, *, tenant_id: str) -> list[dict[str, Any]]:
        providers = list(
            db.scalars(
                select(ModelProvider).where(ModelProvider.tenant_id == tenant_id).order_by(ModelProvider.name.asc())
            )
        )
        rows: list[dict[str, Any]] = []
        for provider in providers:
            configured = is_provider_configured(provider.provider_type, provider.api_key_env, provider.is_local)
            live = self._is_live(provider)
            health = provider.health_status or "unknown"
            live_verified = bool(provider.enabled and configured and live and health == "healthy")
            rows.append(
                {
                    "id": provider.id,
                    "name": provider.name,
                    "provider_type": provider.provider_type,
                    "is_local": provider.is_local,
                    "is_real_model": live,
                    "enabled": provider.enabled,
                    "configured": configured,
                    "health_status": health,
                    "live_verified": live_verified,
                    "available": live_verified,
                    "deterministic_fallback_available": bool(
                        provider.enabled and provider.provider_type == "local_deterministic"
                    ),
                    "rate_limit_rpm": provider.rate_limit_rpm,
                    "credits_status": "not_probed",
                    "last_health_error": (provider.metadata_json or {}).get("last_health_error"),
                }
            )
        return rows

    async def probe_all(self, db: Session, *, tenant_id: str, timeout_seconds: float = 8.0) -> list[dict[str, Any]]:
        providers = list(
            db.scalars(
                select(ModelProvider).where(ModelProvider.tenant_id == tenant_id).order_by(ModelProvider.name.asc())
            )
        )
        results: list[dict[str, Any]] = []
        for provider in providers:
            if not provider.enabled:
                results.append(
                    {
                        "provider_id": provider.id,
                        "name": provider.name,
                        "provider_type": provider.provider_type,
                        "status": "disabled",
                        "healthy": False,
                        "configured": False,
                        "is_real_model": self._is_live(provider),
                    }
                )
                continue
            result = await check_provider_health(
                provider_type=provider.provider_type,
                base_url=provider.base_url,
                api_key_env=provider.api_key_env,
                is_local=provider.is_local,
                timeout_seconds=timeout_seconds,
            )
            health_status = str(result.get("status") or "unknown")
            provider.health_status = health_status
            meta = dict(provider.metadata_json or {})
            if result.get("detail"):
                meta["last_health_detail"] = str(result["detail"])[:500]
            if result.get("error_kind"):
                meta["last_health_error"] = str(result["error_kind"])[:200]
            else:
                meta.pop("last_health_error", None)
            provider.metadata_json = meta
            results.append(
                {
                    "provider_id": provider.id,
                    "name": provider.name,
                    "provider_type": provider.provider_type,
                    **result,
                }
            )
        db.flush()
        return results

    def select_for_task(
        self,
        db: Session,
        *,
        tenant_id: str,
        task_type: str,
        require_live: bool = True,
        require_private_local: bool = False,
        require_multimodal: bool = False,
        prefer_coding: bool = False,
        prefer_reasoning: bool = False,
    ) -> dict[str, Any]:
        """Pick a configured, probed-healthy provider; block instead of guessing."""
        req = RoutingRequirements(
            task_type=task_type,
            require_multimodal=require_multimodal,
            require_private_local=require_private_local,
            prefer_coding=prefer_coding,
            prefer_reasoning=prefer_reasoning,
            only_configured=True,
            allow_deterministic_fallback=not require_live,
        )
        ranked = self.router.rank_models(db, tenant_id=tenant_id, req=req)
        health_by_provider = {
            p.id: p.health_status
            for p in db.scalars(select(ModelProvider).where(ModelProvider.tenant_id == tenant_id))
        }
        eligible = []
        for cand in ranked:
            if cand.provider_type == "local_deterministic":
                continue
            if require_live and health_by_provider.get(cand.provider_id) != "healthy":
                continue
            eligible.append(cand)
        if not eligible:
            return {
                "available": False,
                "blocked": True,
                "reason": "no_configured_probed_healthy_provider",
                "task_type": task_type,
                "candidates_considered": len(ranked),
            }
        chosen = eligible[0]
        return {
            "available": True,
            "blocked": False,
            "provider_id": chosen.provider_id,
            "provider_name": chosen.provider_name,
            "provider_type": chosen.provider_type,
            "model_id": chosen.model_id,
            "score": chosen.score,
            "task_type": task_type,
            "eligible_count": len(eligible),
            "fallback_chain": [
                {"provider_id": c.provider_id, "model_id": c.model_id, "score": c.score} for c in eligible[:5]
            ],
        }

    def profile_count(self, db: Session, *, tenant_id: str) -> int:
        return len(list(db.scalars(select(ModelProfile).where(ModelProfile.tenant_id == tenant_id))))
