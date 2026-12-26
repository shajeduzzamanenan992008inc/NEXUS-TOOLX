"""Capability gap detection and search-first reuse recommendation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.types import Principal, TrustStatus
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from engines.tool_intelligence.common import (
    canonical_capability,
    cosine_counter,
    description_similarity,
    tokenize,
)
from execution.permissions.rbac import require_scope
from storage.models import ToolRegistryRecord


class CapabilityDetector:
    """Detects missing verified capabilities before generating a new tool."""

    def __init__(self) -> None:
        self.discovery = UniversalToolDiscoveryEngine()

    def detect(
        self,
        db: Session,
        *,
        principal: Principal,
        capability: str,
        objective: str = "",
        category: str | None = None,
        min_relevance: float = 0.15,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        capability = (capability or "").strip()
        objective = (objective or "").strip()
        cap_key = canonical_capability(capability)
        intent = f"{capability} {objective}".strip()
        tokens = tokenize(intent)

        rows = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.is_benchmark.is_(False),
                )
            )
        )
        scored: list[dict[str, Any]] = []
        for tool in rows:
            if tool.is_revoked or tool.lifecycle_status in {"archived", "deprecated"}:
                continue
            haystack = f"{tool.namespace} {tool.name} {tool.description} {tool.category} {' '.join(tool.tags or [])}"
            h_tokens = tokenize(haystack)
            overlap = len(set(tokens) & set(h_tokens))
            cos = cosine_counter(tokens, h_tokens)
            desc_sim = description_similarity(intent, f"{tool.name} {tool.description}")
            canonical_match = 1.0 if (tool.canonical_id or "").lower() == cap_key else 0.0
            canonical_tail_match = 1.0 if canonical_capability((tool.canonical_id or "").rsplit(".", 1)[-1]) == cap_key else 0.0
            capability_name_match = 1.0 if canonical_capability(f"{tool.namespace} {tool.name}") == cap_key else 0.0
            name_key_match = 1.0 if canonical_capability(tool.name) == cap_key else 0.0
            semantic_score = 0.55 * cos + 0.35 * desc_sim + 0.1 * min(overlap, 3) / 3
            relevance = max(canonical_match, canonical_tail_match, capability_name_match, name_key_match, semantic_score)
            if category and tool.category == category:
                relevance = min(1.0, relevance + 0.05)
            if relevance < min_relevance:
                continue
            scored.append(
                {
                    "tool": tool,
                    "relevance_score": round(relevance, 4),
                    "signals": {
                        "canonical_match": canonical_match,
                        "canonical_tail_match": canonical_tail_match,
                        "capability_name_match": capability_name_match,
                        "name_key_match": name_key_match,
                        "token_cosine": round(cos, 4),
                        "description_similarity": desc_sim,
                        "token_overlap": overlap,
                    },
                }
            )
        scored.sort(key=lambda item: (item["relevance_score"], item["tool"].trust_status == TrustStatus.APPROVED.value, item["tool"].usage_count), reverse=True)
        threshold = 0.45
        matches = [item for item in scored if item["relevance_score"] >= threshold][:10]
        verified = [
            item
            for item in matches
            if item["tool"].trust_status in {TrustStatus.APPROVED.value, TrustStatus.VERIFIED.value}
            and item["tool"].lifecycle_status == "active"
            and not item["tool"].is_revoked
        ]
        unverified = [item for item in matches if item not in verified]

        if verified:
            decision = "reuse"
            action_target = "existing_verified_tool"
            reason = "A verified/active implementation already satisfies this capability; reuse before creating a duplicate."
        elif unverified:
            decision = "verify_existing"
            action_target = "existing_unverified_tool"
            reason = "A related implementation exists but is not verified/active; verify it instead of creating a parallel duplicate."
        else:
            decision = "create"
            action_target = "new_candidate"
            reason = "No matching implementation exists; generation or agent delegation is required."

        return {
            "capability": capability,
            "objective": objective,
            "canonical_capability": cap_key,
            "category": category or "",
            "gap_detected": not bool(verified),
            "decision": decision,
            "recommended_action": action_target,
            "reason": reason,
            "reuse_recommended": bool(verified),
            "verified_matches": [self._serialize_match(item) for item in verified[:5]],
            "unverified_matches": [self._serialize_match(item) for item in unverified[:5]],
            "matches": [self._serialize_match(item) for item in matches[:10]],
            "thresholds": {"match_relevance": threshold, "min_relevance": min_relevance},
        }

    @staticmethod
    def _serialize_match(item: dict[str, Any]) -> dict[str, Any]:
        tool: ToolRegistryRecord = item["tool"]
        return {
            "tool_id": tool.id,
            "canonical_id": tool.canonical_id or f"{tool.namespace}.{tool.name}",
            "name": f"{tool.namespace}.{tool.name}",
            "description": tool.description,
            "category": tool.category,
            "source": tool.source,
            "version": tool.version,
            "trust_status": tool.trust_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "relevance_score": item["relevance_score"],
            "signals": item["signals"],
        }
