"""Structured error classification and retry policy for internal agents.

Replaces the broken self-import compatibility stub with explicit, bounded
handling for provider rate limits/credits, timeouts and deterministic failures.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class ErrorDecision:
    category: str
    retryable: bool
    checkpoint_required: bool
    fallback_allowed: bool
    max_retries: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgentErrorHandler:
    CATEGORIES: dict[str, ErrorDecision] = {
        "rate_limit": ErrorDecision("rate_limit", True, True, True, 2, "Provider rate limit reached; checkpoint and fail over."),
        "credits_exhausted": ErrorDecision("credits_exhausted", False, True, True, 0, "Provider credits exhausted; keep tool Temporary."),
        "timeout": ErrorDecision("timeout", True, True, True, 2, "Provider timeout; preserve checkpoint and retry."),
        "provider_unavailable": ErrorDecision("provider_unavailable", False, True, True, 0, "Provider unavailable or unconfigured."),
        "security_violation": ErrorDecision("security_violation", False, False, False, 0, "Security gate failed; do not promote."),
        "validation": ErrorDecision("validation", False, False, False, 0, "Input or contract validation failed."),
        "unknown": ErrorDecision("unknown", False, True, False, 0, "Unknown failure; preserve evidence and block promotion."),
    }

    def classify(self, error: Exception | str, *, status_code: int | None = None) -> ErrorDecision:
        text = str(error).lower()
        if status_code in {402, 403} and ("credit" in text or "quota" in text or "billing" in text):
            return self.CATEGORIES["credits_exhausted"]
        if status_code == 429 or any(k in text for k in ("rate limit", "too many requests", "429")):
            return self.CATEGORIES["rate_limit"]
        if any(k in text for k in ("credit", "quota exceeded", "billing", "insufficient_quota")):
            return self.CATEGORIES["credits_exhausted"]
        if any(k in text for k in ("timeout", "timed out")):
            return self.CATEGORIES["timeout"]
        if any(k in text for k in ("not configured", "unavailable", "connection error", "api key")):
            return self.CATEGORIES["provider_unavailable"]
        if any(k in text for k in ("security", "violation", "forbidden", "revoked")):
            return self.CATEGORIES["security_violation"]
        if any(k in text for k in ("validation", "invalid", "schema")):
            return self.CATEGORIES["validation"]
        return self.CATEGORIES["unknown"]
