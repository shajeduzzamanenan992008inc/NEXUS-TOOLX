"""Unified runtime diagnostics for NEXUS TOOLX (Mission 23.10).

Every status value has a verifiable source:
- ``healthy`` / ``degraded`` / ``unavailable`` — real check or last recorded health result.
- ``unconfigured`` — provider/connection has no credentials or is not set up.
- ``not_tested`` — configured but never probed.
- ``deterministic_fallback`` — explicitly labeled non-LLM local adapter.

No component is reported healthy merely because configuration exists.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import importlib
import time
import uuid
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.intelligence.catalog import ALL_30_ENGINES
from core.types import EngineDescriptor, Principal, ToolSource, TrustStatus, utc_now
from execution.monitoring.monitor import runtime_monitor
from execution.runtime.executor import get_native_handler
from models.providers.adapters import is_provider_configured
from storage.cache import get_cache
from storage.database import check_db_health
from storage.models import (
    Agent,
    BackgroundJob,
    McpConnection,
    ModelProvider,
    SecurityEvent,
    ToolExecution,
    ToolRegistryRecord,
    ToolVersion,
    Workflow,
    WorkflowExecution,
)

_RESULT_OK = "healthy"
_RESULT_DEGRADED = "degraded"
_RESULT_UNAVAILABLE = "unavailable"
_RESULT_UNCONFIGURED = "unconfigured"
_RESULT_NOT_TESTED = "not_tested"
_RESULT_DETERMINISTIC = "deterministic_fallback"
_RESULT_UNKNOWN = "unknown"

_engine_module_cache: dict[str, tuple[str, str | None]] = {}


def _run_async(coro: Any) -> Any:
    """Run a coroutine safely from sync context, even if an event loop is active."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def engine_runtime_status(engine: EngineDescriptor) -> dict[str, Any]:
    """Verify one engine module actually imports; do not trust the declared catalog status."""
    module_path = engine.module_path
    cached = _engine_module_cache.get(module_path)
    if cached is None:
        module_name = module_path.removesuffix(".py").replace("/", ".")
        try:
            importlib.import_module(module_name)
            cached = ("loaded", None)
        except Exception as exc:  # noqa: BLE001 - report, never crash diagnostics
            cached = ("unavailable", f"{type(exc).__name__}: {exc}")
        _engine_module_cache[module_path] = cached
    runtime_status, error = cached
    return {
        "module_path": module_path,
        "runtime_status": runtime_status,
        "module_error": error,
    }


def collect_engine_statuses() -> list[dict[str, Any]]:
    out = []
    for e in ALL_30_ENGINES:
        payload = e.model_dump()
        payload["declared_status"] = payload.get("status")
        payload.update(engine_runtime_status(e))
        out.append(payload)
    return out


