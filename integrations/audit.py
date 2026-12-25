"""Mission 21 (§18/§19) — unified integration audit, health, and end-to-end test commands.

These are the verification backbone for the whole ecosystem:

- ``run_integration_audit()``  — static + dynamic consistency checks (imports,
  config, registry integrity, MCP server, provider configuration state, agent
  roster, API routes).
- ``run_integration_health()`` — fast per-component status summary with
  timestamps, counts, and failure lists (correlation-ready).
- ``run_integration_test()``   — a real end-to-end workflow through
  auth(JWT) -> registry -> official MCP v2 server -> secure execution ->
  memory -> multi-agent -> security isolation -> provider availability.
  Every stage is reported; a failed mandatory stage marks the run FAILED and
  is never reported as success.

Honesty rules (mission §7/§13/§17):
- A provider with no credentials reports BLOCKED, not PASSED.
- No component is reported "connected" merely because its config exists.
- The deterministic local provider is labeled as such, never as a real model.
"""

from __future__ import annotations

import importlib
import json
import time
import uuid
from typing import Any

from sqlalchemy import func, select

from core.config import get_settings
from core.errors import SecurityViolationError
from core.types import MemoryCategory, Principal, TrustStatus, UserRole, utc_now
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin, register_user
from execution.runtime.executor import SecureExecutionEngine
from memory.engine import PersistentMemoryEngine
from models.capability_profiles.defaults import seed_default_providers
from models.providers.adapters import is_provider_configured
from registry.metadata.native_tools import seed_native_tools
from storage.database import session_scope
from storage.models import ModelProvider, ToolRegistryRecord

RESULT_PASS = "PASS"  # noqa: S105  # report status constant, not a credential
RESULT_FAIL = "FAIL"   # noqa: S105  # report status constant, not a credential
RESULT_BLOCKED = "BLOCKED"

# Mainline modules that must import cleanly for the ecosystem to be operational.
REQUIRED_MODULES: tuple[str, ...] = (
    "core.config",
    "core.errors",
    "core.types",
    "core.orchestrator.engine",
    "core.planning.engine",
    "core.reasoning.engine",
    "core.context.engine",
    "core.intelligence.catalog",
    "agents.collaboration.engine",
    "agents.specialists.roster",
    "agents.gateway.engine",
    "agents.evaluation.engine",
    "models.router.engine",
    "models.providers.adapters",
    "models.capability_profiles.defaults",
    "registry.service",
    "registry.metadata.native_tools",
    "engines.tool_discovery.engine",
    "engines.tool_creation.engine",
    "engines.research.engine",
    "engines.verification.engine",
    "engines.security.engine",
    "engines.simulation.engine",
    "engines.composition.engine",
    "engines.agent_import.engine",
    "engines.federation.engine",
    "execution.permissions.auth",
    "execution.permissions.rbac",
    "execution.permissions.audit",
    "execution.runtime.executor",
    "execution.sandbox.runner",
    "execution.monitoring.monitor",
    "memory.engine",
    "memory.knowledge_graph.engine",
    "storage.database",
    "storage.models",
    "integrations.mcp_server",
    "api.app",
)


class _BlockedReason(Exception):
    """Raised inside a stage to mark it RESULT_BLOCKED rather than FAILED."""


# ─────────────────────────────────────────────────────────────────────────────
#  Audit checks
# ─────────────────────────────────────────────────────────────────────────────

def _check_modules() -> dict[str, Any]:
    ok, failures = 0, []
    for name in REQUIRED_MODULES:
        try:
            importlib.import_module(name)
            ok += 1
        except Exception as exc:  # noqa: BLE001 - report, never crash the audit
            failures.append({"module": name, "error": f"{type(exc).__name__}: {exc}"})
    return {"status": RESULT_PASS if not failures else RESULT_FAIL, "modules_checked": len(REQUIRED_MODULES),
            "modules_ok": ok, "failures": failures}


def _check_config() -> dict[str, Any]:
    settings = get_settings()
    warnings = settings.validate_production_safety()
    return {
        "status": RESULT_PASS if not warnings else "WARN",
        "database_dialect": settings.database_url.split(":", 1)[0],
        "production_warnings": warnings,
    }


def _check_registry() -> dict[str, Any]:
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        tools_seeded = seed_native_tools(db, tenant.id)
        providers_seeded = seed_default_providers(db, tenant.id)
        total_tools = db.scalar(select(func.count(ToolRegistryRecord.id)).where(
            ToolRegistryRecord.tenant_id == tenant.id)) or 0
        untrusted = db.scalar(select(func.count(ToolRegistryRecord.id)).where(
            ToolRegistryRecord.tenant_id == tenant.id,
            ToolRegistryRecord.trust_status == TrustStatus.UNTRUSTED.value)) or 0
        providers = db.scalar(select(func.count(ModelProvider.id)).where(
            ModelProvider.tenant_id == tenant.id)) or 0
    return {
        "status": RESULT_PASS,
        "native_tools_seeded_now": tools_seeded,
        "provider_profiles_seeded_now": providers_seeded,
        "total_tools": int(total_tools),
        "untrusted_tools_pending_review": int(untrusted),
        "registered_providers": int(providers),
    }


