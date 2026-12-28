"""Pydantic request/response contracts for the NEXUS TOOLX REST API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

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
    # Approval is verified server-side from ApprovalRequest rows; no client flag exists.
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


class AgentPipelineRequest(BaseModel):
    objective: str = Field(min_length=4, max_length=4000)
    max_agents: int = Field(default=5, ge=2, le=8)
    allowed_tool_names: list[str] | None = None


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
    stdio_args: list[str] = Field(default_factory=list)
    stdio_env: dict[str, str] = Field(default_factory=dict)


class WorkflowCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = ""
    steps: list[dict[str, Any]]


class WorkflowExecuteRequest(BaseModel):
    input_payload: dict[str, Any] = Field(default_factory=dict)
    # Approval is verified server-side from ApprovalRequest rows; no client flag exists.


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


class RegistrySubmitRequest(BaseModel):
    tool_id: str = Field(min_length=1)
    status: str | None = None
    reason: str = ""
    ai_provider_checkpoint: str | None = None
    checkpoint_data: dict[str, Any] | None = None


class RegistryPauseRequest(BaseModel):
    reason: str = "AI provider limit reached"
    provider_checkpoint: str | None = None
    provider_unavailable: bool = False


class RegistryVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_cases: list[dict[str, Any]] = Field(min_length=1, max_length=50)
    suite_name: str = Field(default="independent_verification", min_length=1, max_length=120)


class RegistryNoteRequest(BaseModel):
    note: str = ""


class RegistryRejectRequest(BaseModel):
    reason: str = "Rejected during review."


class RegistryQuarantineRequest(BaseModel):
    tool_id: str = Field(min_length=1)
    category: str = "failed"
    reason: str = ""


class ImprovementCreateRequest(BaseModel):
    category: str
    title: str
    evidence_summary: str
    proposed_change: dict[str, Any]
    baseline_metrics: dict[str, Any] = Field(default_factory=dict)


class EmergencyStopRequest(BaseModel):
    stop: bool
    reason: str = "operator_action"


class ToolCenterImportRequest(BaseModel):
    manifest: dict[str, Any]
    apply: bool = False
    resolutions: dict[str, Any] = Field(default_factory=dict)
    collection_id: str | None = None


class ToolCenterExportRequest(BaseModel):
    tool_ids: list[str] | None = None
    collection_id: str | None = None
    all_eligible: bool = False
    version: str | None = None
    format: str = "zip"
    include_source: bool = True


class CollectionCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = ""


class CollectionRenameRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None


class CollectionToolsRequest(BaseModel):
    tool_ids: list[str] = Field(min_length=1)


class ConfirmRequest(BaseModel):
    confirm: str = ""


class BackupCreateRequest(BaseModel):
    backup_type: str = "registry"
    collection_id: str | None = None
    tool_id: str | None = None
    version: str | None = None
    name: str = ""


class BackupRestoreRequest(BaseModel):
    confirm: str = ""
    resolutions: dict[str, Any] = Field(default_factory=dict)


class GitHubConnectionCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    repository: str = Field(min_length=3, max_length=240)
    branch: str = "main"
    storage_dir: str = "tools"
    token: str = ""


class GitHubCompareRequest(BaseModel):
    ref: str = ""
    tool_ids: list[str] | None = None
    collection_id: str | None = None


class GitHubPullRequest(BaseModel):
    ref: str = ""
    apply: bool = False
    resolutions: dict[str, Any] = Field(default_factory=dict)
    collection_id: str | None = None


class GitHubPushRequest(BaseModel):
    tool_ids: list[str] | None = None
    collection_id: str | None = None
    all_eligible: bool = False
    include_source: bool = True
    branch: str = ""
    new_branch: str = ""
    create_pr: bool = False
    commit_message: str = ""


class GitHubBranchRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    from_branch: str = ""


class ToolActionRequest(BaseModel):
    reason: str = ""
    note: str = ""


# ---- Mission 27: Autonomous Tool Intelligence ----

class ToolIntelligenceCapabilityRequest(BaseModel):
    capability: str = Field(min_length=2, max_length=200)
    objective: str = Field(default="", max_length=4000)
    category: str | None = None
    min_relevance: float = Field(default=0.15, ge=0.0, le=1.0)


class ToolIntelligenceGenerateRequest(BaseModel):
    capability: str = Field(min_length=2, max_length=200)
    objective: str = Field(default="", max_length=4000)
    category: str = ""
    namespace: str = ""
    tool_name: str = ""
    spec: dict[str, Any] = Field(default_factory=dict)
    test_cases: list[dict[str, Any]] | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    project_id: str | None = None
    run_now: bool = True


class ToolIntelligenceDelegationCreateRequest(BaseModel):
    capability: str = Field(min_length=2, max_length=200)
    objective: str = Field(default="", max_length=4000)
    category: str = "custom_ai_tools"
    task_id: str | None = None
    test_cases: list[dict[str, Any]] | None = None
    namespace: str = ""
    tool_name: str = ""
    canonical_id: str = ""
    version: str = ""
    agent_id: str | None = None
    max_attempts: int = Field(default=3, ge=1, le=10)
    deadline_seconds: int = Field(default=3600, ge=1, le=86400)


class ToolIntelligenceDelegationSubmitRequest(BaseModel):
    protocol: str = ""
    candidate: dict[str, Any] = Field(default_factory=dict)
    reported_tests: list[dict[str, Any]] = Field(default_factory=list)
    response: dict[str, Any] | None = None


class ToolIntelligenceDelegationSimulateRequest(BaseModel):
    candidate_override: dict[str, Any] | None = None


class ToolIntelligenceVerifyRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    candidate: dict[str, Any]
    test_cases: list[dict[str, Any]] | None = None
    suite_name: str = "independent_verification"
    register_tool: bool = Field(default=False, alias="register")
    subject_type: str = "candidate"
    subject_id: str = ""


class ToolIntelligenceHarvestRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source: str = "all"
    connection_name: str | None = None
    path: str | None = None
    manifests: list[dict[str, Any]] | None = None
    register_tool: bool = Field(default=False, alias="register")
    agent_id: str | None = None


class ToolIntelligenceDedupCompareRequest(BaseModel):
    tool_a_id: str = Field(min_length=1)
    tool_b_id: str = Field(min_length=1)
    probe: bool = False
    probe_inputs: list[dict[str, Any]] | None = None
    persist: bool = True


class ToolIntelligenceDedupScanRequest(BaseModel):
    tool_ids: list[str] | None = None
    canonical_id: str | None = None
    probe: bool = False
    probe_inputs: list[dict[str, Any]] | None = None
    persist: bool = True


class ToolIntelligenceBenchmarkRequest(BaseModel):
    canonical_id: str = ""
    tool_ids: list[str] | None = None
    test_cases: list[dict[str, Any]] | None = None
    suite_name: str = "benchmark_suite"
    runs: int | None = Field(default=None, ge=1, le=10)
    weights: str | dict[str, float] | None = None


class ToolIntelligenceStageVersionRequest(BaseModel):
    version: str = Field(min_length=1, max_length=40)
    source_code: str = Field(min_length=1)
    test_cases: list[dict[str, Any]] = Field(default_factory=list)
    changelog: str = ""
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    dependencies: list[dict[str, Any]] | None = None
    permissions: list[dict[str, Any]] | None = None
    source_revision: str = ""
    manifest: dict[str, Any] | None = None


class ToolIntelligenceRecommendRequest(BaseModel):
    canonical_id: str = Field(min_length=1, max_length=320)


class ToolIntelligenceActivateRequest(BaseModel):
    tool_id: str = Field(min_length=1)
    version: str | None = None
    reason: str = ""
    approve_high_risk: bool = False
    benchmark_run_id: str | None = None
    manual_override: bool = False


class ToolIntelligenceRollbackRequest(BaseModel):
    tool_id: str | None = None
    canonical_id: str | None = None
    to_version: str | None = None
    reason: str = ""


class ToolIntelligenceProcessEventsRequest(BaseModel):
    limit: int = Field(default=100, ge=1, le=500)
    ignore_backoff: bool = False