def _probe_builtin_mcp() -> dict[str, Any]:
    try:
        from integrations.mcp_server import create_mcp_server

        server = create_mcp_server()
        tools = _run_async(server.list_tools())
        names = sorted(t.name for t in tools)
        resources = _run_async(server.list_resources())
        status = _RESULT_OK if names else _RESULT_UNAVAILABLE
        return {
            "status": status,
            "transport": get_settings().mcp_transport,
            "tools_count": len(names),
            "resources_count": len(resources),
            "tools": names,
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": _RESULT_UNAVAILABLE, "error": f"{type(exc).__name__}: {exc}"}


def _provider_state(provider: ModelProvider) -> tuple[str, bool]:
    configured = is_provider_configured(provider.provider_type, provider.api_key_env, provider.is_local)
    if provider.provider_type == "local_deterministic":
        return _RESULT_DETERMINISTIC, True
    if not configured:
        return _RESULT_UNCONFIGURED, False
    health = (provider.health_status or "unknown").lower()
    mapping = {
        "healthy": _RESULT_OK,
        "degraded": _RESULT_DEGRADED,
        "rate_limited": _RESULT_DEGRADED,
        "unhealthy": _RESULT_UNAVAILABLE,
        "unreachable": _RESULT_UNAVAILABLE,
        "unavailable": _RESULT_UNAVAILABLE,
        "unauthorized": _RESULT_UNAVAILABLE,
        "unconfigured": _RESULT_UNCONFIGURED,
        "unknown": _RESULT_NOT_TESTED,
        "not_tested": _RESULT_NOT_TESTED,
        "deterministic_fallback": _RESULT_DETERMINISTIC,
    }
    return mapping.get(health, _RESULT_UNKNOWN), True


def _external_mcp_state(conn: McpConnection) -> str:
    if conn.is_revoked or not conn.is_enabled:
        return _RESULT_UNAVAILABLE
    health = (conn.health_status or "unknown").lower()
    if health == "healthy":
        return _RESULT_OK
    if health in {"unreachable", "unhealthy", "unavailable", "revoked"}:
        return _RESULT_UNAVAILABLE
    if health in {"registered", "unknown"} or conn.last_sync_at is None:
        return _RESULT_NOT_TESTED
    return _RESULT_UNKNOWN


def collect_diagnostics(db: Session, *, principal: Principal) -> dict[str, Any]:
    started = time.perf_counter()
    tenant_id = principal.tenant_id
    warnings: list[str] = []

    # Database
    db_health = check_db_health()
    database = {
        "status": _RESULT_OK if db_health.get("status") == "healthy" else _RESULT_UNAVAILABLE,
        **db_health,
    }

    # Cache (Redis or explicit in-memory fallback)
    cache_health = get_cache().check_health()
    cache_backend = cache_health.get("backend", "memory")
    cache = {
        "status": (
            _RESULT_OK
            if cache_health.get("status") == "healthy"
            else _RESULT_DEGRADED
        ),
        **cache_health,
        "note": (
            "In-memory cache fallback (process-local, not shared across workers)."
            if cache_backend != "redis"
            else "Redis-backed cache."
        ),
    }
    if cache_backend != "redis":
        warnings.append("Cache uses process-local in-memory fallback; Redis is not configured.")

    # Built-in MCP server
    mcp_builtin = _probe_builtin_mcp()
    if mcp_builtin["status"] != _RESULT_OK:
        warnings.append("Built-in MCP server probe did not report healthy.")

    # External MCP federation connections
    conns = list(db.scalars(select(McpConnection).where(McpConnection.tenant_id == tenant_id)))
    conn_items = [
        {
            "id": c.id,
            "name": c.name,
            "transport": c.transport,
            "health_recorded": c.health_status,
            "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None,
            "state": _external_mcp_state(c),
            "revoked": c.is_revoked,
        }
        for c in conns
    ]
    active_states = [c["state"] for c in conn_items if not c["revoked"]]
    if not conn_items:
        external_mcp_status = _RESULT_NOT_TESTED
    elif any(s == _RESULT_UNAVAILABLE for s in active_states):
        external_mcp_status = _RESULT_DEGRADED
    elif active_states and all(s == _RESULT_OK for s in active_states):
        external_mcp_status = _RESULT_OK
    else:
        external_mcp_status = _RESULT_NOT_TESTED
    external_mcp = {"status": external_mcp_status, "connections": conn_items}
    if any(c["state"] == _RESULT_NOT_TESTED for c in conn_items if not c["revoked"]):
        warnings.append("One or more external MCP connections have not been health-checked.")

    # AI providers
    providers = list(db.scalars(select(ModelProvider).where(ModelProvider.tenant_id == tenant_id)))
    provider_items = []
    live_models = 0
    configured_real = 0
    for p in providers:
        state, configured = _provider_state(p)
        if state == _RESULT_OK:
            live_models += 1
        if configured and p.provider_type != "local_deterministic":
            configured_real += 1
        provider_items.append(
            {
                "id": p.id,
                "provider": p.name,
                "type": p.provider_type,
                "state": state,
                "configured": configured,
                "health_recorded": p.health_status,
                "enabled": p.enabled,
            }
        )
    if live_models > 0:
        provider_status = _RESULT_OK
    elif configured_real > 0:
        provider_status = _RESULT_DEGRADED
        warnings.append("Configured AI providers have not passed a live health check.")
    else:
        provider_status = _RESULT_UNCONFIGURED
        warnings.append("No live AI provider configured; deterministic local fallback only.")
    if live_models == 0:
        warnings.append("No AI provider is verified healthy by a live health check.")
    ai_providers = {
        "status": provider_status,
        "live_models": live_models,
        "providers": provider_items,
    }

    # Tools: executable means a real handler or stored sandbox source exists.
    tool_visibility = or_(
        ToolRegistryRecord.tenant_id == tenant_id,
        and_(
            ToolRegistryRecord.registry_scope == "global",
            ToolRegistryRecord.trust_status == "APPROVED",
        ),
    )
    tool_rows = list(
        db.scalars(
            select(ToolRegistryRecord).where(
                tool_visibility,
                ToolRegistryRecord.is_benchmark.is_(False),
            )
        )
    )
    active_source: dict[str, str] = {}
    for tool_id, source_code in db.execute(
        select(ToolVersion.tool_id, ToolVersion.source_code).where(ToolVersion.is_active.is_(True))
    ).all():
        if source_code:
            active_source[tool_id] = source_code
    enabled_conn_names = {c.name for c in conns if c.is_enabled and not c.is_revoked and c.health_status == "healthy"}
    executable = 0
    approved = 0
    untrusted = 0
    revoked = 0
    for t in tool_rows:
        if t.is_revoked:
            revoked += 1
        if t.trust_status == TrustStatus.APPROVED.value:
            approved += 1
        if t.trust_status == TrustStatus.UNTRUSTED.value:
            untrusted += 1
        if t.is_revoked or t.trust_status in {TrustStatus.REVOKED.value, TrustStatus.QUARANTINED.value}:
            continue
        if t.source == ToolSource.NATIVE.value and get_native_handler(f"{t.namespace}.{t.name}") is not None:
            executable += 1
        elif t.source == ToolSource.EXTERNAL_MCP.value:
            origin = (t.origin_ref or "").removeprefix("mcp://")
            conn_name = origin.split("/", 1)[0]
            if conn_name in enabled_conn_names:
                executable += 1
        elif t.id in active_source:
            executable += 1
    tools_status = _RESULT_OK if executable > 0 else _RESULT_UNAVAILABLE
    if tools_status != _RESULT_OK:
        warnings.append("No executable tools are available in this workspace.")
    tools = {
        "status": tools_status,
        "total_visible": len(tool_rows),
        "executable": executable,
        "approved": approved,
        "untrusted": untrusted,
        "revoked": revoked,
    }

    # Agents
    registered_agents = int(
        db.scalar(select(func.count(Agent.id)).where(Agent.tenant_id == tenant_id)) or 0
    )
    from agents.specialists.roster import SPECIALIST_PROFILES

    agents = {
        "status": _RESULT_OK,
        "specialist_profiles": len(SPECIALIST_PROFILES),
        "registered_external_agents": registered_agents,
    }

    # Workflows and executions
    workflow_count = int(
        db.scalar(select(func.count(Workflow.id)).where(Workflow.tenant_id == tenant_id)) or 0
    )
    executions = list(
        db.scalars(
            select(WorkflowExecution)
            .where(WorkflowExecution.tenant_id == tenant_id)
            .order_by(WorkflowExecution.started_at.desc())
            .limit(20)
        )
    )
    tools_exec_count = int(
        db.scalar(select(func.count(ToolExecution.id)).where(ToolExecution.tenant_id == tenant_id)) or 0
    )
    workflows = {
        "status": _RESULT_OK,
        "workflows": workflow_count,
        "executions_recent": len(executions),
        "last_execution_status": executions[0].status if executions else None,
        "tool_executions_recorded": tools_exec_count,
    }

    # Background jobs
    job_rows = db.execute(
        select(BackgroundJob.status, func.count(BackgroundJob.id))
        .where(BackgroundJob.tenant_id == tenant_id)
        .group_by(BackgroundJob.status)
    ).all()
    job_counts = {str(status): int(count) for status, count in job_rows}
    background_jobs = {
        "status": _RESULT_OK if job_counts.get("failed", 0) == 0 else _RESULT_DEGRADED,
        "counts": job_counts,
    }

    # Security
    blocked_events = int(
        db.scalar(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.tenant_id == tenant_id,
                SecurityEvent.blocked.is_(True),
            )
        )
        or 0
    )
    security = {
        "status": _RESULT_DEGRADED if runtime_monitor.emergency_stopped else _RESULT_OK,
        "emergency_stopped": runtime_monitor.emergency_stopped,
        "blocked_events": blocked_events,
    }

    # Overall: never healthy if a critical dependency is down.
    critical_statuses = [
        database["status"],
        mcp_builtin["status"],
        tools["status"],
        agents["status"],
    ]
    if database["status"] != _RESULT_OK:
        overall = _RESULT_UNAVAILABLE
    elif (
        any(s != _RESULT_OK for s in critical_statuses)
        or cache["status"] == _RESULT_DEGRADED
        or security["status"] == _RESULT_DEGRADED
    ):
        overall = _RESULT_DEGRADED
    else:
        overall = _RESULT_OK

    return {
        "correlation_id": uuid.uuid4().hex,
        "timestamp": utc_now().isoformat(),
        "overall": overall,
        "components": {
            "database": database,
            "cache": cache,
            "mcp_server_builtin": mcp_builtin,
            "mcp_external_connections": external_mcp,
            "ai_providers": ai_providers,
            "tools": tools,
            "agents": agents,
            "workflows": workflows,
            "background_jobs": background_jobs,
            "security": security,
            "runtime": runtime_monitor.snapshot(),
        },
        "warnings": warnings,
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
    }
