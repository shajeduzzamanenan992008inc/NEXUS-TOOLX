"""Engine #13 — Universal Agent Gateway.

Registers external AI clients (ChatGPT, Claude, Gemini, local, custom, enterprise)
with explicit MCP compatibility profiles, scoped API keys, sessions, and monitoring.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError
from core.types import AutonomyLevel, Principal, utc_now
from execution.permissions.audit import record_audit
from execution.permissions.auth import create_api_key
from execution.permissions.rbac import require_scope, require_tenant_match
from storage.models import Agent, AgentCapability, UserSession

PLATFORM_COMPATIBILITY_PROFILES: dict[str, dict[str, Any]] = {
    "chatgpt": {
        "display_name": "ChatGPT (OpenAI MCP / Actions)",
        "preferred_transport": "streamable-http",
        "supports_tools": True,
        "supports_resources": False,
        "supports_list_changed": False,
        "refresh_strategy": "manual_or_poll_refresh",
        "notes": "Verify connector supports OAuth/bearer auth and refresh tools when registry changes.",
    },
    "claude": {
        "display_name": "Claude (Anthropic MCP)",
        "preferred_transport": "stdio",
        "supports_tools": True,
        "supports_resources": True,
        "supports_list_changed": True,
        "refresh_strategy": "notifications_tools_list_changed",
        "notes": "Supports stdio and remote HTTP MCP connectors with dynamic tool updates.",
    },
    "gemini": {
        "display_name": "Gemini (Google MCP / Function Calling)",
        "preferred_transport": "streamable-http",
        "supports_tools": True,
        "supports_resources": True,
        "supports_list_changed": False,
        "refresh_strategy": "reconnect_or_poll_refresh",
        "notes": "Schema definitions must strictly adhere to JSON Schema subset supported by adapter.",
    },
    "local": {
        "display_name": "Local AI Models (Ollama / llama.cpp / vLLM)",
        "preferred_transport": "stdio",
        "supports_tools": True,
        "supports_resources": True,
        "supports_list_changed": True,
        "refresh_strategy": "local_reconnect",
        "notes": "Ideal for private L0-L3 workflows with zero external data egress.",
    },
    "custom": {
        "display_name": "Custom MCP-Compatible Agent",
        "preferred_transport": "streamable-http",
        "supports_tools": True,
        "supports_resources": True,
        "supports_list_changed": True,
        "refresh_strategy": "notifications_or_poll",
        "notes": "Standard MCP v2 protocol integration.",
    },
    "enterprise": {
        "display_name": "Enterprise Agent System",
        "preferred_transport": "streamable-http",
        "supports_tools": True,
        "supports_resources": True,
        "supports_list_changed": True,
        "refresh_strategy": "signed_webhook_or_poll",
        "notes": "Requires strict RBAC scopes, audit correlation IDs, and approved-only tools.",
    },
}


class UniversalAgentGateway:
    """Manages agent identity, platform profiles, capabilities, keys, and sessions."""

    def compatibility_matrix(self) -> dict[str, dict[str, Any]]:
        return PLATFORM_COMPATIBILITY_PROFILES

    def register_agent(
        self,
        db: Session,
        *,
        principal: Principal,
        name: str,
        agent_type: str,
        platform: str = "custom",
        role_summary: str = "",
        autonomy_level: AutonomyLevel = AutonomyLevel.L2,
        scopes: list[str] | None = None,
        capabilities: list[str] | None = None,
        issue_api_key: bool = True,
    ) -> dict[str, Any]:
        require_scope(principal, "agents:register")
        existing = db.scalar(
            select(Agent).where(Agent.tenant_id == principal.tenant_id, Agent.name == name.strip())
        )
        if existing is not None:
            raise ConflictError(f"Agent '{name}' already exists in this tenant.")

        norm_platform = platform.lower() if platform.lower() in PLATFORM_COMPATIBILITY_PROFILES else "custom"
        granted_scopes = scopes or ["tools:read", "tools:execute", "memory:read", "research:read"]
        agent = Agent(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            name=name.strip(),
            agent_type=agent_type.strip(),
            platform=norm_platform,
            role_summary=role_summary,
            autonomy_level=autonomy_level.value,
            scopes=granted_scopes,
            status="active",
            last_seen_at=utc_now(),
            metadata_json={"compatibility": PLATFORM_COMPATIBILITY_PROFILES[norm_platform]},
        )
        db.add(agent)
        db.flush()

        for cap in capabilities or []:
            db.add(
                AgentCapability(
                    tenant_id=principal.tenant_id,
                    agent_id=agent.id,
                    capability=cap,
                    proficiency=0.7,
                    verified=False,
                )
            )

        raw_key: str | None = None
        if issue_api_key:
            raw_key, _ = create_api_key(
                db,
                principal=principal,
                name=f"agent:{agent.name}",
                scopes=granted_scopes,
                agent_id=agent.id,
            )

        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="agent.register",
            resource_type="agent",
            resource_id=agent.id,
            details={"platform": norm_platform, "autonomy": autonomy_level.value},
        )
        db.flush()
        return {
            "agent": self.serialize(agent),
            "api_key": raw_key,
            "api_key_note": "Store this key securely; it will not be shown again." if raw_key else None,
        }

    def start_session(self, db: Session, *, principal: Principal, agent_id: str, transport: str = "mcp") -> UserSession:
        agent = db.get(Agent, agent_id)
        if agent is None:
            raise NotFoundError(f"Agent '{agent_id}' not found.")
        require_tenant_match(principal, agent.tenant_id)
        session = UserSession(
            tenant_id=principal.tenant_id,
            agent_id=agent.id,
            project_id=agent.project_id,
            transport=transport,
            autonomy_level=agent.autonomy_level,
            scopes=list(agent.scopes or []),
        )
        agent.last_seen_at = utc_now()
        db.add(session)
        db.flush()
        return session

    def end_session(self, db: Session, *, principal: Principal, session_id: str) -> UserSession:
        session = db.get(UserSession, session_id)
        if session is None:
            raise NotFoundError(f"Session '{session_id}' not found.")
        require_tenant_match(principal, session.tenant_id)
        session.is_active = False
        session.ended_at = utc_now()
        db.flush()
        return session

    @staticmethod
    def serialize(agent: Agent) -> dict[str, Any]:
        return {
            "id": agent.id,
            "tenant_id": agent.tenant_id,
            "project_id": agent.project_id,
            "name": agent.name,
            "agent_type": agent.agent_type,
            "platform": agent.platform,
            "role_summary": agent.role_summary,
            "autonomy_level": agent.autonomy_level,
            "scopes": agent.scopes or [],
            "status": agent.status,
            "last_seen_at": agent.last_seen_at.isoformat() if agent.last_seen_at else None,
            "compatibility": agent.metadata_json.get("compatibility", {}) if agent.metadata_json else {},
        }
