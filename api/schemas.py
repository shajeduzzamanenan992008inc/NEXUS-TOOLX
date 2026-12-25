"""Pydantic request/response contracts for the NEXUS TOOLX REST API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, EmailStr, Field

from core.types import (
    AutonomyLevel,
    EpistemicLabel,
    MemoryCategory,
    RegistryScope,
    SpecialistRole,
    TrustStatus,
    UserRole,
)


class RegisterRequest(BaseModel):
    tenant_slug: str = Field(default="default", min_length=2, max_length=80)
    email: EmailStr
    display_name: str = Field(default="", max_length=200)
    password: str = Field(min_length=8, max_length=200)
    role: UserRole = UserRole.MEMBER


class LoginRequest(BaseModel):
    tenant_slug: str = Field(default="default", min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    scopes: list[str] | None = None
    agent_id: str | None = None
    expires_days: int | None = Field(default=90, ge=1, le=3650)


class ToolCreateRequest(BaseModel):
    namespace: str = Field(min_length=2, max_length=160)
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=4, max_length=2000)
    category: str
    registry_scope: RegistryScope = RegistryScope.PERSONAL
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    source_code: str | None = None
    smoke_test_input: dict[str, Any] | None = None
    tags: list[str] = Field(default_factory=list)
    license_spdx: str = "MIT"
    force_create: bool = False


class ToolExecuteRequest(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)
    has_approval: bool = False
    timeout_seconds: float | None = Field(default=None, ge=0.5, le=60.0)


class ToolImportRequest(BaseModel):
    manifest: dict[str, Any]
    source_agent_id: str | None = None
    import_format: str = "nexus_json_v1"
    run_smoke_test: bool = True


class ToolVerifyRequest(BaseModel):
    test_cases: list[dict[str, Any]] = Field(min_length=1)
    suite_name: str = "verification_suite"


class ToolLifecycleRequest(BaseModel):
    target_status: TrustStatus
    note: str = ""


class ToolRollbackRequest(BaseModel):
    target_version: str


class AgentRegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    agent_type: str = Field(default="assistant", max_length=64)
    platform: str = "custom"
    role_summary: str = ""
    autonomy_level: AutonomyLevel = AutonomyLevel.L2
    scopes: list[str] | None = None
    capabilities: list[str] = Field(default_factory=list)
    issue_api_key: bool = True


class ModelRouteRequest(BaseModel):
    prompt: str = Field(min_length=1)
    system: str = ""
    task_type: str = "general"
    require_multimodal: bool = False
    min_context_window: int = 2048
    require_private_local: bool = False
    prefer_coding: bool = False
    prefer_reasoning: bool = False
    allow_deterministic_fallback: bool = True
    invoke: bool = False


class MemoryCreateRequest(BaseModel):
    category: MemoryCategory
    title: str = Field(min_length=2, max_length=240)
    content: str = Field(min_length=1)
    source: str = ""
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    tags: list[str] = Field(default_factory=list)
    ttl_hours: int | None = None
    contradicts_id: str | None = None


class MemoryUpdateRequest(BaseModel):
    content: str = Field(min_length=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    reason: str = "correction"


class KnowledgeEntityRequest(BaseModel):
    entity_type: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=240)
    description: str = ""
    properties: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source: str = ""


class KnowledgeLinkRequest(BaseModel):
    source_id: str
    target_id: str
    relation_type: str
    weight: float = 1.0
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    evidence: str = ""


class ResearchSourceRequest(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    excerpt: str = Field(min_length=2)
    url: str = ""
    source_type: str = "technical_doc"
    epistemic_label: EpistemicLabel = EpistemicLabel.EVIDENCE
    citation: str = ""


class OrchestrateRequest(BaseModel):
    objective: str = Field(min_length=4)
    max_agents: int = Field(default=5, ge=2, le=8)
    include_private_local_only: bool = False


class MultiAgentRequest(BaseModel):
    objective: str = Field(min_length=4)
    max_depth: int = Field(default=3, ge=1, le=6)
    max_iterations: int = Field(default=6, ge=1, le=12)
    selected_roles: list[SpecialistRole] = Field(default_factory=list)


class DecisionRequest(BaseModel):
    question: str
    criteria_weights: dict[str, float]
    options: list[dict[str, Any]]


class SimulationRequest(BaseModel):
    scenario_name: str
    base_value: float = 100.0
    drift_mean: float = 0.02
    volatility: float = 0.08
    steps: int = 12
    trials: int = 500
    seed: int = 42


class McpConnectionCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    transport: str
    endpoint: str
    auth_type: str = "none"
    credential: str = ""
    timeout_seconds: float = 20.0
    rate_limit_rpm: int = 60


class WorkflowCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = ""
    steps: list[dict[str, Any]]


class WorkflowExecuteRequest(BaseModel):
    input_payload: dict[str, Any] = Field(default_factory=dict)
    has_approval: bool = False


class ReverseEngOpenApiRequest(BaseModel):
    spec: dict[str, Any]
    objective: str = ""


class ReverseEngPythonRequest(BaseModel):
    source_code: str
    objective: str = ""


class ReverseEngFormatRequest(BaseModel):
    header_hex: str
    objective: str = ""


class SecurityScanRequest(BaseModel):
    text: str = ""
    python_code: str = ""


class ApprovalDecisionRequest(BaseModel):
    decision: str  # "approved" | "rejected"
    note: str = ""


class ImprovementCreateRequest(BaseModel):
    category: str
    title: str
    evidence_summary: str
    proposed_change: dict[str, Any]
    baseline_metrics: dict[str, Any] = Field(default_factory=dict)


class EmergencyStopRequest(BaseModel):
    stop: bool
    reason: str = "operator_action"
