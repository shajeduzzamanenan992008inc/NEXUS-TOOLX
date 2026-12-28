"""Hybrid AI provider governance for Mission 30.

Configuration is never treated as availability. Only a live LLM provider whose
health was actually probed as healthy is reported as available/selectable under
the default policy. ``local_deterministic`` is reported separately as a
non-LLM offline fallback and can never satisfy a ``require_live`` task.

This service wraps the existing ``ProviderCoordinator`` (inventory, probing,
routing) and adds tenant policy (offline-first / local-only / hybrid /
external-only), budget/rate enforcement, failover planning, an auditable usage
ledger, and real provider invocation with honest deterministic fallback.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import NotFoundError, ValidationFailureError
from core.types import Principal, UserRole, utc_now
from engines.autonomous.providers import ProviderCoordinator
from engines.mission30.common import as_utc, iso
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope
from models.providers.adapters import (
    CompletionRequest,
    classify_provider_error,
    invoke_provider,
    invoke_provider_with_retry,
)
from models.router.engine import RoutingRequirements
from storage.models import (
    Mission30ProviderPolicy,
    Mission30ProviderUsage,
    ModelProfile,
    ModelProvider,
)

POLICY_MODES = ("offline_first", "local_only", "hybrid", "external_only")
_ADMIN_ROLES = {UserRole.ADMIN, UserRole.OPERATOR}
_UNPROBED_ALLOWED_HEALTH = {"configured", "unverified", "unknown"}
_TERMINAL_USAGE_STATUSES = {"completed", "failed"}
_SPEND_STATUSES = {"routed", "completed"}
_DEFAULT_POLICY: dict[str, Any] = {
    "mode": "offline_first",
    "allow_external_providers": True,
    "allow_local_providers": True,
    "allow_deterministic_fallback": True,
    "require_probed_healthy": True,
    "max_cost_per_task_usd": 0.25,
    "daily_budget_usd": 10.0,
    "monthly_budget_usd": 100.0,
    "max_tokens_per_task": 4000,
    "rate_limit_rpm": 60,
    "preferred_provider_order": [],
    "blocked_providers": [],
}


def serialize_policy(row: Mission30ProviderPolicy | None, tenant_id: str) -> dict[str, Any]:
    values = dict(_DEFAULT_POLICY)
    if row is not None:
        values.update(
            {
                "mode": row.mode,
                "allow_external_providers": row.allow_external_providers,
                "allow_local_providers": row.allow_local_providers,
                "allow_deterministic_fallback": row.allow_deterministic_fallback,
                "require_probed_healthy": row.require_probed_healthy,
                "max_cost_per_task_usd": row.max_cost_per_task_usd,
                "daily_budget_usd": row.daily_budget_usd,
                "monthly_budget_usd": row.monthly_budget_usd,
                "max_tokens_per_task": row.max_tokens_per_task,
                "rate_limit_rpm": row.rate_limit_rpm,
                "preferred_provider_order": list(row.preferred_provider_order or []),
                "blocked_providers": list(row.blocked_providers or []),
            }
        )
    return {
        "tenant_id": tenant_id,
        **values,
        "updated_by": row.updated_by if row is not None else "",
        "updated_at": iso(row.updated_at) if row is not None else None,
        "availability_rule": (
            "Only live providers with probed health_status='healthy' are reported available; "
            "local_deterministic is a non-LLM fallback."
        ),
    }


def serialize_usage(row: Mission30ProviderUsage) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "provider_id": row.provider_id,
        "provider_name": row.provider_name,
        "provider_type": row.provider_type,
        "model_id": row.model_id,
        "task_type": row.task_type,
        "route_mode": row.route_mode,
        "status": row.status,
        "prompt_tokens": row.prompt_tokens,
        "completion_tokens": row.completion_tokens,
        "estimated_cost_usd": row.estimated_cost_usd,
        "actual_cost_usd": row.actual_cost_usd,
        "latency_ms": row.latency_ms,
        "fallback_used": row.fallback_used,
        "detail": row.detail or {},
        "created_at": iso(row.created_at),
    }


def _string_list(raw: Any, *, field: str, limit_items: int = 20, limit_len: int = 160) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValidationFailureError(f"{field} must be a list of strings.")
    cleaned: list[str] = []
    for item in raw[:limit_items]:
        text = str(item or "").strip()
        if not text:
            continue
        if len(text) > limit_len:
            raise ValidationFailureError(f"{field} entries are limited to {limit_len} characters.")
        if text not in cleaned:
            cleaned.append(text)
    return cleaned


class HybridProviderService:
    def __init__(self, coordinator: ProviderCoordinator | None = None) -> None:
        self.coordinator = coordinator or ProviderCoordinator()

    # --------------------------------------------------------------- policy
    def _policy_row(self, db: Session, tenant_id: str) -> Mission30ProviderPolicy | None:
        return db.scalar(
            select(Mission30ProviderPolicy).where(Mission30ProviderPolicy.tenant_id == tenant_id)
        )

    def _policy_values(self, db: Session, tenant_id: str) -> dict[str, Any]:
        row = self._policy_row(db, tenant_id)
        return serialize_policy(row, tenant_id)

    def get_policy(self, db: Session, *, principal: Principal) -> dict[str, Any]:
        require_scope(principal, "models:read")
        row = self._policy_row(db, principal.tenant_id)
        if row is None:
            row = Mission30ProviderPolicy(tenant_id=principal.tenant_id, updated_by="system.default")
            db.add(row)
            db.flush()
        return serialize_policy(row, principal.tenant_id)

    def update_policy(self, db: Session, *, principal: Principal, changes: dict[str, Any]) -> dict[str, Any]:
        require_role(principal, _ADMIN_ROLES)
        require_scope(principal, "models:route")
        if not isinstance(changes, dict):
            raise ValidationFailureError("Policy update must be an object.")
        allowed_keys = set(_DEFAULT_POLICY)
        unknown = sorted(set(changes) - allowed_keys)
        if unknown:
            raise ValidationFailureError("Unknown provider policy field(s): " + ", ".join(unknown))
        row = self._policy_row(db, principal.tenant_id)
        if row is None:
            row = Mission30ProviderPolicy(tenant_id=principal.tenant_id)
            db.add(row)
        if "mode" in changes:
            mode = str(changes["mode"] or "").strip().lower()
            if mode not in POLICY_MODES:
                raise ValidationFailureError("mode must be one of: " + ", ".join(POLICY_MODES))
            row.mode = mode
        for bool_key in (
            "allow_external_providers",
            "allow_local_providers",
            "allow_deterministic_fallback",
            "require_probed_healthy",
        ):
            if bool_key in changes:
                value = changes[bool_key]
                if not isinstance(value, bool):
                    raise ValidationFailureError(f"{bool_key} must be a boolean.")
                setattr(row, bool_key, value)
        for money_key in ("max_cost_per_task_usd", "daily_budget_usd", "monthly_budget_usd"):
            if money_key in changes:
                try:
                    value_f = float(changes[money_key])
                except (TypeError, ValueError) as exc:
                    raise ValidationFailureError(f"{money_key} must be a number.") from exc
                if value_f < 0 or value_f > 1_000_000:
                    raise ValidationFailureError(f"{money_key} must be between 0 and 1,000,000.")
                setattr(row, money_key, value_f)
        if "max_tokens_per_task" in changes:
            try:
                tokens = int(changes["max_tokens_per_task"])
            except (TypeError, ValueError) as exc:
                raise ValidationFailureError("max_tokens_per_task must be an integer.") from exc
            if tokens < 1 or tokens > 200_000:
                raise ValidationFailureError("max_tokens_per_task must be between 1 and 200000.")
            row.max_tokens_per_task = tokens
        if "rate_limit_rpm" in changes:
            try:
                rpm = int(changes["rate_limit_rpm"])
            except (TypeError, ValueError) as exc:
                raise ValidationFailureError("rate_limit_rpm must be an integer.") from exc
            if rpm < 1 or rpm > 100_000:
                raise ValidationFailureError("rate_limit_rpm must be between 1 and 100000.")
            row.rate_limit_rpm = rpm
        if "preferred_provider_order" in changes:
            row.preferred_provider_order = _string_list(
                changes["preferred_provider_order"], field="preferred_provider_order"
            )
        if "blocked_providers" in changes:
            row.blocked_providers = _string_list(changes["blocked_providers"], field="blocked_providers")
        row.updated_by = principal.actor_id
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.provider_policy_updated",
            resource_type="mission30_provider_policy",
            resource_id=row.id,
            details={"fields": sorted(changes.keys()), "mode": row.mode},
        )
        return serialize_policy(row, principal.tenant_id)

    # ------------------------------------------------------------- inventory
    def _policy_allows_provider(self, policy: dict[str, Any], row: dict[str, Any]) -> tuple[bool, str]:
        is_deterministic = row.get("provider_type") == "local_deterministic"
        if is_deterministic:
            if policy["mode"] == "external_only":
                return False, "mode_external_only_disables_deterministic"
            if not policy["allow_deterministic_fallback"]:
                return False, "deterministic_fallback_disabled"
            return True, ""
        is_local = bool(row.get("is_local"))
        if policy["mode"] == "local_only" and not is_local:
            return False, "mode_local_only_blocks_external"
        if policy["mode"] == "external_only" and is_local:
            return False, "mode_external_only_blocks_local"
        if is_local and not policy["allow_local_providers"]:
            return False, "local_providers_disabled"
        if not is_local and not policy["allow_external_providers"]:
            return False, "external_providers_disabled"
        blocked = {str(b).lower() for b in policy.get("blocked_providers") or []}
        if str(row.get("name", "")).lower() in blocked or str(row.get("id", "")).lower() in blocked:
            return False, "provider_blocked_by_policy"
        return True, ""

    def inventory(self, db: Session, *, principal: Principal) -> dict[str, Any]:
        require_scope(principal, "models:read")
        policy = self._policy_values(db, principal.tenant_id)
        rows = self.coordinator.inventory(db, tenant_id=principal.tenant_id)
        annotated: list[dict[str, Any]] = []
        for row in rows:
            allowed, reason = self._policy_allows_provider(policy, row)
            is_deterministic = row.get("provider_type") == "local_deterministic"
            annotated.append(
                {
                    **row,
                    "allowed_by_policy": allowed,
                    "policy_blocked_reason": reason or None,
                    "configured_but_not_available": bool(row.get("configured") and not row.get("available")),
                    "selection_basis": (
                        "non_llm_deterministic_fallback"
                        if is_deterministic
                        else "probed_healthy_live_llm"
                        if row.get("available")
                        else "not_available"
                    ),
                }
            )
        live_available = [
            r for r in annotated if r.get("is_real_model") and r.get("available") and r.get("allowed_by_policy")
        ]
        deterministic_rows = [
            r
            for r in annotated
            if r.get("provider_type") == "local_deterministic"
            and r.get("deterministic_fallback_available")
            and r.get("allowed_by_policy")
        ]
        return {
            "policy": policy,
            "providers": annotated,
            "live_available": len(live_available),
            "live_available_providers": [r["name"] for r in live_available],
            "configured_not_probed_or_unhealthy": len(
                [r for r in annotated if r.get("is_real_model") and r.get("configured") and not r.get("available")]
            ),
            "deterministic_fallback_available": bool(deterministic_rows),
            "deterministic_fallback_non_llm": True,
            "availability_rule": policy["availability_rule"],
        }

    async def probe_all(
        self, db: Session, *, principal: Principal, timeout_seconds: float = 8.0
    ) -> dict[str, Any]:
        require_role(principal, _ADMIN_ROLES)
        require_scope(principal, "models:route")
        timeout = max(1.0, min(float(timeout_seconds or 8.0), 30.0))
        results = await self.coordinator.probe_all(
            db, tenant_id=principal.tenant_id, timeout_seconds=timeout
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.providers_probed",
            resource_type="tenant",
            resource_id=principal.tenant_id,
            details={
                "results": [
                    {
                        "name": r.get("name"),
                        "status": r.get("status"),
                        "healthy": bool(r.get("healthy")),
                        "is_real_model": bool(r.get("is_real_model")),
                    }
                    for r in results
                ]
            },
        )
        db.flush()
        return {
            "results": results,
            "live_available": len(
                [r for r in results if r.get("healthy") and r.get("is_real_model")]
            ),
            "deterministic_non_llm": len(
                [r for r in results if r.get("status") == "deterministic_fallback"]
            ),
        }

    # ---------------------------------------------------------------- budgets
    def _usage_rows(self, db: Session, tenant_id: str) -> list[Mission30ProviderUsage]:
        return list(
            db.scalars(
                select(Mission30ProviderUsage)
                .where(Mission30ProviderUsage.tenant_id == tenant_id)
                .order_by(Mission30ProviderUsage.created_at.desc())
            )
        )

    @staticmethod
    def _usage_amount(row: Mission30ProviderUsage) -> float:
        if float(row.actual_cost_usd or 0.0) > 0:
            return float(row.actual_cost_usd)
        return float(row.estimated_cost_usd or 0.0)

    def _budgets(self, rows: list[Mission30ProviderUsage], now: datetime) -> dict[str, Any]:
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = day_start.replace(day=1)
        minute_ago = now - timedelta(seconds=60)
        daily = 0.0
        monthly = 0.0
        last_minute = 0
        for row in rows:
            stamp = as_utc(row.created_at)
            if stamp is None:
                continue
            if row.status in _SPEND_STATUSES:
                amount = self._usage_amount(row)
                if stamp >= day_start:
                    daily += amount
                if stamp >= month_start:
                    monthly += amount
            if stamp >= minute_ago and row.status in _SPEND_STATUSES:
                last_minute += 1
        return {
            "daily_spend_usd": round(daily, 6),
            "monthly_spend_usd": round(monthly, 6),
            "requests_last_minute": last_minute,
            "computed_at": iso(now),
        }

    # ---------------------------------------------------------------- routing
    @staticmethod
    def _provider_exclusion_reason(
        row: dict[str, Any], policy: dict[str, Any]
    ) -> str | None:
        is_deterministic = row.get("provider_type") == "local_deterministic"
        if is_deterministic:
            return None
        allowed, reason = (
            (True, "")
            if policy["mode"] != "local_only" or row.get("is_local")
            else (False, "mode_local_only_blocks_external")
        )
        if policy["mode"] == "local_only" and not row.get("is_local"):
            return "mode_local_only_blocks_external"
        if policy["mode"] == "external_only" and row.get("is_local"):
            return "mode_external_only_blocks_local"
        if row.get("is_local") and not policy["allow_local_providers"]:
            return "local_providers_disabled"
        if not row.get("is_local") and not policy["allow_external_providers"]:
            return "external_providers_disabled"
        blocked = {str(b).lower() for b in policy.get("blocked_providers") or []}
        if str(row.get("name", "")).lower() in blocked or str(row.get("id", "")).lower() in blocked:
            return "provider_blocked_by_policy"
        return reason or None

    def _build_live_candidates(
        self,
        db: Session,
        *,
        principal: Principal,
        policy: dict[str, Any],
        task_type: str,
        require_private_local: bool,
        require_multimodal: bool,
        prefer_coding: bool,
        prefer_reasoning: bool,
        prompt_tokens_est: int,
        completion_tokens_est: int,
        budgets: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[Mission30ProviderUsage]]:
        inventory = self.coordinator.inventory(db, tenant_id=principal.tenant_id)
        inv_by_id = {row["id"]: row for row in inventory}
        usage_rows = self._usage_rows(db, principal.tenant_id)
        profiles = {
            (p.provider_id, p.model_id): p
            for p in db.scalars(select(ModelProfile).where(ModelProfile.tenant_id == principal.tenant_id))
        }
        req = RoutingRequirements(
            task_type=task_type,
            require_multimodal=require_multimodal,
            require_private_local=require_private_local or policy["mode"] == "local_only",
            prefer_coding=prefer_coding,
            prefer_reasoning=prefer_reasoning,
            only_configured=True,
            allow_deterministic_fallback=False,
        )
        ranked = self.coordinator.router.rank_models(db, tenant_id=principal.tenant_id, req=req)
        preferred = {str(v).lower(): idx for idx, v in enumerate(policy.get("preferred_provider_order") or [])}
        exclusions: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []

        now = utc_now()
        window_start = now - timedelta(seconds=60)
        provider_minute_counts: dict[str, int] = {}

        # Report providers blocked by policy even before ranking so operators can see why.
        for inv in inventory:
            if inv.get("provider_type") == "local_deterministic":
                continue
            reason = self._provider_exclusion_reason(inv, policy)
            if reason:
                exclusions.append({"provider": inv["name"], "provider_id": inv["id"], "reason": reason})

        for cand in ranked:
            inv = inv_by_id.get(cand.provider_id)
            if inv is None:
                continue
            if cand.provider_type == "local_deterministic" or not inv.get("is_real_model"):
                continue
            policy_reason = self._provider_exclusion_reason(inv, policy)
            if policy_reason:
                continue
            if not inv.get("enabled"):
                exclusions.append({"provider": inv["name"], "provider_id": inv["id"], "reason": "provider_disabled"})
                continue
            if not inv.get("configured"):
                exclusions.append({"provider": inv["name"], "provider_id": inv["id"], "reason": "not_configured"})
                continue
            health = str(inv.get("health_status") or "unknown")
            probed_healthy = bool(inv.get("available"))
            if not probed_healthy:
                if policy.get("require_probed_healthy", True):
                    exclusions.append(
                        {
                            "provider": inv["name"],
                            "provider_id": inv["id"],
                            "reason": "not_probed_healthy",
                            "health_status": health,
                        }
                    )
                    continue
                if health not in _UNPROBED_ALLOWED_HEALTH:
                    exclusions.append(
                        {
                            "provider": inv["name"],
                            "provider_id": inv["id"],
                            "reason": "provider_unhealthy",
                            "health_status": health,
                        }
                    )
                    continue
            if require_private_local and not inv.get("is_local"):
                exclusions.append(
                    {"provider": inv["name"], "provider_id": inv["id"], "reason": "not_private_local"}
                )
                continue
            profile = profiles.get((cand.provider_id, cand.model_id))
            cost_in = float(profile.cost_per_1k_input) if profile is not None else 0.0
            cost_out = float(profile.cost_per_1k_output) if profile is not None else 0.0
            latency_est = float(profile.latency_ms_estimate) if profile is not None else 0.0
            est_cost = round(
                prompt_tokens_est / 1000.0 * cost_in + completion_tokens_est / 1000.0 * cost_out, 6
            )
            if est_cost > float(policy["max_cost_per_task_usd"]):
                exclusions.append(
                    {
                        "provider": inv["name"],
                        "provider_id": inv["id"],
                        "model_id": cand.model_id,
                        "reason": "per_task_budget_exceeded",
                        "estimated_cost_usd": est_cost,
                    }
                )
                continue
            if budgets["daily_spend_usd"] + est_cost > float(policy["daily_budget_usd"]):
                exclusions.append(
                    {
                        "provider": inv["name"],
                        "provider_id": inv["id"],
                        "model_id": cand.model_id,
                        "reason": "daily_budget_exceeded",
                        "estimated_cost_usd": est_cost,
                    }
                )
                continue
            if budgets["monthly_spend_usd"] + est_cost > float(policy["monthly_budget_usd"]):
                exclusions.append(
                    {
                        "provider": inv["name"],
                        "provider_id": inv["id"],
                        "model_id": cand.model_id,
                        "reason": "monthly_budget_exceeded",
                        "estimated_cost_usd": est_cost,
                    }
                )
                continue
            if budgets["requests_last_minute"] >= int(policy["rate_limit_rpm"]):
                exclusions.append(
                    {
                        "provider": inv["name"],
                        "provider_id": inv["id"],
                        "model_id": cand.model_id,
                        "reason": "rate_limit_exceeded",
                    }
                )
                continue
            if cand.provider_id not in provider_minute_counts:
                provider_minute_counts[cand.provider_id] = sum(
                    1
                    for row in usage_rows
                    if row.provider_id == cand.provider_id
                    and row.status in _SPEND_STATUSES
                    and as_utc(row.created_at) is not None
                    and as_utc(row.created_at) >= window_start
                )
            if provider_minute_counts[cand.provider_id] >= int(inv.get("rate_limit_rpm") or 60):
                exclusions.append(
                    {
                        "provider": inv["name"],
                        "provider_id": inv["id"],
                        "model_id": cand.model_id,
                        "reason": "provider_rate_limit_exceeded",
                    }
                )
                continue
            order_key = min(
                preferred.get(str(inv["name"]).lower(), 10_000),
                preferred.get(str(inv["id"]).lower(), 10_000),
            )
            candidates.append(
                {
                    "provider_id": inv["id"],
                    "provider_name": inv["name"],
                    "provider_type": inv["provider_type"],
                    "model_id": cand.model_id,
                    "display_name": cand.display_name,
                    "score": cand.score,
                    "is_local": bool(inv.get("is_local")),
                    "probed_healthy": probed_healthy,
                    "health_status": health,
                    "estimated_cost_usd": est_cost,
                    "prompt_tokens_est": prompt_tokens_est,
                    "completion_tokens_est": completion_tokens_est,
                    "cost_per_1k_input": cost_in,
                    "cost_per_1k_output": cost_out,
                    "latency_ms_estimate": latency_est,
                    "preferred_order_index": order_key,
                    "score_reasons": list(cand.reasons or []),
                }
            )
        candidates.sort(key=lambda c: (c["preferred_order_index"], -float(c["score"])))
        return candidates, exclusions, usage_rows

    @staticmethod
    def _deterministic_row(
        db: Session, inventory: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        for row in inventory:
            if row.get("provider_type") == "local_deterministic" and row.get("enabled"):
                return row
        return None

    def _build_plan(
        self,
        db: Session,
        *,
        principal: Principal,
        task_type: str,
        require_live: bool,
        require_private_local: bool,
        require_multimodal: bool,
        prefer_coding: bool,
        prefer_reasoning: bool,
        max_tokens: int,
        estimated_prompt_tokens: int | None,
        estimated_completion_tokens: int | None,
        policy: dict[str, Any],
    ) -> dict[str, Any]:
        task_norm = str(task_type or "general").strip().lower()[:64] or "general"
        if max_tokens is None:
            max_tokens = 512
        try:
            requested_max = int(max_tokens)
        except (TypeError, ValueError) as exc:
            raise ValidationFailureError("max_tokens must be an integer.") from exc
        if requested_max < 1:
            raise ValidationFailureError("max_tokens must be at least 1.")
        effective_max = min(requested_max, int(policy["max_tokens_per_task"]))
        prompt_est = (
            int(estimated_prompt_tokens)
            if estimated_prompt_tokens is not None
            else min(512, max(1, effective_max // 2))
        )
        completion_est = (
            int(estimated_completion_tokens)
            if estimated_completion_tokens is not None
            else min(512, effective_max)
        )
        if prompt_est < 0 or completion_est < 0 or prompt_est > 200_000 or completion_est > 200_000:
            raise ValidationFailureError("Estimated token counts must be between 0 and 200000.")
        now = utc_now()
        inventory = self.coordinator.inventory(db, tenant_id=principal.tenant_id)
        usage_rows = self._usage_rows(db, principal.tenant_id)
        budgets = self._budgets(usage_rows, now)
        candidates, exclusions, _ = self._build_live_candidates(
            db,
            principal=principal,
            policy=policy,
            task_type=task_norm,
            require_private_local=require_private_local,
            require_multimodal=require_multimodal,
            prefer_coding=prefer_coding,
            prefer_reasoning=prefer_reasoning,
            prompt_tokens_est=prompt_est,
            completion_tokens_est=completion_est,
            budgets=budgets,
        )
        allow_deterministic = bool(policy["allow_deterministic_fallback"]) and policy["mode"] != "external_only"
        deterministic_row = self._deterministic_row(db, inventory)
        deterministic_usable = bool(
            allow_deterministic
            and deterministic_row is not None
            and deterministic_row.get("deterministic_fallback_available")
            and policy["allow_local_providers"]
        )
        raw_live = [r for r in inventory if r.get("is_real_model")]
        policy_allowed_live = [
            r for r in raw_live if self._provider_exclusion_reason(r, policy) is None
        ]
        want_offline_first = (
            policy["mode"] in {"offline_first", "local_only"}
            and allow_deterministic
            and not require_live
            and deterministic_usable
        )
        failover_plan = [
            {
                "provider_id": c["provider_id"],
                "provider_name": c["provider_name"],
                "provider_type": c["provider_type"],
                "model_id": c["model_id"],
                "score": c["score"],
                "is_local": c["is_local"],
                "probed_healthy": c["probed_healthy"],
                "health_status": c["health_status"],
                "estimated_cost_usd": c["estimated_cost_usd"],
                "cost_per_1k_input": c["cost_per_1k_input"],
                "cost_per_1k_output": c["cost_per_1k_output"],
            }
            for c in candidates[:5]
        ]
        common = {
            "task_type": task_norm,
            "policy_mode": policy["mode"],
            "max_tokens": effective_max,
            "requested_max_tokens": requested_max,
            "budgets": {
                **budgets,
                "max_cost_per_task_usd": float(policy["max_cost_per_task_usd"]),
                "daily_budget_usd": float(policy["daily_budget_usd"]),
                "monthly_budget_usd": float(policy["monthly_budget_usd"]),
                "rate_limit_rpm": int(policy["rate_limit_rpm"]),
            },
            "failover_plan": failover_plan,
            "exclusions": exclusions,
            "estimated_prompt_tokens": prompt_est,
            "estimated_completion_tokens": completion_est,
            "require_live": bool(require_live),
            "require_probed_healthy": bool(policy["require_probed_healthy"]),
        }
        if want_offline_first and deterministic_row is not None:
            return {
                **common,
                "routed": True,
                "blocked": False,
                "blocked_reason": None,
                "route_mode": "offline_deterministic",
                "provider_id": deterministic_row.get("id"),
                "provider_name": deterministic_row.get("name") or "local_deterministic",
                "provider_type": "local_deterministic",
                "model_id": "nexus-deterministic-v1",
                "model_display_name": "Local Deterministic Adapter (Non-LLM)",
                "is_real_llm": False,
                "deterministic_non_llm": True,
                "used_fallback": False,
                "probed_healthy": False,
                "selected_estimated_cost_usd": 0.0,
                "notes": [
                    "Offline-first policy selected the deterministic non-LLM fallback; no external API call is needed."
                ],
                "_candidates": candidates,
                "_deterministic_row": deterministic_row,
            }
        if candidates:
            chosen = candidates[0]
            notes: list[str] = []
            if not chosen["probed_healthy"]:
                notes.append("Policy allows configured live providers without a successful health probe.")
            return {
                **common,
                "routed": True,
                "blocked": False,
                "blocked_reason": None,
                "route_mode": policy["mode"],
                "provider_id": chosen["provider_id"],
                "provider_name": chosen["provider_name"],
                "provider_type": chosen["provider_type"],
                "model_id": chosen["model_id"],
                "model_display_name": chosen["display_name"],
                "is_real_llm": True,
                "deterministic_non_llm": False,
                "used_fallback": False,
                "probed_healthy": chosen["probed_healthy"],
                "selected_estimated_cost_usd": chosen["estimated_cost_usd"],
                "notes": notes,
                "_candidates": candidates,
                "_deterministic_row": deterministic_row,
            }
        if allow_deterministic and not require_live and deterministic_usable and deterministic_row is not None:
            return {
                **common,
                "routed": True,
                "blocked": False,
                "blocked_reason": None,
                "route_mode": "offline_deterministic",
                "provider_id": deterministic_row.get("id"),
                "provider_name": deterministic_row.get("name") or "local_deterministic",
                "provider_type": "local_deterministic",
                "model_id": "nexus-deterministic-v1",
                "model_display_name": "Local Deterministic Adapter (Non-LLM)",
                "is_real_llm": False,
                "deterministic_non_llm": True,
                "used_fallback": True,
                "probed_healthy": False,
                "selected_estimated_cost_usd": 0.0,
                "notes": [
                    "No eligible live LLM provider was available; deterministic non-LLM fallback used."
                ],
                "_candidates": candidates,
                "_deterministic_row": deterministic_row,
            }
        reasons = [str(e.get("reason")) for e in exclusions]
        if any(r in {"per_task_budget_exceeded", "daily_budget_exceeded", "monthly_budget_exceeded"} for r in reasons):
            blocked_reason = "budget_exceeded"
        elif any(r in {"rate_limit_exceeded", "provider_rate_limit_exceeded"} for r in reasons):
            blocked_reason = "rate_limit_exceeded"
        elif raw_live and not policy_allowed_live:
            blocked_reason = "no_policy_allowed_live_provider"
        elif policy["mode"] == "local_only":
            blocked_reason = "no_local_live_provider_available"
        elif policy["mode"] == "external_only":
            blocked_reason = "no_external_live_provider_available"
        else:
            blocked_reason = "no_configured_probed_healthy_provider"
        return {
            **common,
            "routed": False,
            "blocked": True,
            "blocked_reason": blocked_reason,
            "route_mode": "blocked",
            "provider_id": None,
            "provider_name": "",
            "provider_type": "",
            "model_id": "",
            "model_display_name": "",
            "is_real_llm": False,
            "deterministic_non_llm": False,
            "used_fallback": False,
            "probed_healthy": False,
            "selected_estimated_cost_usd": 0.0,
            "notes": [
                "Routing was blocked instead of guessing or fabricating provider availability.",
                "Blocked reasons observed: " + ", ".join(sorted(set(reasons))[:8]),
            ],
            "_candidates": candidates,
            "_deterministic_row": deterministic_row,
        }

    def _public_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in plan.items() if not k.startswith("_")}

    def _record_usage(
        self,
        db: Session,
        *,
        principal: Principal,
        plan: dict[str, Any],
        status: str,
        provider_id: str | None = None,
        provider_name: str | None = None,
        provider_type: str | None = None,
        model_id: str | None = None,
        estimated_cost_usd: float | None = None,
        actual_cost_usd: float = 0.0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        latency_ms: float = 0.0,
        fallback_used: bool | None = None,
        detail_extra: dict[str, Any] | None = None,
    ) -> Mission30ProviderUsage:
        row = Mission30ProviderUsage(
            tenant_id=principal.tenant_id,
            provider_id=provider_id if provider_id is not None else plan.get("provider_id"),
            provider_name=provider_name if provider_name is not None else plan.get("provider_name", ""),
            provider_type=provider_type if provider_type is not None else plan.get("provider_type", ""),
            model_id=model_id if model_id is not None else plan.get("model_id", ""),
            task_type=plan.get("task_type", "general"),
            route_mode=plan.get("route_mode", "blocked"),
            status=status,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=(
                float(estimated_cost_usd)
                if estimated_cost_usd is not None
                else float(plan.get("selected_estimated_cost_usd") or 0.0)
            ),
            actual_cost_usd=float(actual_cost_usd or 0.0),
            latency_ms=float(latency_ms or 0.0),
            fallback_used=bool(plan.get("used_fallback") if fallback_used is None else fallback_used),
            detail={
                "policy_mode": plan.get("policy_mode"),
                "require_live": plan.get("require_live"),
                "blocked_reason": plan.get("blocked_reason"),
                "max_tokens": plan.get("max_tokens"),
                "is_real_llm": plan.get("is_real_llm"),
                "deterministic_non_llm": plan.get("deterministic_non_llm"),
                "probed_healthy": plan.get("probed_healthy"),
                "notes": plan.get("notes") or [],
                "budgets": plan.get("budgets") or {},
                **(detail_extra or {}),
            },
        )
        db.add(row)
        db.flush()
        return row

    def route(
        self,
        db: Session,
        *,
        principal: Principal,
        task_type: str = "general",
        require_live: bool = False,
        require_private_local: bool = False,
        require_multimodal: bool = False,
        prefer_coding: bool = False,
        prefer_reasoning: bool = False,
        max_tokens: int = 512,
        estimated_prompt_tokens: int | None = None,
        estimated_completion_tokens: int | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "models:route")
        policy = self._policy_values(db, principal.tenant_id)
        plan = self._build_plan(
            db,
            principal=principal,
            task_type=task_type,
            require_live=require_live,
            require_private_local=require_private_local,
            require_multimodal=require_multimodal,
            prefer_coding=prefer_coding,
            prefer_reasoning=prefer_reasoning,
            max_tokens=max_tokens,
            estimated_prompt_tokens=estimated_prompt_tokens,
            estimated_completion_tokens=estimated_completion_tokens,
            policy=policy,
        )
        usage = self._record_usage(
            db,
            principal=principal,
            plan=plan,
            status="routed" if plan["routed"] else "blocked",
            detail_extra={"planning_only": True},
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.provider_routed",
            resource_type="mission30_provider_usage",
            resource_id=usage.id,
            outcome="success" if plan["routed"] else "blocked",
            details={
                "routed": plan["routed"],
                "blocked_reason": plan.get("blocked_reason"),
                "provider": plan.get("provider_name"),
                "model_id": plan.get("model_id"),
                "route_mode": plan.get("route_mode"),
                "is_real_llm": plan.get("is_real_llm"),
            },
        )
        return {**self._public_plan(plan), "usage_id": usage.id}

    async def execute_completion(
        self,
        db: Session,
        *,
        principal: Principal,
        prompt: str,
        system: str = "",
        task_type: str = "general",
        require_live: bool = False,
        require_private_local: bool = False,
        require_multimodal: bool = False,
        prefer_coding: bool = False,
        prefer_reasoning: bool = False,
        max_tokens: int = 512,
        temperature: float = 0.2,
        estimated_prompt_tokens: int | None = None,
        estimated_completion_tokens: int | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "models:route")
        text = str(prompt or "").strip()
        if not text:
            raise ValidationFailureError("prompt must not be empty.")
        if len(text) > 200_000:
            raise ValidationFailureError("prompt is limited to 200,000 characters.")
        policy = self._policy_values(db, principal.tenant_id)
        plan = self._build_plan(
            db,
            principal=principal,
            task_type=task_type,
            require_live=require_live,
            require_private_local=require_private_local,
            require_multimodal=require_multimodal,
            prefer_coding=prefer_coding,
            prefer_reasoning=prefer_reasoning,
            max_tokens=max_tokens,
            estimated_prompt_tokens=estimated_prompt_tokens,
            estimated_completion_tokens=estimated_completion_tokens,
            policy=policy,
        )
        if not plan["routed"]:
            usage = self._record_usage(db, principal=principal, plan=plan, status="blocked")
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.provider_execution_blocked",
                resource_type="mission30_provider_usage",
                resource_id=usage.id,
                outcome="blocked",
                details={"blocked_reason": plan["blocked_reason"], "task_type": plan["task_type"]},
            )
            return {
                **self._public_plan(plan),
                "completed": False,
                "status": "blocked",
                "output_text": None,
                "usage_id": usage.id,
                "attempts": [],
            }
        if plan["deterministic_non_llm"]:
            started = time.perf_counter()
            resp = await invoke_provider(
                provider_type="local_deterministic",
                base_url="local://deterministic",
                api_key_env=None,
                timeout_seconds=10.0,
                req=CompletionRequest(
                    prompt=text,
                    system=system,
                    model_id=plan["model_id"],
                    max_tokens=plan["max_tokens"],
                    temperature=temperature,
                ),
            )
            latency = round((time.perf_counter() - started) * 1000.0, 3)
            usage = self._record_usage(
                db,
                principal=principal,
                plan=plan,
                status="completed",
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                latency_ms=resp.latency_ms or latency,
                actual_cost_usd=0.0,
                detail_extra={"completed": True},
            )
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.provider_executed",
                resource_type="mission30_provider_usage",
                resource_id=usage.id,
                details={
                    "provider_type": "local_deterministic",
                    "is_real_llm": False,
                    "deterministic_non_llm": True,
                    "route_mode": "offline_deterministic",
                },
            )
            return {
                **self._public_plan(plan),
                "completed": True,
                "status": "completed",
                "output_text": resp.text,
                "response_model_id": resp.model_id,
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "latency_ms": resp.latency_ms or latency,
                "actual_cost_usd": 0.0,
                "usage_id": usage.id,
                "attempts": [{"provider_type": "local_deterministic", "status": "completed"}],
            }
        attempts: list[dict[str, Any]] = []
        fallback_allowed = bool(
            policy["allow_deterministic_fallback"]
            and policy["mode"] != "external_only"
            and not require_live
            and plan.get("_deterministic_row") is not None
        )
        for idx, cand in enumerate(plan.get("_candidates") or []):
            provider = db.get(ModelProvider, cand["provider_id"])
            if provider is None:
                continue
            attempt_started = time.perf_counter()
            try:
                resp = await invoke_provider_with_retry(
                    provider_type=provider.provider_type,
                    base_url=provider.base_url,
                    api_key_env=provider.api_key_env,
                    timeout_seconds=provider.timeout_seconds,
                    req=CompletionRequest(
                        prompt=text,
                        system=system,
                        model_id=cand["model_id"],
                        max_tokens=plan["max_tokens"],
                        temperature=temperature,
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - classified and reported honestly
                kind = classify_provider_error(exc)
                latency = round((time.perf_counter() - attempt_started) * 1000.0, 3)
                attempts.append(
                    {
                        "provider_name": provider.name,
                        "provider_id": provider.id,
                        "model_id": cand["model_id"],
                        "status": "failed",
                        "error_kind": kind,
                        "error": f"{type(exc).__name__}: {exc}"[:500],
                        "latency_ms": latency,
                    }
                )
                self._record_usage(
                    db,
                    principal=principal,
                    plan=plan,
                    status="failed",
                    provider_id=provider.id,
                    provider_name=provider.name,
                    provider_type=provider.provider_type,
                    model_id=cand["model_id"],
                    estimated_cost_usd=0.0,
                    actual_cost_usd=0.0,
                    latency_ms=latency,
                    fallback_used=False,
                    detail_extra={
                        "error_kind": kind,
                        "error": f"{type(exc).__name__}: {exc}"[:500],
                        "attempt_index": idx,
                    },
                )
                continue
            latency = round((time.perf_counter() - attempt_started) * 1000.0, 3)
            actual_cost = round(
                resp.prompt_tokens / 1000.0 * float(cand["cost_per_1k_input"])
                + resp.completion_tokens / 1000.0 * float(cand["cost_per_1k_output"]),
                6,
            )
            fallback_used = bool(idx > 0)
            usage = self._record_usage(
                db,
                principal=principal,
                plan={**plan, "provider_id": provider.id, "provider_name": provider.name,
                      "provider_type": provider.provider_type, "model_id": cand["model_id"],
                      "is_real_llm": True, "deterministic_non_llm": False,
                      "probed_healthy": cand["probed_healthy"], "used_fallback": fallback_used},
                status="completed",
                actual_cost_usd=actual_cost,
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                latency_ms=resp.latency_ms or latency,
                fallback_used=fallback_used,
                detail_extra={
                    "completed": True,
                    "attempt_index": idx,
                    "failover_attempts": attempts,
                },
            )
            attempts.append(
                {
                    "provider_name": provider.name,
                    "provider_id": provider.id,
                    "model_id": cand["model_id"],
                    "status": "completed",
                    "latency_ms": resp.latency_ms or latency,
                }
            )
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.provider_executed",
                resource_type="mission30_provider_usage",
                resource_id=usage.id,
                details={
                    "provider": provider.name,
                    "model_id": cand["model_id"],
                    "is_real_llm": True,
                    "fallback_used": fallback_used,
                    "actual_cost_usd": actual_cost,
                },
            )
            return {
                **self._public_plan(plan),
                "provider_id": provider.id,
                "provider_name": provider.name,
                "provider_type": provider.provider_type,
                "model_id": cand["model_id"],
                "is_real_llm": True,
                "deterministic_non_llm": False,
                "probed_healthy": cand["probed_healthy"],
                "used_fallback": fallback_used,
                "completed": True,
                "status": "completed",
                "output_text": resp.text,
                "response_model_id": resp.model_id,
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "latency_ms": resp.latency_ms or latency,
                "actual_cost_usd": actual_cost,
                "usage_id": usage.id,
                "attempts": attempts,
            }
        if fallback_allowed:
            deterministic_row = plan.get("_deterministic_row") or {}
            fallback_plan = {
                **plan,
                "routed": True,
                "blocked": False,
                "blocked_reason": None,
                "route_mode": "offline_deterministic",
                "provider_id": deterministic_row.get("id"),
                "provider_name": deterministic_row.get("name") or "local_deterministic",
                "provider_type": "local_deterministic",
                "model_id": "nexus-deterministic-v1",
                "is_real_llm": False,
                "deterministic_non_llm": True,
                "used_fallback": True,
                "probed_healthy": False,
                "selected_estimated_cost_usd": 0.0,
                "notes": [
                    *list(plan.get("notes") or []),
                    "All eligible live providers failed; deterministic non-LLM fallback used.",
                ],
            }
            resp = await invoke_provider(
                provider_type="local_deterministic",
                base_url="local://deterministic",
                api_key_env=None,
                timeout_seconds=10.0,
                req=CompletionRequest(
                    prompt=text,
                    system=system,
                    model_id="nexus-deterministic-v1",
                    max_tokens=plan["max_tokens"],
                    temperature=temperature,
                ),
            )
            usage = self._record_usage(
                db,
                principal=principal,
                plan=fallback_plan,
                status="completed",
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                latency_ms=resp.latency_ms,
                actual_cost_usd=0.0,
                fallback_used=True,
                detail_extra={"completed": True, "failover_attempts": attempts},
            )
            attempts.append(
                {
                    "provider_type": "local_deterministic",
                    "status": "completed",
                    "fallback": True,
                }
            )
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mission30.provider_executed",
                resource_type="mission30_provider_usage",
                resource_id=usage.id,
                details={
                    "provider_type": "local_deterministic",
                    "is_real_llm": False,
                    "fallback_used": True,
                    "live_failures": len(attempts) - 1,
                },
            )
            return {
                **self._public_plan(fallback_plan),
                "completed": True,
                "status": "completed",
                "output_text": resp.text,
                "response_model_id": resp.model_id,
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "latency_ms": resp.latency_ms,
                "actual_cost_usd": 0.0,
                "usage_id": usage.id,
                "attempts": attempts,
            }
        failed_plan = {
            **plan,
            "routed": False,
            "blocked": True,
            "blocked_reason": "live_provider_execution_failed",
            "route_mode": "failed",
            "notes": [
                *list(plan.get("notes") or []),
                "All eligible live providers failed and no deterministic fallback was permitted.",
            ],
        }
        usage = self._record_usage(
            db,
            principal=principal,
            plan=failed_plan,
            status="failed",
            estimated_cost_usd=0.0,
            fallback_used=False,
            detail_extra={"failover_attempts": attempts},
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="mission30.provider_execution_failed",
            resource_type="mission30_provider_usage",
            resource_id=usage.id,
            outcome="failed",
            details={"attempts": len(attempts), "blocked_reason": failed_plan["blocked_reason"]},
        )
        return {
            **self._public_plan(failed_plan),
            "completed": False,
            "status": "failed",
            "output_text": None,
            "usage_id": usage.id,
            "attempts": attempts,
        }

    # ------------------------------------------------------------------ usage
    def usage_summary(
        self, db: Session, *, principal: Principal, limit: int = 100
    ) -> dict[str, Any]:
        require_scope(principal, "models:read")
        policy = self._policy_values(db, principal.tenant_id)
        rows = self._usage_rows(db, principal.tenant_id)
        now = utc_now()
        budgets = self._budgets(rows, now)
        by_status: dict[str, int] = {}
        by_provider: dict[str, int] = {}
        for row in rows:
            by_status[row.status] = by_status.get(row.status, 0) + 1
            if row.provider_name:
                by_provider[row.provider_name] = by_provider.get(row.provider_name, 0) + 1
        recent = rows[: max(1, min(limit, 500))]
        return {
            "policy": policy,
            "budgets": {
                **budgets,
                "daily_budget_usd": float(policy["daily_budget_usd"]),
                "monthly_budget_usd": float(policy["monthly_budget_usd"]),
                "daily_remaining_usd": round(
                    max(0.0, float(policy["daily_budget_usd"]) - budgets["daily_spend_usd"]), 6
                ),
                "monthly_remaining_usd": round(
                    max(0.0, float(policy["monthly_budget_usd"]) - budgets["monthly_spend_usd"]), 6
                ),
            },
            "total_usage_records": len(rows),
            "by_status": by_status,
            "by_provider": by_provider,
            "items": [serialize_usage(row) for row in recent],
            "ledger_note": (
                "Configuration is not availability. Only probed-healthy live LLM providers are selectable; "
                "deterministic non-LLM fallback is recorded separately."
            ),
        }
