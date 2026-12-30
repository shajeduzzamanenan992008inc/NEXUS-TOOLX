"""Official MCP Python SDK v2 (`MCPServer`) gateway for NEXUS TOOLX.

Connects Claude, ChatGPT, Gemini, local models, and custom MCP clients to the
unified NEXUS TOOLX Tool Registry, Memory, Knowledge Graph, Research, Model
Router, Multi-Agent Orchestrator, Tool Factory, and Secure Execution Runtime.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from sqlalchemy import select

from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract
from core.config import get_settings
from core.errors import AuthenticationError, NotFoundError, SecurityViolationError
from core.intelligence.catalog import ALL_30_ENGINES
from core.orchestrator.engine import CognitiveOrchestrator
from core.types import AutonomyLevel, EpistemicLabel, MemoryCategory, Principal, UserRole
from core.version import __version__
from engines.research.engine import ResearchIntelligenceEngine
from engines.reverse_engineering.catalog import provider_inventory, search_catalog
from engines.reverse_engineering.proprietary_alternatives import proprietary_binaries_report
from engines.tool_creation.engine import AIToolCreationEngine
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from execution.permissions.approvals import has_approved_request
from execution.permissions.audit import record_audit
from execution.permissions.auth import (
    authenticate_api_key,
    decode_access_token,
    ensure_default_tenant_and_bootstrap_admin,
)
from execution.permissions.rbac import default_scopes_for_role, require_multi_agent, require_scope
from execution.runtime.executor import SecureExecutionEngine
from integrations.rate_limit import (
    get_mcp_rate_limiter,
    normalize_tool_name,
    rate_limit_context,
)
from integrations.rate_limit_middleware import (
    MCPRateLimitMiddleware,
    MCPRateLimitServerMiddleware,
)
from memory.engine import PersistentMemoryEngine
from models.capability_profiles.defaults import seed_default_providers
from registry.metadata.native_tools import seed_native_tools
from registry.metadata.re_tools import NAMESPACE as RE_NAMESPACE
from registry.metadata.re_tools import register_re_handlers, seed_re_tools
from storage.database import init_db, session_scope
from storage.models import Agent, Tenant, ToolRegistryRecord, User, UserSession

logger = logging.getLogger(__name__)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _normalize_host(host: str) -> str:
    return host.strip().lower().strip("[]")


def _validate_active_principal(db: Any, principal: Principal) -> None:
    """Reject tokens whose tenant, user, agent, or session has been disabled.

    Fail-closed: an agent-type principal whose agent row no longer exists, has
    been deactivated, or belongs to another tenant is rejected — a token must
    always be backed by a live, same-tenant, active agent identity.
    """
    tenant = db.get(Tenant, principal.tenant_id)
    if tenant is None or tenant.status != "active":
        raise AuthenticationError("MCP token tenant is not active.")
    if principal.actor_type == "user":
        user = db.get(User, principal.actor_id)
        if user is None or not user.is_active or user.tenant_id != principal.tenant_id:
            raise AuthenticationError("MCP token user account is not active.")
    elif principal.actor_type == "agent":
        agent = db.get(Agent, principal.actor_id)
        _agent_identity_check(db, agent, principal)
    if principal.session_id:
        session = db.get(UserSession, principal.session_id)
        if session is None or not session.is_active or session.ended_at is not None:
            raise AuthenticationError("MCP token session is not active.")


def _access_token_for(principal: Principal, raw_token: str) -> AccessToken:
    return AccessToken(
        token=raw_token,
        client_id=principal.actor_id,
        scopes=list(principal.scopes),
        subject=principal.actor_id,
        claims={
            "iss": "nexus-toolx",
            "nexus_principal": principal.model_dump(mode="json"),
        },
    )


class NexusTokenVerifier:
    """Validate Bearer JWT access tokens or NEXUS API keys for MCP HTTP transport."""

    async def verify_token(self, token: str) -> AccessToken | None:
        raw = (token or "").strip()
        if not raw:
            return None
        try:
            with session_scope() as db:
                if raw.startswith("nx_"):
                    principal = authenticate_api_key(db, raw)
                else:
                    principal = decode_access_token(raw)
                _validate_active_principal(db, principal)
            return _access_token_for(principal, raw)
        except Exception as exc:  # noqa: BLE001 - never disclose token verification details
            logger.info("Rejected MCP bearer token: %s", type(exc).__name__)
            return None


def _principal_from_access_token(access_token: AccessToken | None) -> Principal | None:
    if access_token is None:
        return None
    claims = access_token.claims or {}
    raw = claims.get("nexus_principal")
    if not isinstance(raw, dict):
        raise AuthenticationError("MCP access token is missing principal claims.")
    principal = Principal.model_validate(raw)
    if access_token.subject and access_token.subject != principal.actor_id:
        raise AuthenticationError("MCP access token subject mismatch.")
    return principal


def _resolve_mcp_principal(db: Any, *, require_http_auth: bool = False) -> Principal:
    """Resolve the authenticated per-request principal, or explicit local stdio context.

    HTTP transport requests must carry a verified Bearer token/populated auth context.
    Local stdio sessions preserve explicit operator opt-in via NEXUS_API_KEY, and
    otherwise use a bounded local developer principal (matching pre-auth stdio behavior).
    """
    try:
        access_token = get_access_token()
    except LookupError:
        access_token = None
    token_principal = _principal_from_access_token(access_token)
    if token_principal is not None:
        return token_principal
    if require_http_auth:
        raise AuthenticationError("MCP HTTP requests require a valid Bearer token or API key.")
    raw_key = os.getenv("NEXUS_API_KEY", "").strip()
    if raw_key:
        return authenticate_api_key(db, raw_key)
    # Explicit local stdio behavior only: the OS process boundary is the trust boundary.
    tenant = ensure_default_tenant_and_bootstrap_admin(db)
    return Principal(
        actor_id="mcp-local-stdio",
        actor_type="agent",
        tenant_id=tenant.id,
        role=UserRole.MEMBER,
        scopes=default_scopes_for_role(UserRole.DEVELOPER),
        autonomy_level=AutonomyLevel.L2,
    )


def create_mcp_server(
    *,
    transport: str = "stdio",
    require_auth: bool | None = None,
) -> MCPServer:
    """Build and return the configured MCPServer v2 instance.

    ``streamable-http`` enforces per-request Bearer JWT / API key authentication via
    the MCP SDK TokenVerifier + AuthSettings middleware. ``stdio`` remains an explicit
    local transport governed by the local OS process boundary and NEXUS_API_KEY.
    """
    settings = get_settings()
    selected_transport = (transport or settings.mcp_transport).strip().lower()
    if selected_transport not in {"stdio", "streamable-http"}:
        raise ValueError("MCP transport must be 'stdio' or 'streamable-http'.")
    is_http_transport = selected_transport == "streamable-http"
    if require_auth is None:
        require_auth = is_http_transport
    if is_http_transport and (not require_auth or not settings.mcp_http_require_auth):
        raise SecurityViolationError("MCP streamable-http authentication cannot be disabled.")
    http_auth_enforced = bool(require_auth and is_http_transport)
    server_kwargs: dict[str, Any] = {
        "name": settings.mcp_server_name,
        "title": "NEXUS TOOLX",
        "description": "Universal AI Intelligence & Capability Infrastructure (30 engines, 3-level registry, multi-agent, memory, tool factory).",
        "version": __version__,
    }
    if http_auth_enforced:
        server_kwargs["token_verifier"] = NexusTokenVerifier()
        server_kwargs["auth"] = AuthSettings(
            issuer_url=settings.mcp_auth_issuer_url,
            resource_server_url=None,
            validate_token_resource=False,
        )

    def _resolve_rate_limit_principal() -> tuple[Principal, str | None]:
        """Resolve identity from verified auth context or explicit local stdio."""
        try:
            access_token = get_access_token()
        except LookupError:
            access_token = None
        if access_token is not None:
            principal = _principal_from_access_token(access_token)
            if principal is not None:
                return principal, getattr(access_token, "token", None)
        raw_key = os.getenv("NEXUS_API_KEY", "").strip()
        with session_scope() as db:
            principal = _resolve_mcp_principal(db, require_http_auth=is_http_transport)
        return principal, (raw_key or None)

    server_kwargs["middleware"] = [
        MCPRateLimitServerMiddleware(principal_resolver=_resolve_rate_limit_principal)
    ]
    server = MCPServer(**server_kwargs)

    def principal_for(db: Any) -> Principal:
        return _resolve_mcp_principal(db, require_http_auth=is_http_transport)

    discovery = UniversalToolDiscoveryEngine()
    executor = SecureExecutionEngine()
    memory_engine = PersistentMemoryEngine()
    research_engine = ResearchIntelligenceEngine()
    orchestrator = CognitiveOrchestrator()
    ma_orchestrator = MultiAgentOrchestrator()
    factory = AIToolCreationEngine()

    @server.tool(name="nexus_discover_tools", description="Search the NEXUS TOOLX three-level tool registry.")
    def nexus_discover_tools(
        query: str = "",
        category: str = "",
        provider: str = "",
        family: str = "",
        artifact_format: str = "",
        page: int = 1,
        page_size: int = 20,
    ) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            require_scope(principal, "tools:read")
            res = discovery.search(
                db,
                principal=principal,
                query=query,
                category=category or None,
                provider=provider or None,
                family=family or None,
                artifact_format=artifact_format or None,
                page=page,
                page_size=page_size,
            )
            return json.dumps(res, ensure_ascii=False, default=str)

    def execute_re_native_tool(db: Any, principal: Principal, tool_name: str, params: dict[str, Any]) -> str:
        canonical = f"{RE_NAMESPACE}.{tool_name}"
        tool = db.scalar(select(ToolRegistryRecord).where(ToolRegistryRecord.canonical_id == canonical))
        if tool is None:
            raise NotFoundError(f"Verified NEXUS reverse-engineering tool '{canonical}' is not seeded.")
        approved = has_approved_request(
            db,
            tenant_id=principal.tenant_id,
            action_type="tool_execute",
            target_type="tool",
            target_id=tool.id,
            requested_by=principal.actor_id,
        )
        ex = executor.execute_tool(
            db, principal=principal, tool_id=tool.id, params=params, has_approval=approved
        )
        return json.dumps(
            {
                "execution_id": ex.id,
                "canonical_id": canonical,
                "status": ex.status,
                "output": ex.output_payload,
                "error": ex.error_message,
                "sandbox_mode": ex.sandbox_mode,
                "duration_ms": ex.duration_ms,
            },
            ensure_ascii=False,
            default=str,
        )

    @server.tool(
        name="nexus_reverse_engineering_providers",
        description="Show NEXUS-managed reverse-engineering provider availability, versions, host compatibility, and installation guidance.",
    )
    def nexus_reverse_engineering_providers() -> str:
        with session_scope() as db:
            principal = principal_for(db)
            require_scope(principal, "tools:read")
        return json.dumps(
            {
                "providers": provider_inventory(),
                "proprietary_alternatives": proprietary_binaries_report(include_inventory=False),
                "policy": "Unavailable providers are never marked verified. External provider compatibility requires real-provider tests.",
            },
            ensure_ascii=False,
            default=str,
        )

    @server.tool(
        name="nexus_reverse_engineering_catalog",
        description="Search the REA-derived NEXUS reverse-engineering catalog by name, capability, provider, family, or artifact format.",
    )
    def nexus_reverse_engineering_catalog(
        query: str = "",
        family: str = "",
        provider: str = "",
        artifact_format: str = "",
        page: int = 1,
        page_size: int = 25,
    ) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            require_scope(principal, "tools:read")
        result = search_catalog(
            query=query,
            family=family,
            provider=provider,
            artifact_format=artifact_format,
            page=page,
            page_size=page_size,
            include_provider_status=True,
        )
        return json.dumps(result, ensure_ascii=False, default=str)

    @server.tool(
        name="nexus_re_inspect_binary_layout",
        description="Inspect a local PE, ELF, or Mach-O file with the verified NEXUS-native reverse-engineering adapter.",
    )
    def nexus_re_inspect_binary_layout(path: str) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            return execute_re_native_tool(db, principal, "inspect_binary_layout", {"path": path})

    @server.tool(
        name="nexus_re_inspect_binary_hardening",
        description="Inspect static PE/ELF/Mach-O hardening flags with the verified NEXUS-native reverse-engineering adapter.",
    )
    def nexus_re_inspect_binary_hardening(path: str) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            return execute_re_native_tool(db, principal, "inspect_binary_hardening", {"path": path})

    @server.tool(
        name="nexus_re_inspect_byte_entropy",
        description="Compute bounded Shannon byte entropy for a local file with the verified NEXUS-native adapter.",
    )
    def nexus_re_inspect_byte_entropy(path: str, window_bytes: int = 4096) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            return execute_re_native_tool(
                db, principal, "inspect_byte_entropy", {"path": path, "window_bytes": window_bytes}
            )

    @server.tool(
        name="nexus_re_list_strings",
        description="List bounded printable strings from a local file with credential redaction.",
    )
    def nexus_re_list_strings(path: str, min_length: int = 4, limit: int = 200) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            return execute_re_native_tool(
                db, principal, "list_strings", {"path": path, "min_length": min_length, "limit": limit}
            )

    @server.tool(
        name="nexus_re_search_strings",
        description="Search printable strings in a local file with a literal or bounded regular expression query.",
    )
    def nexus_re_search_strings(path: str, query: str, regex: bool = False, limit: int = 100) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            return execute_re_native_tool(
                db,
                principal,
                "search_strings",
                {"path": path, "query": query, "regex": regex, "limit": limit},
            )

    @server.tool(
        name="nexus_re_inspect_api_contract",
        description="Inspect an inline or local OpenAPI/Swagger contract without making a network request.",
    )
    def nexus_re_inspect_api_contract(spec_json: str = "", path: str = "") -> str:
        with session_scope() as db:
            principal = principal_for(db)
            params: dict[str, Any] = {}
            if spec_json:
                params["spec_json"] = spec_json
            if path:
                params["path"] = path
            return execute_re_native_tool(db, principal, "inspect_api_contract", params)

    @server.tool(name="nexus_recommend_tools", description="Recommend verified tools matching a task intent.")
    def nexus_recommend_tools(intent: str, limit: int = 5) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            require_scope(principal, "tools:read")
            res = discovery.recommend(db, principal=principal, intent=intent, limit=limit)
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_execute_tool", description="Execute a registered tool inside the NEXUS TOOLX secure runtime.")
    def nexus_execute_tool(tool_id: str, params_json: str = "{}") -> str:
        params = json.loads(params_json) if params_json.strip() else {}
        with session_scope() as db:
            principal = principal_for(db)
            approved = has_approved_request(
                db,
                tenant_id=principal.tenant_id,
                action_type="tool_execute",
                target_type="tool",
                target_id=tool_id,
                requested_by=principal.actor_id,
            )
            ex = executor.execute_tool(db, principal=principal, tool_id=tool_id, params=params, has_approval=approved)
            return json.dumps(
                {
                    "execution_id": ex.id,
                    "status": ex.status,
                    "output": ex.output_payload,
                    "error": ex.error_message,
                    "sandbox_mode": ex.sandbox_mode,
                    "duration_ms": ex.duration_ms,
                },
                ensure_ascii=False,
                default=str,
            )

    @server.tool(name="nexus_create_tool", description="Create, statically analyze, sandbox-test, and register a new tool in personal scope.")
    def nexus_create_tool(
        namespace: str,
        name: str,
        description: str,
        category: str,
        source_code: str = "",
        smoke_test_input_json: str = "{}",
    ) -> str:
        smoke_in = json.loads(smoke_test_input_json) if smoke_test_input_json.strip() else {}
        with session_scope() as db:
            principal = principal_for(db)
            res = factory.build_tool(
                db,
                principal=principal,
                namespace=namespace,
                name=name,
                description=description,
                category=category,
                source_code=source_code or None,
                smoke_test_input=smoke_in or None,
            )
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_memory_store", description="Store a permission-controlled memory record (blocks secrets automatically).")
    def nexus_memory_store(category: str, title: str, content: str, source: str = "", confidence: float = 0.7) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            rec = memory_engine.create_memory(
                db,
                principal=principal,
                category=MemoryCategory(category),
                title=title,
                content=content,
                source=source,
                confidence=confidence,
            )
            return json.dumps(memory_engine.serialize(rec), ensure_ascii=False, default=str)

    @server.tool(name="nexus_memory_search", description="Search tenant-isolated persistent memory with cosine similarity ranking.")
    def nexus_memory_search(query: str, category: str = "", limit: int = 10) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            res = memory_engine.search_memories(
                db,
                principal=principal,
                query=query,
                category=category or None,
                limit=limit,
            )
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_orchestrate", description="Run the central Cognitive Orchestrator across intent, memory, tools, planning, and multi-agent.")
    def nexus_orchestrate(objective: str, max_agents: int = 5) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            task = TaskContract(objective=objective, max_iterations=max(2, min(max_agents, 8)))
            approved = require_multi_agent(db, principal, task_id=task.task_id)
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mcp.nexus_orchestrate",
                resource_type="agent_task",
                resource_id=task.task_id,
                details={"objective": objective[:200], "max_agents": max_agents, "approval_used": approved},
            )
            res = orchestrator.orchestrate(db, principal=principal, objective=objective, max_agents=max_agents)
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_multi_agent_run", description="Execute a bounded multi-agent analysis with critic and verification specialists.")
    def nexus_multi_agent_run(objective: str, max_iterations: int = 6) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            task = TaskContract(objective=objective, max_iterations=max_iterations)
            approved = require_multi_agent(db, principal, task_id=task.task_id)
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="mcp.nexus_multi_agent_run",
                resource_type="agent_task",
                resource_id=task.task_id,
                details={"objective": objective[:200], "max_iterations": max_iterations, "approval_used": approved},
            )
            res = ma_orchestrator.execute_contract(task)
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_research_add", description="Store an evidence source with credibility scoring and epistemic label.")
    def nexus_research_add(
        title: str,
        excerpt: str,
        url: str = "",
        source_type: str = "technical_doc",
        epistemic_label: str = "evidence",
    ) -> str:
        with session_scope() as db:
            principal = principal_for(db)
            src = research_engine.add_source(
                db,
                principal=principal,
                title=title,
                excerpt=excerpt,
                url=url,
                source_type=source_type,
                epistemic_label=EpistemicLabel(epistemic_label),
            )
            return json.dumps(
                {
                    "id": src.id,
                    "title": src.title,
                    "credibility_score": src.credibility_score,
                    "epistemic_label": src.epistemic_label,
                },
                ensure_ascii=False,
            )

    @server.resource("nexus://engines/catalog", description="Catalog of all 30 NEXUS TOOLX intelligence engines.")
    def engines_catalog() -> str:
        return json.dumps([e.model_dump() for e in ALL_30_ENGINES], ensure_ascii=False, indent=2)

    @server.resource("nexus://system/status", description="Live NEXUS TOOLX database tenant summary.")
    def system_status() -> str:
        with session_scope() as db:
            tenants = len(list(db.scalars(select(Tenant.id))))
            return json.dumps({"product": "NEXUS TOOLX", "version": __version__, "engines": len(ALL_30_ENGINES), "tenants": tenants})

    # Cover every tool execution route, including direct in-process calls and
    # stdio protocol calls, with the same rate limiter. HTTP requests already
    # counted by MCPRateLimitMiddleware are identified by the request context.
    _original_call_tool = server.call_tool

    async def _rate_limited_call_tool(*args: Any, **kwargs: Any) -> Any:
        from core.errors import RateLimitExceededError

        raw_name = kwargs.get("name") if "name" in kwargs else (args[0] if args else "")
        target = normalize_tool_name(str(raw_name or "unknown"))
        context = rate_limit_context.get()
        if context is not None and target in context.get("checked_tools", set()):
            return await _original_call_tool(*args, **kwargs)
        principal, raw_credential = _resolve_rate_limit_principal()
        limiter = get_mcp_rate_limiter()
        try:
            decision = limiter.acquire(principal, tool=target, raw_credential=raw_credential)
        except RateLimitExceededError as exc:
            raise RateLimitExceededError(
                exc.message, retry_after=exc.retry_after, details=exc.details
            ) from exc
        try:
            if context is not None:
                context.setdefault("checked_tools", set()).add(target)
            return await _original_call_tool(*args, **kwargs)
        finally:
            limiter.release(decision)

    server.call_tool = _rate_limited_call_tool  # type: ignore[method-assign]

    return server


def bootstrap_runtime_data() -> None:
    """Initialize schema and idempotently seed native tools and provider profiles."""
    init_db()
    register_re_handlers()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        seed_native_tools(db, tenant.id)
        seed_re_tools(db, tenant.id)
        seed_default_providers(db, tenant.id)


def run_mcp_server(transport: str | None = None, *, host: str | None = None, port: int | None = None) -> None:
    """Start the official MCP v2 server over stdio or authenticated streamable-http."""
    bootstrap_runtime_data()
    settings = get_settings()
    selected = (transport or settings.mcp_transport).strip().lower()
    if selected not in {"stdio", "streamable-http"}:
        raise ValueError("MCP transport must be 'stdio' or 'streamable-http'.")
    if selected == "streamable-http":
        bind_host = (host or settings.mcp_host).strip()
        normalized_host = _normalize_host(bind_host)
        if normalized_host not in _LOOPBACK_HOSTS and not settings.mcp_allow_remote_http:
            raise SecurityViolationError(
                "Refusing to bind the MCP streamable-http gateway to a non-loopback host "
                f"('{bind_host}'). Set MCP_ALLOW_REMOTE_HTTP=true only behind TLS and explicit "
                "network access controls."
            )
        if settings.is_production and not settings.mcp_http_require_auth:
            raise SecurityViolationError("MCP streamable-http authentication cannot be disabled in production.")
        server = create_mcp_server(transport="streamable-http")
        starlette_app = create_mcp_http_app(
            server,
            host=bind_host,
            streamable_http_path=settings.mcp_streamable_path,
        )
        import anyio
        import uvicorn

        config = uvicorn.Config(
            starlette_app,
            host=bind_host,
            port=port or settings.mcp_port,
            log_level=settings.log_level.lower(),
        )
        anyio.run(uvicorn.Server(config).serve)
    else:
        server = create_mcp_server(transport="stdio")
        server.run(transport="stdio")


def create_mcp_http_app(
    server: MCPServer,
    *,
    host: str = "127.0.0.1",
    streamable_http_path: str | None = None,
    **kwargs: Any,
) -> Any:
    """Build the Streamable HTTP Starlette app wrapped with rate-limit middleware."""
    settings = get_settings()
    path = streamable_http_path or settings.mcp_streamable_path
    starlette_app = server.streamable_http_app(
        streamable_http_path=path,
        host=host,
        **kwargs,
    )
    starlette_app.add_middleware(
        MCPRateLimitMiddleware,
        verifier=NexusTokenVerifier(),
    )
    return starlette_app
