"""Shared enumerations, constants, and typed contracts across NEXUS TOOLX."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class AutonomyLevel(StrEnum):
    L0 = "L0"  # Read-only
    L1 = "L1"  # Analysis and recommendations
    L2 = "L2"  # User-approved execution
    L3 = "L3"  # Pre-authorized routine execution
    L4 = "L4"  # Multi-step autonomous workflows
    L5 = "L5"  # Supervised adaptive orchestration

    @property
    def rank(self) -> int:
        return int(self.value[1])


class UserRole(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    DEVELOPER = "developer"
    ANALYST = "analyst"
    MEMBER = "member"
    VIEWER = "viewer"


class RegistryScope(StrEnum):
    PERSONAL = "personal"
    PROJECT = "project"
    GLOBAL = "global"
    TEMPORARY = "temporary"
    QUARANTINE = "quarantine"


class TemporaryRegistryStatus(StrEnum):
    """Status values stored in the Temporary Registry table."""

    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    AI_LIMIT_PAUSED = "AI_LIMIT_PAUSED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TESTING_IN_PROGRESS = "TESTING_IN_PROGRESS"
    VERIFICATION_BLOCKED = "VERIFICATION_BLOCKED"
    READY_FOR_PUBLICATION = "READY_FOR_PUBLICATION"
    SECURITY_FAILED = "SECURITY_FAILED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    REJECTED = "REJECTED"
    APPROVED = "APPROVED"


class TrustStatus(StrEnum):
    UNTRUSTED = "UNTRUSTED"
    ANALYZED = "ANALYZED"
    TESTED = "TESTED"
    VERIFIED = "VERIFIED"
    APPROVED = "APPROVED"
    QUARANTINED = "QUARANTINED"
    REVOKED = "REVOKED"


TRUST_ORDER: dict[TrustStatus, int] = {
    TrustStatus.UNTRUSTED: 0,
    TrustStatus.ANALYZED: 1,
    TrustStatus.TESTED: 2,
    TrustStatus.VERIFIED: 3,
    TrustStatus.APPROVED: 4,
    TrustStatus.QUARANTINED: -1,
    TrustStatus.REVOKED: -2,
}


class ToolSource(StrEnum):
    NATIVE = "native"
    AI_GENERATED = "ai_generated"
    AGENT_GENERATED = "agent_generated"
    IMPORTED = "imported"
    EXTERNAL_MCP = "external_mcp"
    COMPOSED = "composed"
    BENCHMARK_METADATA = "benchmark_metadata"


TOOL_CATEGORIES: tuple[str, ...] = (
    "ai_and_ml",
    "llm_operations",
    "agent_development",
    "software_engineering",
    "github_and_git",
    "web_development",
    "databases",
    "cloud_infrastructure",
    "devops",
    "defensive_cybersecurity",
    "authorized_reverse_engineering",
    "api_integrations",
    "data_science",
    "mathematics",
    "scientific_research",
    "file_processing",
    "image_processing",
    "audio_and_speech",
    "video_processing",
    "business_automation",
    "productivity",
    "iot_and_hardware",
    "robotics",
    "testing_and_qa",
    "custom_ai_tools",
)


class MemoryCategory(StrEnum):
    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    PROJECT = "project"
    AGENT = "agent"
    TOOL = "tool"
    RESEARCH = "research"


class EpistemicLabel(StrEnum):
    FACT = "fact"
    EVIDENCE = "evidence"
    ASSUMPTION = "assumption"
    HYPOTHESIS = "hypothesis"
    OPINION = "opinion"
    CONCLUSION = "conclusion"


class SpecialistRole(StrEnum):
    CHIEF_ORCHESTRATOR = "chief_orchestrator"
    RESEARCH = "research_agent"
    SCIENTIST = "scientist_agent"
    ENGINEERING = "engineering_agent"
    CODING = "coding_agent"
    SECURITY = "security_agent"
    DATA = "data_agent"
    STRATEGY = "strategy_agent"
    CRITIC = "critic_agent"
    VERIFICATION = "verification_agent"
    SIMULATION = "simulation_agent"
    MEMORY = "memory_agent"
    TOOL_ARCHITECT = "tool_architect_agent"


class EngineStatus(StrEnum):
    ACTIVE = "active"
    DEGRADED = "degraded"
    INCOMPLETE = "incomplete"


class Principal(BaseModel):
    """Authenticated actor identity enforced across API, MCP, and engines."""

    actor_id: str
    actor_type: str = "user"  # "user" | "agent" | "system"
    tenant_id: str
    role: UserRole = UserRole.MEMBER
    email: str = ""
    project_id: str | None = None
    scopes: list[str] = Field(default_factory=list)
    autonomy_level: AutonomyLevel = AutonomyLevel.L2
    session_id: str | None = None

    def has_scope(self, scope: str) -> bool:
        # Least-privilege policy: role is NEVER an implicit scope grant. The ADMIN
        # role default is the explicit "*" scope carried in `scopes` (see
        # execution.permissions.rbac.ROLE_DEFAULT_SCOPES); a deliberately restricted
        # admin key or session is bounded by its actual scopes only.
        if "*" in self.scopes:
            return True
        if scope in self.scopes:
            return True
        prefix = scope.split(":", 1)[0]
        return f"{prefix}:*" in self.scopes


class EngineDescriptor(BaseModel):
    """Metadata describing one of the 30 NEXUS TOOLX intelligence engines."""

    engine_number: int
    engine_id: str
    name: str
    layer: str
    status: EngineStatus
    description: str
    module_path: str
    capabilities: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