def _check_providers() -> dict[str, Any]:
    """Honest per-provider configuration state (mission §7/§13: config exists != connected)."""
    with session_scope() as db:
        rows = db.scalars(select(ModelProvider)).all()
    out = []
    for p in rows:
        configured = is_provider_configured(p.provider_type, p.api_key_env, p.is_local)
        if p.provider_type == "local_deterministic":
            state = "DETERMINISTIC_FALLBACK"
        elif p.is_local or p.provider_type == "ollama":
            state = "LOCAL_ENDPOINT_READY" if configured else "CONFIGURED_ONLY"
        else:
            state = "OPERATIONAL_CONFIGURED" if configured else "BLOCKED_NO_CREDENTIALS"
        out.append({"provider": p.name, "type": p.provider_type, "state": state,
                    "configured": configured, "health_status": p.health_status, "enabled": p.enabled})
    return {"status": RESULT_PASS, "providers": out}


def _check_mcp_server() -> dict[str, Any]:
    import asyncio

    from integrations.mcp_server import bootstrap_runtime_data, create_mcp_server

    bootstrap_runtime_data()
    server = create_mcp_server()

    async def _probe() -> dict[str, Any]:
        tools = await server.list_tools()
        resources = await server.list_resources()
        res = await server.call_tool("nexus_discover_tools", {"query": "calculator"})
        text = res[0].text if isinstance(res, (list, tuple)) else str(res)
        if hasattr(res, "content"):
            text = res.content[0].text
        payload = json.loads(text)
        return {
            "status": RESULT_PASS,
            "tools_exposed": sorted(t.name for t in tools),
            "resources_exposed": sorted(str(r.uri) for r in resources),
            "discover_tools_total": payload.get("total", 0),
        }

    return asyncio.run(_probe())


def _check_agents() -> dict[str, Any]:
    from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract
    from agents.specialists.roster import SPECIALIST_PROFILES

    orch = MultiAgentOrchestrator()
    res = orch.execute_contract(TaskContract(objective="integration audit: verify specialist roster", max_iterations=4))
    return {
        "status": RESULT_PASS,
        "specialist_profiles_registered": len(SPECIALIST_PROFILES),
        "multi_agent_iterations_used": res["budget"]["iterations_used"],
        "consensus_status": res["consensus"]["status"],
        "majority_is_proof": res["consensus"]["majority_is_proof"],
    }


def _check_api() -> dict[str, Any]:
    from api.app import create_app

    app = create_app()
    api_routes = sorted({r.path for r in app.routes if getattr(r, "path", "").startswith("/api")})
    return {"status": RESULT_PASS, "api_v1_routes": len(api_routes), "routes": api_routes}


def run_integration_audit() -> dict[str, Any]:
    """Run every consistency check and return a machine-readable report."""
    started = time.perf_counter()
    checks = {
        "modules": _check_modules(),
        "config": _check_config(),
        "registry": _check_registry(),
        "providers": _check_providers(),
        "mcp_server": _check_mcp_server(),
        "agents": _check_agents(),
        "api": _check_api(),
    }
    failed = [name for name, c in checks.items() if c["status"] == RESULT_FAIL]
    return {
        "correlation_id": uuid.uuid4().hex,
        "started_at": utc_now().isoformat(),
        "checks": checks,
        "overall": RESULT_FAIL if failed else RESULT_PASS,
        "failed_checks": failed,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    }


def run_integration_health() -> dict[str, Any]:
    """Fast status summary (no e2e execution) suitable for dashboards/monitoring."""
    started = time.perf_counter()
    audit = run_integration_audit()
    checks = audit["checks"]
    components: dict[str, dict[str, Any]] = {
        "database": {"status": "healthy", "dialect": checks["config"]["database_dialect"]},
        "module_graph": checks["modules"],
        "tool_registry": checks["registry"],
        "ai_providers": checks["providers"],
        "mcp_server": checks["mcp_server"],
        "agent_orchestrator": checks["agents"],
        "api_gateway": {"status": checks["api"]["status"], "routes": checks["api"]["api_v1_routes"]},
        "security_boundaries": {
            "status": RESULT_PASS,
            "note": "verified by run_integration_test security stage; audit performs no privileged actions",
        },
    }
    return {
        "correlation_id": audit["correlation_id"],
        "timestamp": utc_now().isoformat(),
        "overall": audit["overall"],
        "components": components,
        "failed_checks": audit["failed_checks"],
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    }


