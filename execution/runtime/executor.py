"""Secure tool execution runtime with schema validation, trust checks, and audit logging."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import (
    AuthorizationError,
    NotFoundError,
    SecurityViolationError,
    ValidationFailureError,
)
from core.types import AutonomyLevel, Principal, TrustStatus, utc_now
from execution.monitoring.monitor import runtime_monitor
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import enforce_autonomy, require_scope, require_tenant_match
from execution.sandbox.runner import execute_python_in_sandbox
from registry.registries import is_global_eligible, registry_of
from storage.models import (
    ToolExecution,
    ToolProvenance,
    ToolRegistryRecord,
    ToolVersion,
    UsageMetric,
)

_UNDECLARED_LICENSES = {"", "UNLICENSED", "NOASSERTION", "UNKNOWN", "NONE"}


def _resolve_tool_license(db: Session, tool: ToolRegistryRecord, *, version: ToolVersion | None = None) -> str:
    """Resolve declared license from latest provenance, active version manifest, then registry metadata."""
    provenance = db.scalar(
        select(ToolProvenance)
        .where(ToolProvenance.tool_id == tool.id)
        .order_by(ToolProvenance.created_at.desc())
        .limit(1)
    )
    candidates: list[Any] = []
    if provenance is not None:
        candidates.append(provenance.license_spdx)
    if version is None:
        version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
    if version is not None and isinstance(version.manifest, dict):
        candidates.append(version.manifest.get("license_spdx"))
    if isinstance(tool.compatibility, dict):
        candidates.append(tool.compatibility.get("license_spdx"))
    for candidate in candidates:
        value = str(candidate or "").strip().upper()
        if value and value not in _UNDECLARED_LICENSES:
            return value
    return "UNLICENSED"


def _enforce_license_policy(
    db: Session,
    tool: ToolRegistryRecord,
    principal: Principal,
    *,
    version: ToolVersion | None = None,
) -> str:
    """Enforce configured license allow/deny policy before any execution path."""
    settings = get_settings()
    license_spdx = _resolve_tool_license(db, tool, version=version)
    allowlist = settings.tool_license_allowlist_items
    denylist = settings.tool_license_denylist_items
    undeclared = license_spdx in _UNDECLARED_LICENSES
    reason: str | None = None
    if license_spdx in denylist:
        reason = f"License '{license_spdx}' is on the configured denylist."
    elif undeclared and settings.tool_require_declared_license:
        reason = "Tool does not declare an approved license and TOOL_REQUIRE_DECLARED_LICENSE is enabled."
    elif allowlist and license_spdx not in allowlist:
        reason = f"License '{license_spdx}' is not on the configured allowlist."
    if reason:
        record_security_event(
            db,
            tenant_id=principal.tenant_id,
            severity="high",
            event_type="license_policy_blocked",
            actor_id=principal.actor_id,
            target=f"{tool.namespace}.{tool.name}",
            message=reason,
            details={
                "license_spdx": license_spdx,
                "allowlist": sorted(allowlist),
                "denylist": sorted(denylist),
                "require_declared": settings.tool_require_declared_license,
            },
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool.execute",
            resource_type="tool",
            resource_id=tool.id,
            outcome="blocked_license",
            details={"license_spdx": license_spdx, "reason": reason},
        )
        raise SecurityViolationError(
            f"Tool '{tool.name}' cannot be executed: {reason}",
            details={"license_spdx": license_spdx},
        )
    return license_spdx

NativeHandler = Callable[[dict[str, Any], Principal, Session], dict[str, Any]]
_NATIVE_HANDLERS: dict[str, NativeHandler] = {}


def register_native_handler(tool_key: str, handler: NativeHandler) -> None:
    """Register an in-process Python handler for a verified native tool."""
    _NATIVE_HANDLERS[tool_key] = handler


def get_native_handler(tool_key: str) -> NativeHandler | None:
    return _NATIVE_HANDLERS.get(tool_key)


class SecureExecutionEngine:
    """Engine #25 — Enforces RBAC, trust lifecycle, schema validation, sandbox limits, and auditing."""

    def execute_tool(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        params: dict[str, Any],
        has_approval: bool = False,
        timeout_seconds: float | None = None,
    ) -> ToolExecution:
        require_scope(principal, "tools:execute")
        if runtime_monitor.emergency_stopped:
            raise SecurityViolationError("System emergency stop is active; execution blocked.")

        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")

        # Registry gate: only private tools (own tenant) and eligible Global Registry tools may run.
        # Temporary Registry tools, Quarantine Registry tools, and Global-scoped tools that do not
        # satisfy every publication gate are never executable, even with an approval or L3+ autonomy.
        registry = registry_of(tool)
        if registry == "quarantine" or tool.is_revoked or tool.trust_status in {TrustStatus.REVOKED.value, TrustStatus.QUARANTINED.value}:
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="high",
                event_type="blocked_tool_execution",
                actor_id=principal.actor_id,
                target=f"{tool.namespace}.{tool.name}",
                message=f"Blocked execution of {tool.trust_status} / quarantined tool.",
            )
            raise SecurityViolationError(
                f"Tool '{tool.name}' is {tool.trust_status} / revoked and cannot be executed."
            )
        if registry == "temporary":
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="high",
                event_type="blocked_tool_execution",
                actor_id=principal.actor_id,
                target=f"{tool.namespace}.{tool.name}",
                message="Blocked execution of non-public Temporary Registry tool.",
            )
            raise SecurityViolationError(
                "Tools in the Temporary Registry are not public or executable until they are verified, "
                "approved, and published to the Global Registry.",
                details={"registry": "temporary", "execution_status": tool.execution_status},
            )
        if registry == "global" and not is_global_eligible(tool):
            raise SecurityViolationError("Tool does not satisfy the Global Registry execution gates.")
        if registry != "global":
            # Personal/project tools are tenant-private.
            require_tenant_match(principal, tool.tenant_id)

        if tool.source == "benchmark_metadata":
            raise ValidationFailureError("Benchmark metadata records are non-executable.")

        active_version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        _enforce_license_policy(db, tool, principal, version=active_version)

        required_autonomy = AutonomyLevel.L2 if tool.source == "native" else AutonomyLevel.L3
        if tool.trust_status == TrustStatus.UNTRUSTED.value and not has_approval:
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="high",
                event_type="untrusted_execution_blocked",
                actor_id=principal.actor_id,
                target=f"{tool.namespace}.{tool.name}",
                message="Attempted execution of UNTRUSTED tool without approval.",
            )
            raise SecurityViolationError("UNTRUSTED tools cannot execute without analysis or approval.")

        enforce_autonomy(
            principal,
            required_autonomy,
            action_description=f"execute_tool:{tool.namespace}.{tool.name}",
            has_approval=has_approval,
        )

        # Validate input against JSON Schema when defined.
        if tool.input_schema and tool.input_schema.get("type"):
            try:
                jsonschema.validate(instance=params, schema=tool.input_schema)
            except jsonschema.ValidationError as exc:
                raise ValidationFailureError(
                    f"Input schema validation failed: {exc.message}",
                    details={"path": list(exc.path)},
                ) from exc

        exec_id = str(uuid.uuid4())
        runtime_monitor.register_execution(exec_id, "tool", principal.actor_id)
        started = time.perf_counter()
        output_payload: dict[str, Any] | None = None
        error_msg: str | None = None
        status = "success"
        sandbox_mode = "native"

        try:
            native_key = f"{tool.namespace}.{tool.name}"
            handler = get_native_handler(native_key)
            if handler is not None and tool.source == "native":
                output_payload = handler(params, principal, db)
                sandbox_mode = "native_trusted"
            elif tool.source == "external_mcp":
                from engines.federation.bridge import call_external_mcp_tool
                from storage.models import ToolProvenance

                origin_ref = (tool.compatibility or {}).get("origin_ref") or ""
                if not origin_ref:
                    provenance = db.scalar(
                        select(ToolProvenance)
                        .where(ToolProvenance.tool_id == tool.id)
                        .order_by(ToolProvenance.created_at.desc())
                        .limit(1)
                    )
                    origin_ref = provenance.origin_ref if provenance else ""
                output_payload = call_external_mcp_tool(
                    db,
                    tenant_id=principal.tenant_id,
                    origin_ref=origin_ref,
                    tool_name=tool.name,
                    arguments=params,
                    timeout_seconds=timeout_seconds,
                )
                sandbox_mode = "external_mcp"
            else:
                ver = active_version
                if ver is None or not ver.source_code:
                    raise ValidationFailureError(
                        f"Tool '{native_key}' has no executable handler or stored sandbox source code."
                    )
                sbx = execute_python_in_sandbox(
                    ver.source_code,
                    params,
                    timeout_seconds=timeout_seconds,
                )
                sandbox_mode = sbx.sandbox_mode
                if sbx.ok:
                    output_payload = sbx.output if isinstance(sbx.output, dict) else {"result": sbx.output}
                else:
                    status = "timeout" if sbx.timed_out else "failed"
                    error_msg = sbx.error
        except (AuthorizationError, SecurityViolationError, ValidationFailureError):
            raise
        except Exception as exc:
            status = "failed"
            error_msg = f"{type(exc).__name__}: {exc}"
        finally:
            runtime_monitor.finish_execution(exec_id)

        duration_ms = (time.perf_counter() - started) * 1000.0
        if status == "success" and tool.output_schema and tool.output_schema.get("type") and output_payload is not None:
            try:
                jsonschema.validate(instance=output_payload, schema=tool.output_schema)
            except jsonschema.ValidationError as exc:
                status = "output_invalid"
                error_msg = f"Output schema validation failed: {exc.message}"

        execution = ToolExecution(
            id=exec_id,
            tenant_id=principal.tenant_id,
            tool_id=tool.id,
            actor_id=principal.actor_id,
            session_id=principal.session_id,
            input_payload=params,
            output_payload=output_payload,
            status=status,
            error_message=error_msg,
            sandbox_mode=sandbox_mode,
            duration_ms=round(duration_ms, 2),
            finished_at=utc_now(),
        )
        db.add(execution)

        tool.usage_count += 1
        if status != "success":
            tool.error_count += 1
        prev_total = tool.avg_latency_ms * max(tool.usage_count - 1, 0)
        tool.avg_latency_ms = round((prev_total + duration_ms) / tool.usage_count, 2)

        db.add(
            UsageMetric(
                tenant_id=principal.tenant_id,
                metric_name="tool_execution",
                metric_value=duration_ms,
                unit="ms",
                dimensions={"tool": f"{tool.namespace}.{tool.name}", "status": status},
            )
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool.execute",
            resource_type="tool",
            resource_id=tool.id,
            outcome=status,
            details={"sandbox_mode": sandbox_mode, "duration_ms": round(duration_ms, 2)},
        )
        db.flush()
        return execution
