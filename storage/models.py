"""Normalized SQLAlchemy 2.0 ORM models for all NEXUS TOOLX tables.

Compatible with both PostgreSQL (production) and SQLite (local dev/tests).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.types import utc_now
from storage.database import Base


def _new_id() -> str:
    return str(uuid.uuid4())


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    default_autonomy: Mapped[str] = mapped_column(String(8), default="L2", nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
        Index("ix_users_tenant_role", "tenant_id", "role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_projects_tenant_slug"),
        Index("ix_projects_tenant", "tenant_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    autonomy_level: Mapped[str] = mapped_column(String(8), default="L2", nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_agents_tenant_name"),
        Index("ix_agents_tenant_type", "tenant_id", "agent_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    agent_type: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(64), default="custom", nullable=False)
    role_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    autonomy_level: Mapped[str] = mapped_column(String(8), default="L2", nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class AgentCapability(Base):
    __tablename__ = "agent_capabilities"
    __table_args__ = (UniqueConstraint("agent_id", "capability", name="uq_agent_capability"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    capability: Mapped[str] = mapped_column(String(128), nullable=False)
    proficiency: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    constraints: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ApiKey(Base):
    __tablename__ = "api_keys"
    __table_args__ = (Index("ix_api_keys_tenant", "tenant_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class UserSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (Index("ix_sessions_tenant_active", "tenant_id", "is_active"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    transport: Mapped[str] = mapped_column(String(32), default="http", nullable=False)
    autonomy_level: Mapped[str] = mapped_column(String(8), default="L2", nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelProvider(Base):
    __tablename__ = "model_providers"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_model_providers_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    api_key_env: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_local: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    privacy_tier: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    health_status: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    timeout_seconds: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class ModelProfile(Base):
    __tablename__ = "model_profiles"
    __table_args__ = (UniqueConstraint("provider_id", "model_id", name="uq_model_profile"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("model_providers.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    task_strengths: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    reasoning_score: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    coding_score: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    multimodal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, default=8192, nullable=False)
    latency_ms_estimate: Mapped[float] = mapped_column(Float, default=1000.0, nullable=False)
    cost_per_1k_input: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cost_per_1k_output: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reliability_score: Mapped[float] = mapped_column(Float, default=0.9, nullable=False)
    verified_capabilities: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class ToolRegistryRecord(Base):
    __tablename__ = "tool_registry"
    __table_args__ = (
        UniqueConstraint("tenant_id", "registry_scope", "namespace", "name", name="uq_tool_registry_ns_name"),
        Index("ix_tool_registry_scope_cat", "tenant_id", "registry_scope", "category"),
        Index("ix_tool_registry_trust", "trust_status", "is_revoked"),
        Index("ix_tool_registry_dedup", "dedup_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    registry_scope: Mapped[str] = mapped_column(String(24), default="personal", nullable=False)
    namespace: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="native", nullable=False)
    creator: Mapped[str] = mapped_column(String(160), default="system", nullable=False)
    version: Mapped[str] = mapped_column(String(48), default="1.0.0", nullable=False)
    trust_status: Mapped[str] = mapped_column(String(24), default="UNTRUSTED", nullable=False)
    security_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    test_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_benchmark: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    compatibility: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    usage_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    dedup_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    # Permanent portable identity and provenance. The UUID primary key never changes.
    canonical_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    source_repository: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_mcp_server: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    original_tool_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    runtime_requirements: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    execution_status: Mapped[str] = mapped_column(String(32), default="enabled", nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)
    deprecated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class ToolVersion(Base):
    __tablename__ = "tool_versions"
    __table_args__ = (UniqueConstraint("tool_id", "version", name="uq_tool_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[str] = mapped_column(String(48), nullable=False)
    changelog: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    code_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    source_revision: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    dependencies: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    compatibility: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    integrity_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolDependency(Base):
    __tablename__ = "tool_dependencies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    package_name: Mapped[str] = mapped_column(String(160), nullable=False)
    version_spec: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    dep_type: Mapped[str] = mapped_column(String(32), default="runtime", nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolPermission(Base):
    __tablename__ = "tool_permissions"
    __table_args__ = (UniqueConstraint("tool_id", "permission", name="uq_tool_permission"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    permission: Mapped[str] = mapped_column(String(128), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(24), default="low", nullable=False)
    required_autonomy: Mapped[str] = mapped_column(String(8), default="L2", nullable=False)
    justification: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolProvenance(Base):
    __tablename__ = "tool_provenance"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    origin_type: Mapped[str] = mapped_column(String(64), nullable=False)
    origin_ref: Mapped[str] = mapped_column(Text, default="", nullable=False)
    license_spdx: Mapped[str] = mapped_column(String(80), default="UNLICENSED", nullable=False)
    author_identity: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolTest(Base):
    __tablename__ = "tool_tests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[str] = mapped_column(String(48), nullable=False)
    test_suite: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    passed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolExecution(Base):
    __tablename__ = "tool_executions"
    __table_args__ = (Index("ix_tool_executions_tenant_tool", "tenant_id", "tool_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    input_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    sandbox_mode: Mapped[str] = mapped_column(String(32), default="native", nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ToolImport(Base):
    __tablename__ = "tool_imports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    source_agent_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    import_format: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class ToolCollection(Base):
    __tablename__ = "tool_collections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_tool_collection_tenant_name"),
        Index("ix_tool_collections_tenant", "tenant_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    filter_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class ToolCollectionMember(Base):
    __tablename__ = "tool_collection_members"
    __table_args__ = (UniqueConstraint("collection_id", "tool_id", name="uq_tool_collection_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    collection_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_collections.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    added_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolOperation(Base):
    __tablename__ = "tool_operations"
    __table_args__ = (Index("ix_tool_operations_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="running", nullable=False)
    source: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancellable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ToolBackup(Base):
    __tablename__ = "tool_backups"
    __table_args__ = (Index("ix_tool_backups_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    backup_type: Mapped[str] = mapped_column(String(24), default="registry", nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tool_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class GitHubConnection(Base):
    __tablename__ = "github_connections"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_github_connection_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    repository: Mapped[str] = mapped_column(String(240), nullable=False)
    branch: Mapped[str] = mapped_column(String(160), default="main", nullable=False)
    storage_dir: Mapped[str] = mapped_column(String(160), default="tools", nullable=False)
    credential_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class McpConnection(Base):
    __tablename__ = "mcp_connections"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_mcp_conn_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    transport: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    auth_type: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    credential_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    health_status: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    timeout_seconds: Mapped[float] = mapped_column(Float, default=20.0, nullable=False)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    discovered_tools_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class Workflow(Base):
    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_workflows_tenant_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    version: Mapped[str] = mapped_column(String(48), default="1.0.0", nullable=False)
    graph_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    input_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    step_results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    output_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MemoryRecord(Base):
    __tablename__ = "memory_records"
    __table_args__ = (Index("ix_memory_tenant_cat", "tenant_id", "category", "is_deleted"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, default="", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.7, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    embedding_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    contradicts_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class MemoryVersion(Base):
    __tablename__ = "memory_versions"
    __table_args__ = (UniqueConstraint("memory_id", "version", name="uq_memory_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    memory_id: Mapped[str] = mapped_column(String(36), ForeignKey("memory_records.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    changed_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class KnowledgeEntity(Base):
    __tablename__ = "knowledge_entities"
    __table_args__ = (UniqueConstraint("tenant_id", "entity_type", "name", name="uq_kg_entity"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    source: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class KnowledgeRelationship(Base):
    __tablename__ = "knowledge_relationships"
    __table_args__ = (Index("ix_kg_rel_tenant", "tenant_id", "relation_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    source_id: Mapped[str] = mapped_column(String(36), ForeignKey("knowledge_entities.id", ondelete="CASCADE"), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), ForeignKey("knowledge_entities.id", ondelete="CASCADE"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(80), nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ResearchSource(Base):
    __tablename__ = "research_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), default="document", nullable=False)
    credibility_score: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    epistemic_label: Mapped[str] = mapped_column(String(24), default="hypothesis", nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    citation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = (Index("ix_approvals_tenant_status", "tenant_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(160), nullable=False)
    action_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutonomousMission(Base):
    """Persistent autonomous engineering/tool mission with resumable checkpoints."""

    __tablename__ = "autonomous_missions"
    __table_args__ = (
        Index("ix_autonomous_missions_tenant_type", "tenant_id", "mission_type"),
        Index("ix_autonomous_missions_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    mission_type: Mapped[str] = mapped_column(String(64), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    total_tasks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_tasks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_tasks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blocked_tasks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_parallel: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    cancellation_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutonomousMissionTask(Base):
    """Per-tool specialist task with explicit classification and evidence."""

    __tablename__ = "autonomous_mission_tasks"
    __table_args__ = (
        UniqueConstraint("mission_id", "canonical_id", name="uq_autonomous_task_mission_canonical"),
        Index("ix_autonomous_tasks_tenant_status", "tenant_id", "status"),
        Index("ix_autonomous_tasks_mission", "mission_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    mission_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("autonomous_missions.id", ondelete="CASCADE"), nullable=False
    )
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    canonical_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    original_tool_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    task_kind: Mapped[str] = mapped_column(String(64), default="rea_tool_recovery", nullable=False)
    specialist_role: Mapped[str] = mapped_column(String(64), default="chief_intelligence", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    classification: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    provider_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExternalAgentAuthorization(Base):
    """Explicit same-agent consent binding an external agent to MCP servers."""

    __tablename__ = "external_agent_authorizations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "agent_id", "connection_id", name="uq_external_agent_auth"),
        Index("ix_external_agent_auth_tenant_agent", "tenant_id", "agent_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    connection_id: Mapped[str] = mapped_column(String(36), ForeignKey("mcp_connections.id", ondelete="CASCADE"), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    consent_reference: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class ExternalImportRequest(Base):
    """ALL ALLOW / ASK decision record for external agent tool import."""

    __tablename__ = "external_import_requests"
    __table_args__ = (
        Index("ix_external_import_tenant_status", "tenant_id", "status"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_external_import_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), default="agent", nullable=False)
    source_identity: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    policy_mode: Mapped[str] = mapped_column(String(24), default="ask", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_user_approval", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    tool_identity: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    candidate: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    verification_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), default="user", nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), default="success", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (Index("ix_security_tenant_sev", "tenant_id", "severity"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    target: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    blocked: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    job_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UsageMetric(Base):
    __tablename__ = "usage_metrics"
    __table_args__ = (Index("ix_usage_tenant_metric", "tenant_id", "metric_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(120), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="count", nullable=False)
    dimensions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ImprovementProposal(Base):
    __tablename__ = "improvement_proposals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    evidence_summary: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_change: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    baseline_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    candidate_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="proposed", nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    target_type: Mapped[str] = mapped_column(String(48), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    suite_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    comparison: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# ---------------------------------------------------------------------------
# Mission 27 — Autonomous Tool Intelligence records (extend the existing
# registry; never a parallel tool registry).
# ---------------------------------------------------------------------------


class GenerationTask(Base):
    __tablename__ = "tool_generation_tasks"
    __table_args__ = (Index("ix_tool_gen_tasks_tenant_status", "tenant_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    capability: Mapped[str] = mapped_column(String(200), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="custom_ai_tools", nullable=False)
    namespace: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    tool_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="requested", nullable=False)
    attempts_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    delegation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    result_tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class GenerationAttempt(Base):
    __tablename__ = "tool_generation_attempts"
    __table_args__ = (Index("ix_tool_gen_attempts_task", "task_id", "attempt_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_generation_tasks.id", ondelete="CASCADE"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    strategy: Mapped[str] = mapped_column(String(64), default="spec_template", nullable=False)
    prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    decisions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    source_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    code_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    test_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    unit_tests: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    validation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    failure_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AgentDelegation(Base):
    __tablename__ = "agent_delegations"
    __table_args__ = (Index("ix_agent_delegations_tenant_status", "tenant_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    task_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_generation_tasks.id", ondelete="SET NULL"), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    protocol: Mapped[str] = mapped_column(String(64), default="NEXUS_TOOL_DELEGATION_V1", nullable=False)
    capability: Mapped[str] = mapped_column(String(200), nullable=False)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    response_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    submission_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    verification_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    result_tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class VerificationRun(Base):
    __tablename__ = "tool_verification_runs"
    __table_args__ = (Index("ix_tool_verif_tenant_status", "tenant_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    delegation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="running", nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    eligible_for_registration: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(24), default="low", nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stages: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    security_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    latency: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    candidate_manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    source_code_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SecurityFinding(Base):
    __tablename__ = "tool_security_findings"
    __table_args__ = (Index("ix_tool_sec_find_tenant", "tenant_id", "severity"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    verification_run_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_verification_runs.id", ondelete="SET NULL"), nullable=True)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    rule: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    blocking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BenchmarkRun(Base):
    __tablename__ = "tool_benchmark_runs"
    __table_args__ = (Index("ix_tool_bench_tenant_canonical", "tenant_id", "canonical_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    canonical_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    suite_name: Mapped[str] = mapped_column(String(120), default="benchmark_suite", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="running", nullable=False)
    test_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    runs: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict, nullable=False)
    tool_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    winner_tool_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    recommendation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TemporaryRegistry(Base):
    """Temporary Registry for tools preserved during AI credit exhaustion.

    When AI Provider credits, quota, rate limits, or required capacity are exhausted before
    mandatory verification is complete, the submission must be preserved in TEMPORARY REGISTRY.
    Do not lose the tool. Do not skip required tests. Do not publish an unverified tool.

    Statuses:
    - PENDING_VERIFICATION
    - AI_LIMIT_PAUSED
    - PROVIDER_UNAVAILABLE
    - TESTING_IN_PROGRESS
    - VERIFICATION_BLOCKED
    - SECURITY_FAILED
    - VERIFICATION_FAILED
    - READY_FOR_PUBLICATION
    - APPROVED
    - REJECTED
    """
    __tablename__ = "temporary_registry"
    __table_args__ = (Index("ix_temp_reg_tenant_status", "tenant_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(40), nullable=False)  # "tool" | "generation_task"
    subject_id: Mapped[str] = mapped_column(String(36), nullable=False)  # tool_id or task_id
    status: Mapped[str] = mapped_column(String(32), default="PENDING_VERIFICATION", nullable=False)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(24), default="low", nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stages_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stages_total: Mapped[int] = mapped_column(Integer, default=22, nullable=False)  # 22 mandatory checks
    checkpoint_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_provider_checkpoint: Mapped[str | None] = mapped_column(String(120), nullable=True)  # provider/version at pause
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class BenchmarkMeasurement(Base):
    __tablename__ = "tool_benchmark_measurements"
    __table_args__ = (Index("ix_tool_bench_meas_run", "benchmark_run_id", "tool_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    benchmark_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_benchmark_runs.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), nullable=False)
    version: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    metric: Mapped[str] = mapped_column(String(80), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DuplicateRelationship(Base):
    __tablename__ = "tool_duplicate_relationships"
    __table_args__ = (Index("ix_tool_dup_tenant", "tenant_id", "classification"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_a_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    tool_b_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    classification: Mapped[str] = mapped_column(String(48), nullable=False)
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    thresholds: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SelectionDecision(Base):
    __tablename__ = "tool_selection_decisions"
    __table_args__ = (Index("ix_tool_selection_tenant", "tenant_id", "canonical_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    canonical_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    benchmark_run_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_benchmark_runs.id", ondelete="SET NULL"), nullable=True)
    outcome: Mapped[str] = mapped_column(String(48), nullable=False)
    selected_tool_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    selected_version: Mapped[str | None] = mapped_column(String(48), nullable=True)
    previous_tool_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    previous_version: Mapped[str | None] = mapped_column(String(48), nullable=True)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    decided_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ActivationHistory(Base):
    __tablename__ = "tool_activation_history"
    __table_args__ = (Index("ix_tool_activation_tenant_tool", "tenant_id", "tool_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    canonical_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    version: Mapped[str] = mapped_column(String(48), nullable=False)
    action: Mapped[str] = mapped_column(String(24), default="activate", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    previous_tool_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    previous_version: Mapped[str | None] = mapped_column(String(48), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    active_sessions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    activated_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class RollbackHistory(Base):
    __tablename__ = "tool_rollback_history"
    __table_args__ = (Index("ix_tool_rollback_tenant_tool", "tenant_id", "tool_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    from_version: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    to_version: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    restored_tool_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    rolled_back_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ToolLifecycleEvent(Base):
    __tablename__ = "tool_lifecycle_events"
    __table_args__ = (Index("ix_tool_lifecycle_tenant_tool", "tenant_id", "tool_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    from_state: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    to_state: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class HarvestEvent(Base):
    __tablename__ = "tool_harvest_events"
    __table_args__ = (Index("ix_tool_harvest_tenant_tool", "tenant_id", "tool_id"), Index("ix_tool_harvest_tenant_source", "tenant_id", "source_type"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_identity: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    canonical_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    original_tool_id: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    publisher: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    owner: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    license_spdx: Mapped[str] = mapped_column(String(80), default="UNLICENSED", nullable=False)
    source_code_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_code_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    redistribution_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    remote_only: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    capture_policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    capture_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)


class PlatformEvent(Base):
    __tablename__ = "platform_events"
    __table_args__ = (
        Index("ix_platform_events_tenant_status", "tenant_id", "status"),
        Index("ix_platform_events_type", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Mission 30 - Staged ingestion, registry transition ledger, remediation,
# quarantine collaboration, hybrid AI provider governance, and verified
# self-learning. All tables are additive to the existing registry/schema.
# ---------------------------------------------------------------------------


class Mission30IngestionJob(Base):
    """Durable staged-import queue record. Stores payload; never executes it."""

    __tablename__ = "mission30_ingestion_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_m30_ingest_idempotency"),
        Index("ix_m30_ingest_tenant_status", "tenant_id", "status"),
        Index("ix_m30_ingest_queue", "status", "available_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="imported", nullable=False)
    source_identity: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    candidate: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    candidate_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    test_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    stage: Mapped[str] = mapped_column(String(48), default="queued", nullable=False)
    stages_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stages_total: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="SET NULL"), nullable=True)
    submission_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verification_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    benchmark_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Mission30RegistryTransition(Base):
    """Append-only backend registry/state transition ledger."""

    __tablename__ = "mission30_registry_transitions"
    __table_args__ = (Index("ix_m30_transition_tenant_tool", "tenant_id", "tool_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("mission30_ingestion_jobs.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    from_scope: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    to_scope: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    from_status: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    to_status: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    actor_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Mission30RemediationCase(Base):
    """Offline-first remediation work item for a Temporary Registry submission."""

    __tablename__ = "mission30_remediation_cases"
    __table_args__ = (
        Index("ix_m30_remediation_tenant_status", "tenant_id", "status"),
        Index("ix_m30_remediation_tool", "tenant_id", "tool_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    submission_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    registry_scope: Mapped[str] = mapped_column(String(24), default="temporary", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    strategy: Mapped[str] = mapped_column(String(24), default="offline_first", nullable=False)
    issue_code: Mapped[str] = mapped_column(String(64), default="unknown", nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    diagnosis: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    proposed_patch: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source_hash_before: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    source_hash_after: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    applied_version: Mapped[str | None] = mapped_column(String(48), nullable=True)
    author_id: Mapped[str] = mapped_column(String(160), default="mission30.offline_remediator", nullable=False)
    author_type: Mapped[str] = mapped_column(String(24), default="system", nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    verification_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Mission30QuarantineCollaboration(Base):
    """Collaborative remediation/re-verification case for a quarantined tool."""

    __tablename__ = "mission30_quarantine_collaborations"
    __table_args__ = (
        Index("ix_m30_quarantine_collab_tenant_status", "tenant_id", "status"),
        Index("ix_m30_quarantine_collab_tool", "tenant_id", "tool_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(36), ForeignKey("tool_registry.id", ondelete="CASCADE"), nullable=False)
    submission_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    severity: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    proposed_source_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_version: Mapped[str | None] = mapped_column(String(48), nullable=True)
    proposed_manifest: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    proposed_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    proposed_by_type: Mapped[str] = mapped_column(String(24), default="user", nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    approval_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    test_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    verification_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Mission30QuarantineMessage(Base):
    __tablename__ = "mission30_quarantine_messages"
    __table_args__ = (Index("ix_m30_quarantine_msg_collab", "collaboration_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    collaboration_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mission30_quarantine_collaborations.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    author_type: Mapped[str] = mapped_column(String(24), default="user", nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Mission30ProviderPolicy(Base):
    __tablename__ = "mission30_provider_policies"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_m30_provider_policy_tenant"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="offline_first", nullable=False)
    allow_external_providers: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_local_providers: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_deterministic_fallback: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_probed_healthy: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_cost_per_task_usd: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    daily_budget_usd: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    monthly_budget_usd: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    max_tokens_per_task: Mapped[int] = mapped_column(Integer, default=4000, nullable=False)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    preferred_provider_order: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    blocked_providers: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class Mission30ProviderUsage(Base):
    __tablename__ = "mission30_provider_usage"
    __table_args__ = (
        Index("ix_m30_provider_usage_tenant_created", "tenant_id", "created_at"),
        Index("ix_m30_provider_usage_provider_created", "tenant_id", "provider_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    provider_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provider_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    provider_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    model_id: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    route_mode: Mapped[str] = mapped_column(String(24), default="offline", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="routed", nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actual_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Mission30LearningVersion(Base):
    """Versioned, evaluated, independently approved self-learning policy record."""

    __tablename__ = "mission30_learning_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "version_number", name="uq_m30_learning_version_number"),
        Index("ix_m30_learning_tenant_category", "tenant_id", "category", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    proposal_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    change_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evaluation_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    baseline_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    candidate_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    author_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    author_type: Mapped[str] = mapped_column(String(24), default="user", nullable=False)
    evaluator_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    evaluation_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    activated_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    activation_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rollback_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Mission30LearningEvaluation(Base):
    __tablename__ = "mission30_learning_evaluations"
    __table_args__ = (Index("ix_m30_learning_eval_version", "version_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mission30_learning_versions.id", ondelete="CASCADE"), nullable=False
    )
    suite_name: Mapped[str] = mapped_column(String(120), default="learning_policy_evaluation", nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    baseline_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    improvement: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    evaluator_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
