"""Structured exception hierarchy for NEXUS TOOLX."""

from __future__ import annotations

from typing import Any


class NexusError(Exception):
    """Base error with HTTP status mapping and structured details."""

    status_code: int = 500
    error_code: str = "nexus_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class AuthenticationError(NexusError):
    status_code = 401
    error_code = "authentication_failed"


class AuthorizationError(NexusError):
    status_code = 403
    error_code = "authorization_denied"


class NotFoundError(NexusError):
    status_code = 404
    error_code = "not_found"


class ConflictError(NexusError):
    status_code = 409
    error_code = "conflict"


class ValidationFailureError(NexusError):
    status_code = 422
    error_code = "validation_failed"


class SecurityViolationError(NexusError):
    status_code = 403
    error_code = "security_violation"


class SandboxExecutionError(NexusError):
    status_code = 400
    error_code = "sandbox_execution_failed"


class RateLimitExceededError(NexusError):
    """Raised when a gateway or provider rate limit refuses a request."""

    status_code = 429
    error_code = "rate_limited"

    def __init__(
        self,
        message: str,
        *,
        retry_after: int = 1,
        details: dict[str, Any] | None = None,
    ) -> None:
        merged = dict(details or {})
        merged.setdefault("retry_after_seconds", max(1, int(retry_after)))
        super().__init__(message, details=merged)
        self.retry_after = max(1, int(retry_after))


class BudgetExceededError(NexusError):
    status_code = 429
    error_code = "budget_exceeded"


class ExternalProviderError(NexusError):
    status_code = 502
    error_code = "external_provider_error"


class ApprovalRequiredError(NexusError):
    status_code = 409
    error_code = "approval_required"
