"""FastAPI Gateway for NEXUS TOOLX — backs all 18 dashboard sections and external APIs."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agents.collaboration.engine import MultiAgentOrchestrator, TaskContract
from agents.evaluation.engine import CapabilityAssessmentEngine
from agents.gateway.engine import UniversalAgentGateway
from agents.pipeline import AgentExecutionPipeline
from agents.specialists.roster import SPECIALIST_PROFILES
from api.autonomous import router as autonomous_router
from api.deps import get_current_principal
from api.rate_limits import router as rate_limits_router
from api.registries import router as registries_router
from api.schemas import (
    AgentPipelineRequest,
    AgentRegisterRequest,
    ApiKeyCreateRequest,
    ApprovalDecisionRequest,
    DecisionRequest,
    EmergencyStopRequest,
    ImprovementCreateRequest,
    KnowledgeEntityRequest,
    KnowledgeLinkRequest,
    LoginRequest,
    McpConnectionCreateRequest,
    MemoryCreateRequest,
    MemoryUpdateRequest,
    ModelRouteRequest,
    MultiAgentRequest,
    OrchestrateRequest,
    RegisterRequest,
    ResearchSourceRequest,
    ReverseEngFormatRequest,
    ReverseEngOpenApiRequest,
    ReverseEngPythonRequest,
    SecurityScanRequest,
    SimulationRequest,
    ToolCreateRequest,
    ToolExecuteRequest,
    ToolImportRequest,
    ToolLifecycleRequest,
    ToolRollbackRequest,
    ToolVerifyRequest,
    WorkflowCreateRequest,
    WorkflowExecuteRequest,
)
from api.tool_center import router as tool_center_router
from api.tool_intelligence import router as tool_intelligence_router
from core.config import get_settings
from core.errors import ConflictError, NexusError, NotFoundError, ValidationFailureError
from core.intelligence.catalog import ALL_30_ENGINES
from core.intelligence.learning_engine import LearningIntelligenceEngine
from core.intelligence.ops_engines import PerformanceIntelligenceEngine, RecoveryIntelligenceEngine
from core.logging_utils import configure_logging, correlation_id_var, new_correlation_id
from core.orchestrator.engine import CognitiveOrchestrator
from core.planning.engine import DecisionIntelligenceEngine, DecisionOption
from core.types import Principal, TrustStatus, UserRole, utc_now
from core.version import __version__, build_info
from engines.agent_import.engine import AgentToolImportEngine
from engines.composition.engine import ToolCompositionEngine
from engines.federation.engine import McpFederationEngine
from engines.lifecycle.engine import ToolLifecycleEngine
from engines.research.engine import KnowledgeSynthesisEngine, ResearchIntelligenceEngine
from engines.reverse_engineering.catalog import provider_inventory, search_catalog
from engines.reverse_engineering.engine import AuthorizedReverseEngineeringEngine
from engines.reverse_engineering.proprietary_alternatives import proprietary_binaries_report
from engines.security.engine import SecurityIntelligenceEngine
from engines.simulation.engine import PredictionSimulationEngine
from engines.tool_creation.engine import AIToolCreationEngine
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from engines.verification.engine import VerificationIntelligenceEngine
from execution.monitoring.monitor import runtime_monitor
from execution.permissions.approvals import has_approved_request
from execution.permissions.audit import record_audit
from execution.permissions.auth import (
    authenticate_user,
    create_api_key,
    ensure_default_tenant_and_bootstrap_admin,
    register_user,
    revoke_api_key,
)
from execution.permissions.rbac import require_multi_agent, require_role, require_scope, require_tenant_match
from execution.runtime.executor import SecureExecutionEngine
from integrations.diagnostics import collect_diagnostics, collect_engine_statuses
from memory.engine import PersistentMemoryEngine
from memory.knowledge_graph.engine import KnowledgeGraphEngine
from models.capability_profiles.defaults import seed_default_providers
from models.providers.adapters import (
    check_provider_health,
    is_provider_configured,
    list_provider_models,
)
from models.router.engine import ModelIntelligenceRouter, RoutingRequirements
from registry.metadata.native_tools import register_all_native_handlers, seed_native_tools
from registry.metadata.re_tools import register_re_handlers, seed_re_tools
from registry.registries import RegistryStructureService
from registry.service import ToolRegistryService
from storage.cache import get_cache
from storage.database import check_db_health, get_db, init_db, session_scope
from storage.models import (
    Agent,
    ApiKey,
    ApprovalRequest,
    AuditEvent,
    BackgroundJob,
    EvaluationRun,
    ImprovementProposal,
    McpConnection,
    ModelProfile,
    ModelProvider,
    SecurityEvent,
    ToolExecution,
    ToolImport,
    ToolRegistryRecord,
    ToolTest,
    User,
    Workflow,
    WorkflowExecution,
)
from workers.worker import enqueue_job


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.is_production:
        errors = settings.production_config_errors()
        if errors:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(errors))
    init_db()
    register_all_native_handlers()
    register_re_handlers()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        seed_native_tools(db, tenant.id)
        seed_re_tools(db, tenant.id)
        seed_default_providers(db, tenant.id)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    docs_enabled = settings.enable_api_docs and not settings.is_production
    app = FastAPI(
        title="NEXUS TOOLX API",
        version=__version__,
        description="Universal AI Intelligence & Capability Infrastructure API.",
        lifespan=_lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _correlation_middleware(request: Request, call_next: Any):
        cid = request.headers.get("X-Correlation-ID") or new_correlation_id()
        token = correlation_id_var.set(cid)
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
            )
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            if get_settings().is_production:
                response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            return response
        finally:
            correlation_id_var.reset(token)

    @app.exception_handler(NexusError)
    async def _nexus_error_handler(_req: Request, exc: NexusError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.error_code, "message": exc.message, "details": exc.details},
        )

    # Instantiate stateless engine coordinators.
    discovery = UniversalToolDiscoveryEngine()
    registry_svc = ToolRegistryService()
    executor = SecureExecutionEngine()
    factory = AIToolCreationEngine()
    importer = AgentToolImportEngine()
    federation = McpFederationEngine()
    composer = ToolCompositionEngine()
    re_engine = AuthorizedReverseEngineeringEngine()
    verifier = VerificationIntelligenceEngine()
    sec_engine = SecurityIntelligenceEngine()
    lifecycle = ToolLifecycleEngine()
    memory_engine = PersistentMemoryEngine()
    kg_engine = KnowledgeGraphEngine()
    research_engine = ResearchIntelligenceEngine()
    synth_engine = KnowledgeSynthesisEngine()
    sim_engine = PredictionSimulationEngine()
    decision_engine = DecisionIntelligenceEngine()
    orchestrator = CognitiveOrchestrator()
    ma_orchestrator = MultiAgentOrchestrator()
    agent_pipeline = AgentExecutionPipeline()
    agent_gw = UniversalAgentGateway()
    router = ModelIntelligenceRouter()
    cap_engine = CapabilityAssessmentEngine()
    learning = LearningIntelligenceEngine()
    perf_engine = PerformanceIntelligenceEngine()
    recovery = RecoveryIntelligenceEngine()

    prefix = "/api/v1"
    app.include_router(tool_center_router, prefix=prefix)
    app.include_router(tool_intelligence_router, prefix=prefix)
    app.include_router(registries_router, prefix=prefix)
    app.include_router(autonomous_router, prefix=prefix)
    app.include_router(rate_limits_router, prefix=prefix)

    # ---------------- HEALTH & METADATA ----------------
    @app.get(f"{prefix}/health")
    def health() -> dict[str, Any]:
        db_health = check_db_health()
        cache_health = get_cache().check_health()
        overall = "healthy"
        if db_health.get("status") != "healthy":
            overall = "unavailable"
        elif cache_health.get("status") != "healthy":
            overall = "degraded"
        elif get_settings().is_production and cache_health.get("distributed") is False:
            # Production multi-worker must fail closed when distributed coordination is unavailable.
            overall = "degraded"
        return {
            "product": "NEXUS TOOLX",
            "version": __version__,
            "status": overall,
            "database": db_health,
            "cache": cache_health,
            "runtime": runtime_monitor.snapshot(),
            # Public health must not disclose configuration weaknesses in production.
            "production_warnings": [] if get_settings().is_production else get_settings().validate_production_safety(),
        }

    @app.get(f"{prefix}/ready")
    def ready() -> Any:
        db_health = check_db_health()
        cache_health = get_cache().check_health()
        if db_health.get("status") != "healthy":
            return JSONResponse(status_code=503, content={"status": "unavailable", "database": db_health})
        return {"status": "ready", "database": db_health, "cache": cache_health}

    @app.get(f"{prefix}/version")
    def version() -> dict[str, Any]:
        info = build_info()
        return {"product": "NEXUS TOOLX", **info, "environment": get_settings().app_env}

    @app.get(f"{prefix}/diagnostics")
    def diagnostics(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return collect_diagnostics(db, principal=principal)

    @app.get(f"{prefix}/engines")
    def list_engines() -> dict[str, Any]:
        items = collect_engine_statuses()
        return {"count": len(items), "items": items}

    # ---------------- AUTH ----------------

    @app.post(f"{prefix}/chatbot", status_code=200)
    def chatbot_message(
        body: dict[str, Any],
        principal: Principal = Depends(get_current_principal),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        """User Chatbot: informational Q&A only. Never consumes Admin AI Provider credits.
        
        Allowed:
        - Explain MCP
        - Explain MCP servers and clients
        - Explain tool schemas and configuration
        - Help configure compatible MCP clients
        - Explain authentication and endpoint settings
        - Provide basic connection troubleshooting
        - Explain Global Tool documentation and usage
        
        Forbidden:
        - Tool testing
        - Tool execution
        - Tool generation
        - Tool importing
        - Security scanning
        - Benchmarking
        - Global Registry operations
        - Autonomous platform workflows
        - Admin operations
        - Admin AI Provider orchestration
        
        Critical: User Chatbot must NEVER call Admin-managed AI Providers or consume Admin AI Provider API credits.
        The User Chatbot uses a separately provisioned local/included model.
        """
        user_msg = body.get('message', '').strip().lower()
        # Simple text-based responses without any AI provider calls
        _responses = {
            'hello': 'Hello! I am NEXUS TOOLX chatbot. Ask me about MCP configuration, tool schemas, or how to connect your MCP clients.',
            'mcp what': 'MCP (Model Context Protocol) is a standard for AI applications to communicate with tool servers. It defines how tools are discovered, invoked, and their schemas are described.',
            'tool schema': 'A tool schema defines the input parameters a tool accepts (with types and validation) and the output it produces. It ensures MCP clients can properly format requests.',
            'connect mcp': 'To connect an MCP client: obtain the endpoint URL, configure authentication (API key or Bearer token), select the transport (stdio or streamable-http), then register the connection via the dashboard.',
            'global tool': 'Global Tools are permanently stored in the GLOBAL_PUBLIC registry scope. They are independent of any contributor account. Published tools are discoverable and usable by eligible users through the Cloud MCP Gateway.',
            'chatbot credits': "The User Chatbot uses a separately provisioned local/included model and NEVER consumes the Admin's configured AI Provider API credits. This isolation is enforced at backend routing, credentials, and accounting levels.",
        }
        for key, val in _responses.items():
            if key in user_msg:
                return {'response': val, 'status': 'informational', 'source': 'local_chatbot'}
        # Default fallback
        return {
            'response': 'I am NEXUS TOOLX chatbot. I can answer questions about MCP configuration, tool schemas, Global Tool documentation, and how to configure MCP connections. I cannot test tools, execute implementations, or access Admin AI Provider credits.',
            'status': 'informational',
            'source': 'local_chatbot',
        }

    @app.post(f"{prefix}/auth/register", status_code=201)
    def auth_register(body: RegisterRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
        user, tenant = register_user(
            db,
            tenant_slug=body.tenant_slug,
            email=body.email,
            display_name=body.display_name,
            password=body.password,
            role=body.role,
        )
        # New tenants get their own provider profile rows (tenant-scoped).
        seed_default_providers(db, tenant.id)
        token, principal = authenticate_user(
            db,
            tenant_slug=tenant.slug,
            email=body.email,
            password=body.password,
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {"id": user.id, "email": user.email, "display_name": user.display_name, "role": user.role, "tenant_slug": tenant.slug},
            "principal": principal.model_dump(),
        }

    @app.post(f"{prefix}/auth/login")
    def auth_login(body: LoginRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
        token, principal = authenticate_user(
            db,
            tenant_slug=body.tenant_slug,
            email=body.email,
            password=body.password,
        )
        return {"access_token": token, "token_type": "bearer", "principal": principal.model_dump()}

    @app.get(f"{prefix}/auth/me")
    def auth_me(principal: Principal = Depends(get_current_principal)) -> dict[str, Any]:
        return principal.model_dump()

    @app.post(f"{prefix}/auth/api-keys", status_code=201)
    def api_key_create(body: ApiKeyCreateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        raw, rec = create_api_key(db, principal=principal, name=body.name, scopes=body.scopes, agent_id=body.agent_id, expires_days=body.expires_days)
        return {"id": rec.id, "name": rec.name, "key_prefix": rec.key_prefix, "api_key": raw, "scopes": rec.scopes}

    @app.get(f"{prefix}/auth/api-keys")
    def api_key_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rows = list(db.scalars(select(ApiKey).where(ApiKey.tenant_id == principal.tenant_id).order_by(ApiKey.created_at.desc())))
        return {
            "items": [
                {"id": k.id, "name": k.name, "key_prefix": k.key_prefix, "scopes": k.scopes, "is_revoked": k.is_revoked, "agent_id": k.agent_id}
                for k in rows
            ]
        }

    @app.delete(f"{prefix}/auth/api-keys/{{key_id}}")
    def api_key_revoke(key_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rec = revoke_api_key(db, principal=principal, key_id=key_id)
        return {"id": rec.id, "name": rec.name, "key_prefix": rec.key_prefix, "is_revoked": rec.is_revoked}

    # ---------------- OVERVIEW & ANALYTICS ----------------
    @app.get(f"{prefix}/overview")
    def overview(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return {
            "engines_count": len(ALL_30_ENGINES),
            "capabilities": cap_engine.assess_tenant(db, principal.tenant_id),
            "security": sec_engine.posture_summary(db, principal.tenant_id),
            "performance": perf_engine.summary(db, principal.tenant_id),
            "categories": discovery.category_summary(db, principal=principal),
            "runtime": runtime_monitor.snapshot(),
        }

    @app.get(f"{prefix}/analytics")
    def analytics(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return {
            "performance": perf_engine.summary(db, principal.tenant_id),
            "capabilities": cap_engine.assess_tenant(db, principal.tenant_id),
            "categories_live": discovery.category_summary(db, principal=principal, include_benchmark=False),
            "categories_with_benchmark": discovery.category_summary(db, principal=principal, include_benchmark=True),
            "benchmark_records": int(
                db.scalar(
                    select(func.count(ToolRegistryRecord.id)).where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.is_benchmark.is_(True),
                    )
                )
                or 0
            ),
        }

    # ---------------- TOOLS, REGISTRY, FACTORY, IMPORT, LIFECYCLE ----------------
    @app.get(f"{prefix}/tools")
    def tools_search(
        q: str = "",
        category: str | None = None,
        scope: str | None = None,
        trust_status: str | None = None,
        include_benchmark: bool = False,
        include_revoked: bool = False,
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=200),
        principal: Principal = Depends(get_current_principal),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return discovery.search(
            db,
            principal=principal,
            query=q,
            category=category,
            scope=scope,
            trust_status=trust_status,
            include_benchmark=include_benchmark,
            include_revoked=include_revoked,
            page=page,
            page_size=page_size,
        )

    @app.get(f"{prefix}/tools/recommend")
    def tools_recommend(intent: str, limit: int = 5, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return {"items": discovery.recommend(db, principal=principal, intent=intent, limit=limit)}

    @app.get(f"{prefix}/tools/duplicates")
    def tools_duplicates(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return {"items": registry_svc.find_duplicates(db, principal.tenant_id)}

    @app.post(f"{prefix}/tools/factory", status_code=201)
    def tools_factory_create(body: ToolCreateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return factory.build_tool(
            db,
            principal=principal,
            namespace=body.namespace,
            name=body.name,
            description=body.description,
            category=body.category,
            input_schema=body.input_schema,
            output_schema=body.output_schema,
            source_code=body.source_code,
            smoke_test_input=body.smoke_test_input,
            registry_scope=body.registry_scope,
            license_spdx=body.license_spdx,
            tags=body.tags,
            force_create=body.force_create,
        )

    @app.post(f"{prefix}/tools/import", status_code=201)
    def tools_import(body: ToolImportRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return importer.import_tool(
            db,
            principal=principal,
            manifest=body.manifest,
            source_agent_id=body.source_agent_id,
            import_format=body.import_format,
            run_smoke_test=body.run_smoke_test,
        )

    @app.get(f"{prefix}/tools/imports")
    def tools_import_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        rows = list(db.scalars(select(ToolImport).where(ToolImport.tenant_id == principal.tenant_id).order_by(ToolImport.created_at.desc()).limit(100)))
        return {
            "items": [
                {
                    "id": r.id,
                    "tool_id": r.tool_id,
                    "source_agent_id": r.source_agent_id,
                    "import_format": r.import_format,
                    "status": r.status,
                    "validation_report": r.validation_report,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]
        }

    @app.post(f"{prefix}/tools/{{tool_id}}/execute")
    def tools_execute(tool_id: str, body: ToolExecuteRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        # Approval is verified from the database; client-supplied booleans are ignored.
        approved = has_approved_request(
            db,
            tenant_id=principal.tenant_id,
            action_type="tool_execute",
            target_type="tool",
            target_id=tool_id,
            requested_by=principal.actor_id,
        )
        ex = executor.execute_tool(
            db,
            principal=principal,
            tool_id=tool_id,
            params=body.params,
            has_approval=approved,
            timeout_seconds=body.timeout_seconds,
        )
        return {
            "id": ex.id,
            "tool_id": ex.tool_id,
            "status": ex.status,
            "output": ex.output_payload,
            "error": ex.error_message,
            "sandbox_mode": ex.sandbox_mode,
            "duration_ms": ex.duration_ms,
        }

    @app.post(f"{prefix}/tools/{{tool_id}}/verify")
    def tools_verify(tool_id: str, body: ToolVerifyRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return verifier.verify_tool(db, principal=principal, tool_id=tool_id, test_cases=body.test_cases, suite_name=body.suite_name)

    @app.post(f"{prefix}/tools/{{tool_id}}/lifecycle")
    def tools_lifecycle(tool_id: str, body: ToolLifecycleRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        tool = lifecycle.transition(db, principal=principal, tool_id=tool_id, target_status=body.target_status, note=body.note)
        return discovery.serialize(tool)

    @app.post(f"{prefix}/tools/{{tool_id}}/promote")
    def tools_promote(tool_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        req = registry_svc.request_global_promotion(db, principal=principal, tool_id=tool_id, summary="Request global verified registry promotion.")
        return {"approval_request_id": req.id, "status": req.status}

    @app.post(f"{prefix}/tools/{{tool_id}}/request-approval", status_code=201)
    def tools_request_approval(tool_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        if tool.registry_scope != "global" or tool.trust_status != TrustStatus.APPROVED.value:
            require_tenant_match(principal, tool.tenant_id)
        req = ApprovalRequest(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            requested_by=principal.actor_id,
            action_type="tool_execute",
            target_type="tool",
            target_id=tool.id,
            risk_level="high" if tool.trust_status == TrustStatus.UNTRUSTED.value else "medium",
            status="pending",
            summary=f"Approve execution of tool '{tool.namespace}.{tool.name}'.",
            payload={"tool_id": tool.id, "trust_status": tool.trust_status},
        )
        db.add(req)
        record_audit(db, tenant_id=principal.tenant_id, actor_id=principal.actor_id, action="tool.approval_requested", resource_type="tool", resource_id=tool.id)
        db.flush()
        return {"approval_request_id": req.id, "status": req.status, "tool_id": tool.id}

    @app.post(f"{prefix}/tools/{{tool_id}}/rollback")
    def tools_rollback(tool_id: str, body: ToolRollbackRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        tool = registry_svc.rollback_version(db, principal=principal, tool_id=tool_id, target_version=body.target_version)
        return discovery.serialize(tool)

    @app.get(f"{prefix}/executions")
    def list_executions(limit: int = 50, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rows = list(db.scalars(select(ToolExecution).where(ToolExecution.tenant_id == principal.tenant_id).order_by(ToolExecution.started_at.desc()).limit(min(limit, 200))))
        return {
            "items": [
                {
                    "id": e.id,
                    "tool_id": e.tool_id,
                    "actor_id": e.actor_id,
                    "status": e.status,
                    "sandbox_mode": e.sandbox_mode,
                    "duration_ms": e.duration_ms,
                    "error_message": e.error_message,
                    "started_at": e.started_at.isoformat(),
                }
                for e in rows
            ]
        }

    # ---------------- AGENTS & MULTI-AGENT ----------------
    @app.get(f"{prefix}/agents/compatibility")
    def agents_compatibility() -> dict[str, Any]:
        return {"platforms": agent_gw.compatibility_matrix()}

    @app.get(f"{prefix}/agents/specialists")
    def agents_specialists() -> dict[str, Any]:
        return {"items": [{"role": r.value, **meta} for r, meta in SPECIALIST_PROFILES.items()]}

    @app.get(f"{prefix}/agents")
    def agents_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "agents:read")
        rows = list(db.scalars(select(Agent).where(Agent.tenant_id == principal.tenant_id).order_by(Agent.created_at.desc())))
        return {"items": [agent_gw.serialize(a) for a in rows]}

    @app.post(f"{prefix}/agents", status_code=201)
    def agents_register(body: AgentRegisterRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return agent_gw.register_agent(
            db,
            principal=principal,
            name=body.name,
            agent_type=body.agent_type,
            platform=body.platform,
            role_summary=body.role_summary,
            autonomy_level=body.autonomy_level,
            scopes=body.scopes,
            capabilities=body.capabilities,
            issue_api_key=body.issue_api_key,
        )

    @app.post(f"{prefix}/multi-agent/run")
    def multi_agent_run(body: MultiAgentRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        task = TaskContract(
            objective=body.objective,
            max_depth=body.max_depth,
            max_iterations=body.max_iterations,
            selected_roles=body.selected_roles,
        )
        require_multi_agent(db, principal, task_id=task.task_id)
        return ma_orchestrator.execute_contract(task)

    @app.post(f"{prefix}/agents/pipeline")
    def agents_pipeline_run(body: AgentPipelineRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return agent_pipeline.run(
            db,
            principal=principal,
            objective=body.objective,
            max_agents=body.max_agents,
            allowed_tool_names=body.allowed_tool_names,
        )

    # ---------------- MODELS & ROUTER ----------------
    @app.get(f"{prefix}/models")
    def models_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "models:read")
        providers = list(db.scalars(select(ModelProvider).where(ModelProvider.tenant_id == principal.tenant_id)))
        profiles = list(db.scalars(select(ModelProfile).where(ModelProfile.tenant_id == principal.tenant_id)))
        return {
            "providers": [
                {
                    "id": p.id,
                    "name": p.name,
                    "provider_type": p.provider_type,
                    "base_url": p.base_url,
                    "api_key_env": p.api_key_env,
                    "is_local": p.is_local,
                    "privacy_tier": p.privacy_tier,
                    "configured": is_provider_configured(p.provider_type, p.api_key_env, p.is_local),
                    "health_status": p.health_status,
                }
                for p in providers
            ],
            "profiles": [
                {
                    "id": m.id,
                    "provider_id": m.provider_id,
                    "model_id": m.model_id,
                    "display_name": m.display_name,
                    "task_strengths": m.task_strengths,
                    "reasoning_score": m.reasoning_score,
                    "coding_score": m.coding_score,
                    "multimodal": m.multimodal,
                    "context_window": m.context_window,
                    "cost_per_1k_input": m.cost_per_1k_input,
                    "cost_per_1k_output": m.cost_per_1k_output,
                    "verified_capabilities": m.verified_capabilities,
                }
                for m in profiles
            ],
        }

    @app.post(f"{prefix}/models/{{provider_id}}/health")
    async def models_provider_health(provider_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "models:read")
        provider = db.get(ModelProvider, provider_id)
        if provider is None:
            raise NotFoundError(f"Model provider '{provider_id}' not found.")
        require_tenant_match(principal, provider.tenant_id)
        check = await check_provider_health(
            provider_type=provider.provider_type,
            base_url=provider.base_url,
            api_key_env=provider.api_key_env,
            is_local=provider.is_local,
            timeout_seconds=min(provider.timeout_seconds, 10.0),
        )
        provider.health_status = check["status"]
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="model.provider_health_check",
            resource_type="model_provider",
            resource_id=provider.id,
            details={"provider": provider.name, "status": check["status"], "error_kind": check.get("error_kind")},
        )
        db.flush()
        return {"provider_id": provider.id, "provider": provider.name, "health": check, "health_status": provider.health_status}

    @app.get(f"{prefix}/models/{{provider_id}}/models")
    async def models_provider_discover(provider_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "models:read")
        provider = db.get(ModelProvider, provider_id)
        if provider is None:
            raise NotFoundError(f"Model provider '{provider_id}' not found.")
        require_tenant_match(principal, provider.tenant_id)
        try:
            models = await list_provider_models(
                provider_type=provider.provider_type,
                base_url=provider.base_url,
                api_key_env=provider.api_key_env,
                timeout_seconds=min(provider.timeout_seconds, 10.0),
            )
        except Exception as exc:  # noqa: BLE001 - provider discovery reports failure honestly
            provider.health_status = "unreachable"
            db.flush()
            return {"provider_id": provider.id, "provider": provider.name, "status": "error", "error": str(exc)[:300], "models": []}
        return {"provider_id": provider.id, "provider": provider.name, "status": "ok", "models": models}

    @app.post(f"{prefix}/models/route")
    async def models_route(body: ModelRouteRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "models:read")
        req = RoutingRequirements(
            task_type=body.task_type,
            require_multimodal=body.require_multimodal,
            min_context_window=body.min_context_window,
            require_private_local=body.require_private_local,
            prefer_coding=body.prefer_coding,
            prefer_reasoning=body.prefer_reasoning,
            allow_deterministic_fallback=body.allow_deterministic_fallback,
        )
        if body.invoke:
            return await router.route_and_invoke(db, tenant_id=principal.tenant_id, prompt=body.prompt, system=body.system, requirements=req)
        ranked = router.rank_models(db, tenant_id=principal.tenant_id, req=req)
        return {"candidates": [c.model_dump() for c in ranked]}

    # ---------------- ORCHESTRATOR, DECISION, SIMULATION ----------------
    @app.post(f"{prefix}/orchestrate")
    def run_orchestrate(body: OrchestrateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return orchestrator.orchestrate(
            db,
            principal=principal,
            objective=body.objective,
            max_agents=body.max_agents,
            include_private_local_only=body.include_private_local_only,
        )

    @app.post(f"{prefix}/decisions/analyze")
    def decision_analyze(body: DecisionRequest, principal: Principal = Depends(get_current_principal)) -> dict[str, Any]:
        require_scope(principal, "research:read")
        return decision_engine.analyze(
            question=body.question,
            criteria_weights=body.criteria_weights,
            options=[DecisionOption(**opt) for opt in body.options],
        )

    @app.post(f"{prefix}/simulations/monte-carlo")
    def simulate(body: SimulationRequest, principal: Principal = Depends(get_current_principal)) -> dict[str, Any]:
        require_scope(principal, "research:read")
        return sim_engine.monte_carlo(
            scenario_name=body.scenario_name,
            base_value=body.base_value,
            drift_mean=body.drift_mean,
            volatility=body.volatility,
            steps=body.steps,
            trials=body.trials,
            seed=body.seed,
        )

    # ---------------- MEMORY & KNOWLEDGE GRAPH ----------------
    @app.get(f"{prefix}/memory")
    def memory_search(q: str = "", category: str | None = None, limit: int = 30, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return {"items": memory_engine.search_memories(db, principal=principal, query=q, category=category, limit=limit)}

    @app.post(f"{prefix}/memory", status_code=201)
    def memory_create(body: MemoryCreateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rec = memory_engine.create_memory(
            db,
            principal=principal,
            category=body.category,
            title=body.title,
            content=body.content,
            source=body.source,
            confidence=body.confidence,
            tags=body.tags,
            ttl_hours=body.ttl_hours,
            contradicts_id=body.contradicts_id,
        )
        return memory_engine.serialize(rec)

    @app.put(f"{prefix}/memory/{{memory_id}}")
    def memory_update(memory_id: str, body: MemoryUpdateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rec = memory_engine.update_memory(db, principal=principal, memory_id=memory_id, content=body.content, confidence=body.confidence, reason=body.reason)
        return memory_engine.serialize(rec)

    @app.delete(f"{prefix}/memory/{{memory_id}}")
    def memory_delete(memory_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        memory_engine.delete_memory(db, principal=principal, memory_id=memory_id)
        return {"deleted": True, "id": memory_id}

    @app.get(f"{prefix}/memory/{{memory_id}}/versions")
    def memory_versions(memory_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return {"items": memory_engine.get_versions(db, principal=principal, memory_id=memory_id)}

    @app.get(f"{prefix}/knowledge/graph")
    def kg_subgraph(root_id: str | None = None, max_depth: int = 2, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return kg_engine.subgraph(db, principal=principal, root_entity_id=root_id, max_depth=max_depth)

    @app.post(f"{prefix}/knowledge/entities", status_code=201)
    def kg_upsert_entity(body: KnowledgeEntityRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        ent = kg_engine.upsert_entity(
            db,
            principal=principal,
            entity_type=body.entity_type,
            name=body.name,
            description=body.description,
            properties=body.properties,
            confidence=body.confidence,
            source=body.source,
        )
        return kg_engine.serialize_entity(ent)

    @app.post(f"{prefix}/knowledge/links", status_code=201)
    def kg_link(body: KnowledgeLinkRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return kg_engine.link_entities(
            db,
            principal=principal,
            source_id=body.source_id,
            target_id=body.target_id,
            relation_type=body.relation_type,
            weight=body.weight,
            confidence=body.confidence,
            evidence=body.evidence,
        )

    # ---------------- RESEARCH ----------------
    @app.get(f"{prefix}/research/sources")
    def research_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return {"items": research_engine.list_sources(db, principal=principal)}

    @app.post(f"{prefix}/research/sources", status_code=201)
    def research_add(body: ResearchSourceRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        src = research_engine.add_source(
            db,
            principal=principal,
            title=body.title,
            excerpt=body.excerpt,
            url=body.url,
            source_type=body.source_type,
            epistemic_label=body.epistemic_label,
            citation=body.citation,
        )
        return {
            "id": src.id,
            "title": src.title,
            "credibility_score": src.credibility_score,
            "epistemic_label": src.epistemic_label,
            "citation": src.citation,
        }

    @app.get(f"{prefix}/research/synthesize")
    def research_synthesize(topic: str = "Workspace Evidence Synthesis", principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        sources = research_engine.list_sources(db, principal=principal, limit=50)
        return synth_engine.synthesize(topic=topic, sources=sources)

    # ---------------- MCP FEDERATION ----------------
    @app.get(f"{prefix}/federation/connections")
    def federation_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        rows = list(db.scalars(select(McpConnection).where(McpConnection.tenant_id == principal.tenant_id).order_by(McpConnection.created_at.desc())))
        return {"items": [federation.serialize(c) for c in rows]}

    @app.post(f"{prefix}/federation/connections", status_code=201)
    def federation_create(body: McpConnectionCreateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        conn = federation.register_connection(
            db,
            principal=principal,
            name=body.name,
            transport=body.transport,
            endpoint=body.endpoint,
            auth_type=body.auth_type,
            credential=body.credential,
            timeout_seconds=body.timeout_seconds,
            rate_limit_rpm=body.rate_limit_rpm,
            stdio_args=body.stdio_args,
            stdio_env=body.stdio_env,
        )
        return federation.serialize(conn)

    @app.post(f"{prefix}/federation/connections/{{conn_id}}/health")
    async def federation_health(conn_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return await federation.health_check(db, principal=principal, connection_id=conn_id)

    @app.post(f"{prefix}/federation/connections/{{conn_id}}/discover")
    async def federation_discover(conn_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return await federation.discover_remote_tools(db, principal=principal, connection_id=conn_id)

    @app.post(f"{prefix}/federation/connections/{{conn_id}}/revoke")
    def federation_revoke(conn_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        conn = federation.revoke_connection(db, principal=principal, connection_id=conn_id)
        return federation.serialize(conn)

    # ---------------- WORKFLOWS / COMPOSITION ----------------
    @app.get(f"{prefix}/workflows")
    def workflows_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "workflows:read")
        rows = list(db.scalars(select(Workflow).where(Workflow.tenant_id == principal.tenant_id).order_by(Workflow.created_at.desc())))
        return {
            "items": [
                {
                    "id": w.id,
                    "name": w.name,
                    "description": w.description,
                    "version": w.version,
                    "validation_status": w.validation_status,
                    "graph_json": w.graph_json,
                }
                for w in rows
            ]
        }

    @app.post(f"{prefix}/workflows", status_code=201)
    def workflows_create(body: WorkflowCreateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        wf, validation = composer.create_workflow(db, principal=principal, name=body.name, description=body.description, steps=body.steps)
        return {"id": wf.id, "name": wf.name, "validation": validation}

    @app.post(f"{prefix}/workflows/{{workflow_id}}/request-approval", status_code=201)
    def workflows_request_approval(workflow_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_scope(principal, "workflows:read")
        wf = db.get(Workflow, workflow_id)
        if wf is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")
        require_tenant_match(principal, wf.tenant_id)
        req = ApprovalRequest(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            requested_by=principal.actor_id,
            action_type="workflow_execute",
            target_type="workflow",
            target_id=wf.id,
            risk_level="medium",
            status="pending",
            summary=f"Approve execution of workflow '{wf.name}'.",
            payload={"workflow_id": wf.id},
        )
        db.add(req)
        record_audit(db, tenant_id=principal.tenant_id, actor_id=principal.actor_id, action="workflow.approval_requested", resource_type="workflow", resource_id=wf.id)
        db.flush()
        return {"approval_request_id": req.id, "status": req.status, "workflow_id": wf.id}

    @app.post(f"{prefix}/workflows/{{workflow_id}}/execute")
    def workflows_execute(workflow_id: str, body: WorkflowExecuteRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        ex = composer.execute_workflow(db, principal=principal, workflow_id=workflow_id, input_payload=body.input_payload)
        return {
            "id": ex.id,
            "workflow_id": ex.workflow_id,
            "status": ex.status,
            "step_results": ex.step_results,
            "output": ex.output_payload,
            "error": ex.error_message,
            "duration_ms": ex.duration_ms,
        }

    @app.get(f"{prefix}/workflows/executions")
    def workflows_executions(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rows = list(db.scalars(select(WorkflowExecution).where(WorkflowExecution.tenant_id == principal.tenant_id).order_by(WorkflowExecution.started_at.desc()).limit(50)))
        return {
            "items": [
                {"id": e.id, "workflow_id": e.workflow_id, "status": e.status, "duration_ms": e.duration_ms, "error": e.error_message}
                for e in rows
            ]
        }

    # ---------------- AUTHORIZED REVERSE ENGINEERING ----------------
    @app.post(f"{prefix}/reverse-engineering/openapi")
    def re_openapi(body: ReverseEngOpenApiRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return re_engine.analyze_openapi(db, principal=principal, spec=body.spec, objective=body.objective)

    @app.post(f"{prefix}/reverse-engineering/python")
    def re_python(body: ReverseEngPythonRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return re_engine.analyze_python_interface(db, principal=principal, source_code=body.source_code, objective=body.objective)

    @app.post(f"{prefix}/reverse-engineering/format")
    def re_format(body: ReverseEngFormatRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        return re_engine.identify_file_format(db, principal=principal, header_hex=body.header_hex, objective=body.objective)

    @app.get(f"{prefix}/reverse-engineering/providers")
    def re_providers(principal: Principal = Depends(get_current_principal)) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return {
            "providers": provider_inventory(),
            "proprietary_alternatives": proprietary_binaries_report(include_inventory=False),
            "policy": "Unavailable providers are never marked verified; real-provider compatibility requires installed authorized tools.",
        }

    @app.get(f"{prefix}/reverse-engineering/catalog")
    def re_catalog(
        query: str = "",
        family: str = "",
        provider: str = "",
        artifact_format: str = "",
        page: int = 1,
        page_size: int = 25,
        principal: Principal = Depends(get_current_principal),
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        return search_catalog(
            query=query,
            family=family,
            provider=provider,
            artifact_format=artifact_format,
            page=page,
            page_size=page_size,
            include_provider_status=True,
        )

    # ---------------- SECURITY, APPROVALS, AUDIT ----------------
    @app.get(f"{prefix}/security/posture")
    def security_posture(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        events = list(db.scalars(select(SecurityEvent).where(SecurityEvent.tenant_id == principal.tenant_id).order_by(SecurityEvent.created_at.desc()).limit(50)))
        return {
            "summary": sec_engine.posture_summary(db, principal.tenant_id),
            "events": [
                {
                    "id": e.id,
                    "severity": e.severity,
                    "event_type": e.event_type,
                    "actor_id": e.actor_id,
                    "target": e.target,
                    "blocked": e.blocked,
                    "message": e.message,
                    "created_at": e.created_at.isoformat(),
                }
                for e in events
            ],
        }

    @app.post(f"{prefix}/security/scan")
    def security_scan(body: SecurityScanRequest, principal: Principal = Depends(get_current_principal)) -> dict[str, Any]:
        return sec_engine.scan_payload(text=body.text, python_code=body.python_code)

    @app.post(f"{prefix}/security/emergency-stop")
    def emergency_stop(body: EmergencyStopRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        res = runtime_monitor.trigger_emergency_stop(body.reason) if body.stop else runtime_monitor.clear_emergency_stop()
        record_audit(db, tenant_id=principal.tenant_id, actor_id=principal.actor_id, action="system.emergency_stop", resource_type="runtime", details=res)
        return res

    @app.get(f"{prefix}/approvals")
    def approvals_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rows = list(db.scalars(select(ApprovalRequest).where(ApprovalRequest.tenant_id == principal.tenant_id).order_by(ApprovalRequest.created_at.desc()).limit(100)))
        return {
            "items": [
                {
                    "id": a.id,
                    "action_type": a.action_type,
                    "target_type": a.target_type,
                    "target_id": a.target_id,
                    "risk_level": a.risk_level,
                    "status": a.status,
                    "summary": a.summary,
                    "requested_by": a.requested_by,
                    "decided_by": a.decided_by,
                    "created_at": a.created_at.isoformat(),
                }
                for a in rows
            ]
        }

    @app.post(f"{prefix}/approvals/{{approval_id}}/decide")
    def approvals_decide(approval_id: str, body: ApprovalDecisionRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        req = db.get(ApprovalRequest, approval_id)
        if req is None:
            raise NotFoundError("Approval request not found.")
        require_tenant_match(principal, req.tenant_id)
        if req.status != "pending":
            raise ConflictError(f"Approval request is already '{req.status}' and cannot be decided again.")
        requested_decision = body.decision.lower()
        if requested_decision not in {"approved", "rejected"}:
            raise ValidationFailureError("decision must be 'approved' or 'rejected'.")
        decision = requested_decision
        req.status = decision
        req.decided_by = principal.actor_id
        req.decision_note = body.note
        req.decided_at = utc_now()
        if req.action_type == "promote_tool_global":
            tool = db.get(ToolRegistryRecord, req.target_id)
            if tool is not None:
                structures = RegistryStructureService()
                if decision == "approved":
                    structures.publish_after_approval(db, principal=principal, tool=tool, note=body.note)
                else:
                    structures.reject_after_approval(db, principal=principal, tool=tool, note=body.note)
        record_audit(db, tenant_id=principal.tenant_id, actor_id=principal.actor_id, action=f"approval.{decision}", resource_type="approval_request", resource_id=req.id)
        db.flush()
        return {"id": req.id, "status": req.status}

    @app.get(f"{prefix}/audit")
    def audit_list(limit: int = 100, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        rows = list(db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == principal.tenant_id).order_by(AuditEvent.created_at.desc()).limit(min(limit, 300))))
        return {
            "items": [
                {
                    "id": a.id,
                    "actor_id": a.actor_id,
                    "actor_type": a.actor_type,
                    "action": a.action,
                    "resource_type": a.resource_type,
                    "resource_id": a.resource_id,
                    "outcome": a.outcome,
                    "details": a.details,
                    "correlation_id": a.correlation_id,
                    "created_at": a.created_at.isoformat(),
                }
                for a in rows
            ]
        }

    # ---------------- VERIFICATION, EVALUATIONS, IMPROVEMENTS, ADMIN ----------------
    @app.get(f"{prefix}/evaluations")
    def evaluations_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        runs = list(db.scalars(select(EvaluationRun).where(EvaluationRun.tenant_id == principal.tenant_id).order_by(EvaluationRun.created_at.desc()).limit(50)))
        tests = list(db.scalars(select(ToolTest).where(ToolTest.tenant_id == principal.tenant_id).order_by(ToolTest.created_at.desc()).limit(50)))
        return {
            "runs": [
                {"id": r.id, "target_type": r.target_type, "target_id": r.target_id, "suite_name": r.suite_name, "status": r.status, "score": r.score, "metrics": r.metrics, "created_at": r.created_at.isoformat()}
                for r in runs
            ],
            "tool_tests": [
                {"id": t.id, "tool_id": t.tool_id, "test_suite": t.test_suite, "status": t.status, "passed_count": t.passed_count, "failed_count": t.failed_count, "duration_ms": t.duration_ms}
                for t in tests
            ],
        }

    @app.get(f"{prefix}/improvements")
    def improvements_list(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        rows = list(db.scalars(select(ImprovementProposal).where(ImprovementProposal.tenant_id == principal.tenant_id).order_by(ImprovementProposal.created_at.desc())))
        return {
            "items": [
                {"id": p.id, "category": p.category, "title": p.title, "evidence_summary": p.evidence_summary, "status": p.status, "baseline_metrics": p.baseline_metrics, "candidate_metrics": p.candidate_metrics, "approved_by": p.approved_by}
                for p in rows
            ]
        }

    @app.post(f"{prefix}/improvements", status_code=201)
    def improvements_create(body: ImprovementCreateRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        p = learning.create_proposal(db, principal=principal, category=body.category, title=body.title, evidence_summary=body.evidence_summary, proposed_change=body.proposed_change, baseline_metrics=body.baseline_metrics)
        return {"id": p.id, "status": p.status}

    @app.post(f"{prefix}/improvements/{{proposal_id}}/approve")
    def improvements_approve(proposal_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        p = learning.approve_and_rollout(db, principal=principal, proposal_id=proposal_id)
        return {"id": p.id, "status": p.status}

    @app.post(f"{prefix}/improvements/{{proposal_id}}/rollback")
    def improvements_rollback(proposal_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        p = learning.rollback_proposal(db, principal=principal, proposal_id=proposal_id)
        return {"id": p.id, "status": p.status}

    @app.get(f"{prefix}/admin/users")
    def admin_users(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        users = list(db.scalars(select(User).where(User.tenant_id == principal.tenant_id)))
        return {"items": [{"id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role, "is_active": u.is_active} for u in users]}

    @app.get(f"{prefix}/admin/jobs")
    def admin_jobs(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        rows = list(db.scalars(select(BackgroundJob).where(BackgroundJob.tenant_id == principal.tenant_id).order_by(BackgroundJob.created_at.desc()).limit(50)))
        return {"items": [{"id": j.id, "job_type": j.job_type, "status": j.status, "attempts": j.attempts, "result": j.result, "error": j.error_message} for j in rows]}

    @app.post(f"{prefix}/admin/jobs/backup")
    def admin_trigger_backup(principal: Principal = Depends(get_current_principal)) -> dict[str, Any]:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        job_id = enqueue_job(principal.tenant_id, "database_backup")
        return {"job_id": job_id, "inline_snapshot": recovery.create_backup()}

    # Serve built React + TypeScript dashboard when present.
    dist_dir = Path("dashboard/dist").resolve()
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="dashboard-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"error": "not_found", "message": "API endpoint not found."})
            if full_path in {"docs", "redoc", "openapi.json"} or full_path.startswith("docs/"):
                return JSONResponse(status_code=404, content={"error": "not_found", "message": "API documentation is disabled."})
            root = os.path.realpath(str(dist_dir))
            target = os.path.realpath(os.path.join(root, full_path))
            # The real path must sit under the dist root; a prefix check alone
            # would let a sibling directory through.
            if full_path and os.path.isfile(target) and target.startswith(root + os.sep):
                return FileResponse(target)
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
