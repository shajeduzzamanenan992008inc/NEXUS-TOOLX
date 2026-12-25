"""Structured JSON logging and OpenTelemetry-compatible tracing helpers."""

from __future__ import annotations

import json
import logging
import sys
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="")

_REDACTED_KEYS = {
    "password",
    "password_hash",
    "secret",
    "jwt_secret",
    "api_key",
    "token",
    "authorization",
    "credential",
    "encryption_key",
}


def redact_sensitive(data: Any) -> Any:
    """Recursively redact sensitive keys from structured logs."""
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, value in data.items():
            if any(marker in str(key).lower() for marker in _REDACTED_KEYS):
                result[key] = "[REDACTED]"
            else:
                result[key] = redact_sensitive(value)
        return result
    if isinstance(data, list):
        return [redact_sensitive(item) for item in data]
    return data


class JsonFormatter(logging.Formatter):
    """Structured JSON log formatter with correlation IDs and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id_var.get() or "",
        }
        extra_data = getattr(record, "structured", None)
        if isinstance(extra_data, dict):
            payload["data"] = redact_sensitive(extra_data)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured JSON output to stderr."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)


def new_correlation_id() -> str:
    return uuid.uuid4().hex


def get_tracer(name: str) -> trace.Tracer:
    return trace.get_tracer(name)