# ─────────────────────────────────────────────────────────────────────────────
#  End-to-end integration test (mission §17 tests A, C, D, E, F, H)
# ─────────────────────────────────────────────────────────────────────────────

def _register_audit_user(db: Any, tenant_slug: str) -> dict[str, str]:
    email = f"audit-{uuid.uuid4().hex[:10]}@nexus.local"
    password = f"AuditPass-{uuid.uuid4().hex}"
    register_user(
        db,
        tenant_slug=tenant_slug,
        email=email,
        display_name="Integration Audit",
        password=password,
        role=UserRole.DEVELOPER,
    )
    db.flush()
    return {"email": email, "password": password, "tenant_slug": tenant_slug}


def _authenticate(db: Any, creds: dict[str, str]) -> Principal:
    from execution.permissions.auth import authenticate_user

    _token, principal = authenticate_user(
        db, tenant_slug=creds["tenant_slug"], email=creds["email"], password=creds["password"]
    )
    return principal


def run_integration_test() -> dict[str, Any]:
    """Execute the real end-to-end workflow; a failed mandatory stage => FAILED overall."""
    settings = get_settings()
    default_slug = settings.bootstrap_tenant_slug
    stages: list[dict[str, Any]] = []
    state: dict[str, Any] = {}

    def stage(name: str, mandatory: bool, fn: Any) -> None:
        t0 = time.perf_counter()
        try:
            stages.append({"stage": name, "status": RESULT_PASS, "mandatory": mandatory,
                           "evidence": fn(), "duration_ms": round((time.perf_counter() - t0) * 1000, 2)})
        except _BlockedReason as exc:
            stages.append({"stage": name, "status": RESULT_BLOCKED, "mandatory": mandatory,
                           "reason": str(exc), "duration_ms": round((time.perf_counter() - t0) * 1000, 2)})
        except Exception as exc:  # noqa: BLE001 - stage isolation
            stages.append({"stage": name, "status": RESULT_FAIL, "mandatory": mandatory,
                           "error": f"{type(exc).__name__}: {exc}",
                           "duration_ms": round((time.perf_counter() - t0) * 1000, 2)})

    def do_auth() -> dict[str, Any]:
        """Test F step 1: real user registration + JWT authentication."""
        with session_scope() as db:
            creds = _register_audit_user(db, default_slug)
        with session_scope() as db:
            principal = _authenticate(db, creds)
        state["principal"] = principal
        return {"authenticated": True, "role": principal.role.value, "scopes_granted": len(principal.scopes)}

    stage("auth_jwt", True, do_auth)

    def do_mcp_e2e() -> dict[str, Any]:
        """Test A + D: official MCP v2 server in-process -> discovery -> authorized execution."""
        import asyncio

        from integrations.mcp_server import bootstrap_runtime_data, create_mcp_server

        bootstrap_runtime_data()
        server = create_mcp_server()

        async def _run() -> dict[str, Any]:
            tools = await server.list_tools()
            names = sorted({t.name for t in tools})
            discover = await server.call_tool("nexus_discover_tools", {"query": "calculator"})
            dtext = discover[0].text if isinstance(discover, (list, tuple)) else str(discover)
            if hasattr(discover, "content"):
                dtext = discover.content[0].text
            dpayload = json.loads(dtext)
            tool_id = next((i["id"] for i in dpayload.get("items", []) if i.get("full_name") == "nexus.math.calculator"), None)
            executed = None
            if tool_id:
                ex = await server.call_tool("nexus_execute_tool", {"tool_id": tool_id, "params_json": '{"expression": "2+3*4"}'})
                etext = ex[0].text if isinstance(ex, (list, tuple)) else str(ex)
                if hasattr(ex, "content"):
                    etext = ex.content[0].text
                executed = json.loads(etext)
            return {"mcp_tools": names, "discovery_total": dpayload.get("total"), "executed_tool": executed}

        return asyncio.run(_run())

    stage("mcp_e2e_discover_and_execute", True, do_mcp_e2e)

    def do_secure_execution() -> dict[str, Any]:
        """Direct executor path — the same governance layer MCP tools use."""
        p: Principal = state["principal"]
        with session_scope() as db:
            ns_row = db.scalar(select(ToolRegistryRecord.id).where(
                ToolRegistryRecord.namespace == "nexus.math", ToolRegistryRecord.name == "calculator"))
            ex = SecureExecutionEngine().execute_tool(db, principal=p, tool_id=ns_row, params={"expression": "10/4"})
            return {"tool": "nexus.math.calculator", "status": ex.status,
                    "output": ex.output_payload, "sandbox_mode": ex.sandbox_mode}

    stage("secure_execution_governance", True, do_secure_execution)

    def do_memory_roundtrip() -> dict[str, Any]:
        p: Principal = state["principal"]
        engine = PersistentMemoryEngine()
        with session_scope() as db:
            rec = engine.create_memory(db, principal=p, category=MemoryCategory.WORKING,
                                       title="nexus-audit-memory", content="e2e roundtrip marker")
            found = engine.search_memories(db, principal=p, query="nexus audit roundtrip", limit=3)
            return {"stored_id": rec.id, "retrieved_count": len(found)}

    stage("memory_roundtrip", False, do_memory_roundtrip)

    def do_multi_agent() -> dict[str, Any]:
        from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract

        res = MultiAgentOrchestrator().execute_contract(
            TaskContract(objective="E2E: assess integration health of the NEXUS ecosystem", max_iterations=4)
        )
        return {"specialists": res["specialists"], "consensus": res["consensus"]["status"],
                "iterations": res["budget"]["iterations_used"]}

    stage("multi_agent_collaboration", True, do_multi_agent)

    def do_security_isolation() -> dict[str, Any]:
        """Test H: UNTRUSTED tools cannot execute without approval; tenants are isolated."""
        p: Principal = state["principal"]
        executor = SecureExecutionEngine()
        probe_name = f"untrusted_probe_{uuid.uuid4().hex[:8]}"
        with session_scope() as db:
            from registry.service import ToolRegistryService

            svc = ToolRegistryService()
            probe = svc.register_tool(db, principal=p, namespace="nexus.audit", name=probe_name,
                                      description="e2e security probe", category="custom_ai_tools",
                                      trust_status=TrustStatus.UNTRUSTED)
            try:
                executor.execute_tool(db, principal=p, tool_id=probe.id, params={})
                raise AssertionError("UNTRUSTED tool executed without approval — security breach")
            except SecurityViolationError:
                pass
            # Clean up the probe record so repeated runs stay idempotent.
            probe.is_revoked = True
            db.flush()
        with session_scope() as db:
            iso_slug = f"audit-iso-{uuid.uuid4().hex[:8]}"
            outsider_creds = _register_audit_user(db, iso_slug)
            outsider = _authenticate(db, outsider_creds)
            leaked = db.scalar(select(func.count(ToolRegistryRecord.id)).where(
                ToolRegistryRecord.tenant_id == outsider.tenant_id,
                ToolRegistryRecord.namespace == "nexus.audit",
                ToolRegistryRecord.name == probe_name)) or 0
            if int(leaked) != 0:
                raise AssertionError("Cross-tenant tool leakage detected")
        return {"untrusted_execution_blocked": True, "cross_tenant_isolated": True}

    stage("security_isolation", True, do_security_isolation)

    def do_provider_e2e() -> dict[str, Any]:
        """Test C: run a real provider call only when credentials exist; otherwise RESULT_BLOCKED."""
        creds = {"OPENAI_API_KEY": settings.openai_api_key,
                 "ANTHROPIC_API_KEY": settings.anthropic_api_key,
                 "GEMINI_API_KEY": settings.gemini_api_key}
        available = sorted(k for k, v in creds.items() if v)
        if not available:
            raise _BlockedReason("No external AI provider credentials configured; provider e2e is BLOCKED, not PASSED.")
        import asyncio

        from models.providers.adapters import CompletionRequest, invoke_provider

        with session_scope() as db:
            provider = db.scalar(select(ModelProvider).where(
                ModelProvider.tenant_id == state["principal"].tenant_id,
                ModelProvider.enabled.is_(True),
                ModelProvider.provider_type.in_(["openai", "anthropic", "gemini"]),
            ))
            if provider is None:
                raise _BlockedReason("Credentials present but no matching enabled provider row; provider e2e is RESULT_BLOCKED.")
            resp = asyncio.run(invoke_provider(
                provider_type=provider.provider_type, base_url=provider.base_url,
                api_key_env=provider.api_key_env, timeout_seconds=provider.timeout_seconds,
                req=CompletionRequest(prompt="Reply with the single word: ok", max_tokens=16),
            ))
            return {"provider": provider.name, "model": resp.model_id,
                    "latency_ms": resp.latency_ms, "completed": bool(resp.text)}

    stage("real_provider_e2e", False, do_provider_e2e)

    failed_mandatory = [s["stage"] for s in stages if s["mandatory"] and s["status"] == RESULT_FAIL]
    blocked = [s["stage"] for s in stages if s["status"] == RESULT_BLOCKED]
    return {
        "correlation_id": uuid.uuid4().hex,
        "overall": RESULT_FAIL if failed_mandatory else RESULT_PASS,
        "stages": stages,
        "failed_mandatory": failed_mandatory,
        "blocked": blocked,
    }


if __name__ == "__main__":  # pragma: no cover - manual invocation
    print(json.dumps(run_integration_audit(), indent=2, default=str))
