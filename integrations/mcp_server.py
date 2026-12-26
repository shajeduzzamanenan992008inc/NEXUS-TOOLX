"""Official MCP Python SDK v2 (`MCPServer`) gateway for NEXUS TOOLX.

Connects Claude, ChatGPT, Gemini, local models, and custom MCP clients to the
unified NEXUS TOOLX Tool Registry, Memory, Knowledge Graph, Research, Model
Router, Multi-Agent Orchestrator, Tool Factory, and Secure Execution Runtime.
"""

from __future__ import annotations

import json
import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select

from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract
from core.config import get_settings
from core.intelligence.catalog import ALL_30_ENGINES
from core.orchestrator.engine import CognitiveOrchestrator
from core.types import AutonomyLevel, EpistemicLabel, MemoryCategory, Principal, UserRole
from core.version import __version__
from engines.research.engine import ResearchIntelligenceEngine
from engines.tool_creation.engine import AIToolCreationEngine
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from execution.permissions.approvals import has_approved_request
from execution.permissions.auth import (
    authenticate_api_key,
    ensure_default_tenant_and_bootstrap_admin,
)
from execution.permissions.rbac import default_scopes_for_role
from execution.runtime.executor import SecureExecutionEngine
from memory.engine import PersistentMemoryEngine
from models.capability_profiles.defaults import seed_default_providers
from registry.metadata.native_tools import seed_native_tools
from storage.database import init_db, session_scope
from storage.models import Tenant


def _resolve_mcp_principal(db: Any) -> Principal:
    """Resolve authenticated principal from NEXUS_API_KEY env var, or read-only default tenant context."""
    raw_key = os.getenv("NEXUS_API_KEY", "").strip()
    if raw_key:
        return authenticate_api_key(db, raw_key)
    tenant = ensure_default_tenant_and_bootstrap_admin(db)
    return Principal(
        actor_id="mcp-local-stdio",
        actor_type="agent",
        tenant_id=tenant.id,
        role=UserRole.MEMBER,
        scopes=default_scopes_for_role(UserRole.DEVELOPER),
        autonomy_level=AutonomyLevel.L2,
    )


def create_mcp_server() -> MCPServer:
    """Build and return the configured MCPServer v2 instance."""
    settings = get_settings()
    server = MCPServer(
        name=settings.mcp_server_name,
        title="NEXUS TOOLX",
        description="Universal AI Intelligence & Capability Infrastructure (30 engines, 3-level registry, multi-agent, memory, tool factory).",
        version=__version__,
    )

    discovery = UniversalToolDiscoveryEngine()
    executor = SecureExecutionEngine()
    memory_engine = PersistentMemoryEngine()
    research_engine = ResearchIntelligenceEngine()
    orchestrator = CognitiveOrchestrator()
    ma_orchestrator = MultiAgentOrchestrator()
    factory = AIToolCreationEngine()

    @server.tool(name="nexus_discover_tools", description="Search the NEXUS TOOLX three-level tool registry.")
    def nexus_discover_tools(query: str = "", category: str = "", page: int = 1, page_size: int = 20) -> str:
        with session_scope() as db:
            principal = _resolve_mcp_principal(db)
            res = discovery.search(
                db,
                principal=principal,
                query=query,
                category=category or None,
                page=page,
                page_size=page_size,
            )
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_recommend_tools", description="Recommend verified tools matching a task intent.")
    def nexus_recommend_tools(intent: str, limit: int = 5) -> str:
        with session_scope() as db:
            principal = _resolve_mcp_principal(db)
            res = discovery.recommend(db, principal=principal, intent=intent, limit=limit)
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_execute_tool", description="Execute a registered tool inside the NEXUS TOOLX secure runtime.")
    def nexus_execute_tool(tool_id: str, params_json: str = "{}") -> str:
        params = json.loads(params_json) if params_json.strip() else {}
        with session_scope() as db:
            principal = _resolve_mcp_principal(db)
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
            principal = _resolve_mcp_principal(db)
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
            principal = _resolve_mcp_principal(db)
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
            principal = _resolve_mcp_principal(db)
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
            principal = _resolve_mcp_principal(db)
            res = orchestrator.orchestrate(db, principal=principal, objective=objective, max_agents=max_agents)
            return json.dumps(res, ensure_ascii=False, default=str)

    @server.tool(name="nexus_multi_agent_run", description="Execute a bounded multi-agent analysis with critic and verification specialists.")
    def nexus_multi_agent_run(objective: str, max_iterations: int = 6) -> str:
        res = ma_orchestrator.execute_contract(
            TaskContract(objective=objective, max_iterations=max_iterations)
        )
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
            principal = _resolve_mcp_principal(db)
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

    return server


def bootstrap_runtime_data() -> None:
    """Initialize schema and idempotently seed native tools and provider profiles."""
    init_db()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        seed_native_tools(db, tenant.id)
        seed_default_providers(db, tenant.id)


def run_mcp_server(transport: str | None = None, *, host: str | None = None, port: int | None = None) -> None:
    """Start the official MCP v2 server over stdio or streamable-http."""
    bootstrap_runtime_data()
    settings = get_settings()
    selected = transport or settings.mcp_transport
    server = create_mcp_server()
    if selected == "streamable-http":
        server.run(
            transport="streamable-http",
            host=host or settings.mcp_host,
            port=port or settings.mcp_port,
            streamable_http_path=settings.mcp_streamable_path,
        )
    else:
        server.run(transport="stdio")
