"""Engine #22 — External MCP Federation Engine.

Manages external MCP server connections with encrypted credential isolation,
SSRF URL validation, tool discovery via the official MCP v2 SDK client,
health tracking, and revocation.
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

from mcp import ClientSession
from mcp import types as mcp_types
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import (
    ConflictError,
    ExternalProviderError,
    NotFoundError,
    SecurityViolationError,
    ValidationFailureError,
)
from core.types import Principal, RegistryScope, ToolSource, TrustStatus, utc_now
from engines.federation.session_pool import McpSessionPool
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.credentials import encrypt_secret
from execution.permissions.rbac import require_scope, require_tenant_match
from registry.service import ToolRegistryService
from storage.models import McpConnection, ToolRegistryRecord


def validate_federation_endpoint(transport: str, endpoint: str) -> None:
    """Validate transport URLs and block dangerous SSRF targets by default."""
    if transport == "streamable-http":
        parsed = urlparse(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValidationFailureError("External MCP streamable-http endpoint must be a valid http(s) URL.")
        host = parsed.hostname.lower()
        if host in {"169.254.169.254", "metadata.google.internal"}:
            raise SecurityViolationError("Blocked access to cloud metadata endpoint.")
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_link_local or ip.is_multicast:
                raise SecurityViolationError("Blocked link-local or multicast MCP endpoint.")
        except ValueError:
            pass
    elif transport == "stdio":
        # Restrict stdio commands to prevent arbitrary shell chaining.
        if any(ch in endpoint for ch in (";", "|", "&", "`", "$(")):
            raise SecurityViolationError("Shell metacharacters are forbidden in stdio MCP command.")
    else:
        raise ValidationFailureError("transport must be 'streamable-http' or 'stdio'.")


class McpFederationEngine:
    """Unified MCP hub: registers, connects, syncs capabilities, and revokes external MCP servers.

    Transport: streamable-http and stdio (via the in-process session pool with bounded
    reconnect backoff). Capability sync normalizes tools/resources/prompts and detects
    namespace collisions without merging conflicting schemas.
    """

    def __init__(self) -> None:
        self.registry = ToolRegistryService()
        self.pool = McpSessionPool()

    def register_connection(
        self,
        db: Session,
        *,
        principal: Principal,
        name: str,
        transport: str,
        endpoint: str,
        auth_type: str = "none",
        credential: str = "",
        timeout_seconds: float = 20.0,
        rate_limit_rpm: int = 60,
        stdio_args: list[str] | None = None,
        stdio_env: dict[str, str] | None = None,
    ) -> McpConnection:
        require_scope(principal, "federation:write")
        try:
            validate_federation_endpoint(transport, endpoint)
        except SecurityViolationError:
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="high",
                event_type="federation_ssrf_blocked",
                actor_id=principal.actor_id,
                target=endpoint,
                message="Blocked unsafe external MCP endpoint.",
            )
            raise

        existing = db.scalar(
            select(McpConnection).where(
                McpConnection.tenant_id == principal.tenant_id,
                McpConnection.name == name.strip(),
            )
        )
        if existing is not None:
            raise ConflictError(f"MCP connection '{name}' already exists.")

        metadata: dict[str, Any] = {}
        if transport == "stdio":
            metadata["args"] = list(stdio_args or [])
            if stdio_env:
                # Environment overrides may contain secrets (e.g. database URLs, tokens):
                # encrypt every value at rest with Fernet, never store plaintext.
                metadata["env"] = {str(k): encrypt_secret(str(v)) for k, v in stdio_env.items()}
                metadata["env_encrypted"] = True

        conn = McpConnection(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            name=name.strip(),
            transport=transport,
            endpoint=endpoint.strip(),
            auth_type=auth_type,
            credential_ref=encrypt_secret(credential) if credential else None,
            timeout_seconds=max(2.0, min(timeout_seconds, 120.0)),
            rate_limit_rpm=max(1, min(rate_limit_rpm, 600)),
            health_status="registered",
            metadata_json=metadata,
        )
        db.add(conn)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="mcp.connection_create",
            resource_type="mcp_connection",
            resource_id=conn.id,
            details={"name": conn.name, "transport": conn.transport},
        )
        return conn

    async def discover_remote_tools(
        self,
        db: Session,
        *,
        principal: Principal,
        connection_id: str,
    ) -> dict[str, Any]:
        """Connect (stdio or streamable-http) and sync capabilities via the session pool."""
        require_scope(principal, "federation:write")
        conn = db.get(McpConnection, connection_id)
        if conn is None:
            raise NotFoundError(f"MCP connection '{connection_id}' not found.")
        require_tenant_match(principal, conn.tenant_id)
        if conn.is_revoked or not conn.is_enabled:
            raise SecurityViolationError("MCP connection is disabled or revoked.")

        try:
            session = await self.pool.open(conn)
        except ExternalProviderError as exc:
            conn.health_status = "unreachable"
            db.flush()
            raise exc

        try:
            sync = await self._sync_capabilities(session, db, principal=principal, conn=conn)
        finally:
            # On-demand: tear down the session after discovery unless a health check
            # wants to keep it. Reconnects on next call with bounded backoff.
            await self.pool.close(conn.id)

        conn.discovered_tools_count = sync["tools_count"]
        conn.health_status = "healthy"
        conn.last_sync_at = utc_now()
        meta = dict(conn.metadata_json or {})
        meta["last_discovery"] = {
            "tools_count": sync["tools_count"],
            "resources_count": sync["resources_count"],
            "prompts_count": sync["prompts_count"],
            "collisions": len(sync["collisions"]),
            "server_capabilities": sync["server_capabilities"],
            "server_info": sync["server_info"],
        }
        conn.metadata_json = meta
        db.flush()
        return {
            "connection_id": conn.id,
            "name": conn.name,
            "transport": conn.transport,
            **sync,
            "trust_note": "External MCP tools start UNTRUSTED until reviewed/verified.",
        }

    async def _sync_capabilities(
        self,
        session: ClientSession,
        db: Session,
        *,
        principal: Principal,
        conn: McpConnection,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Paged discovery of tools/resources/prompts with collision detection."""
        tools: list[Any] = []
        cursor: str | None = None
        while True:
            params = mcp_types.PaginatedRequestParams(cursor=cursor) if cursor is not None else None
            result = await session.list_tools(params=params)
            tools.extend(list(getattr(result, "tools", []) or []))
            cursor = getattr(result, "next_cursor", None)
            if not cursor:
                break
            if len(tools) >= 5000:  # bound to prevent runaway pagination
                break

        resources = list((await session.list_resources()).resources)
        prompts = list((await session.list_prompts()).prompts)

        # Collision detection: two servers in the same tenant namespace that expose the
        # same tool name with DIFFERENT schemas are flagged, never silently merged.
        collisions: list[dict[str, Any]] = []
        ns = f"mcp.{conn.name}"
        for t in tools:
            existing = db.scalar(
                select(ToolRegistryRecord)
                .where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.registry_scope == RegistryScope.PROJECT.value,
                    ToolRegistryRecord.name == t.name,
                    ToolRegistryRecord.namespace != ns,
                )
                .limit(1)
            )
            if existing is not None and existing.input_schema != (getattr(t, "inputSchema", None) or {}):
                collisions.append({"tool": t.name, "existing_namespace": existing.namespace, "new_namespace": ns})

        imported: list[str] = []
        for t in tools:
            exists = db.scalar(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.registry_scope == RegistryScope.PROJECT.value,
                    ToolRegistryRecord.namespace == ns,
                    ToolRegistryRecord.name == t.name,
                )
            )
            if exists is not None:
                if exists.lifecycle_status == "missing":
                    exists.lifecycle_status = "active"
                continue
            self.registry.register_tool(
                db,
                principal=principal,
                namespace=ns,
                name=t.name,
                description=getattr(t, "description", "") or f"Federated tool from {conn.name}",
                category="api_integrations",
                registry_scope=RegistryScope.PROJECT,
                source=ToolSource.EXTERNAL_MCP,
                input_schema=getattr(t, "inputSchema", None) or {"type": "object", "properties": {}},
                output_schema={"type": "object"},
                origin_ref=f"mcp://{conn.name}/{t.name}",
                trust_status=TrustStatus.UNTRUSTED,  # Must pass review before trusted status.
                source_mcp_server=conn.name,
                original_tool_id=t.name,
                runtime_requirements={"mcp_transport": conn.transport, "mcp_server": conn.name},
            )
            imported.append(t.name)

        # A newer MCP release must not delete or silently hide registered tools.
        # Tools that disappear are marked MISSING for review; their history remains.
        current_names = {t.name for t in tools}
        missing: list[str] = []
        existing_rows = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.namespace == ns,
                    ToolRegistryRecord.source == ToolSource.EXTERNAL_MCP.value,
                )
            )
        )
        for row in existing_rows:
            if row.name not in current_names:
                if row.lifecycle_status != "missing":
                    row.lifecycle_status = "missing"
                    missing.append(row.name)
            elif row.lifecycle_status == "missing":
                row.lifecycle_status = "active"
        if missing:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool.mcp_missing_marked",
                resource_type="mcp_connection",
                resource_id=conn.id,
                details={"server": conn.name, "missing_tools": missing},
            )
        db.flush()

        server_info = getattr(session, "server_info", None)
        capabilities = getattr(session, "server_capabilities", None)
        return {
            "tools_count": len(tools),
            "tools": [t.name for t in tools],
            "resources_count": len(resources),
            "prompts_count": len(prompts),
            "newly_imported": imported,
            "missing_tools": missing,
            "collisions": collisions,
            "server_info": (
                server_info.model_dump() if hasattr(server_info, "model_dump") else server_info
            ),
            "server_capabilities": (
                capabilities.model_dump() if hasattr(capabilities, "model_dump") else capabilities
            ),
        }

    async def health_check(self, db: Session, *, principal: Principal, connection_id: str) -> dict[str, Any]:
        """Connectivity proof via a ping round-trip on a pooled session."""
        require_scope(principal, "tools:read")  # read-side scope shared with the existing federation list endpoint
        conn = db.get(McpConnection, connection_id)
        if conn is None:
            raise NotFoundError(f"MCP connection '{connection_id}' not found.")
        require_tenant_match(principal, conn.tenant_id)
        if conn.is_revoked or not conn.is_enabled:
            raise SecurityViolationError("MCP connection is disabled or revoked.")
        try:
            res = await self.pool.health_check(conn)
        except ExternalProviderError as exc:
            conn.health_status = "unreachable"
            db.flush()
            return {"name": conn.name, "status": "unreachable", "error": str(exc)}
        await self.pool.close(conn.id)
        conn.health_status = "healthy"
        conn.last_sync_at = utc_now()
        db.flush()
        return res

    def list_server_tools(self, db: Session, *, principal: Principal, connection_name: str) -> list[dict[str, Any]]:
        """Read the normalized tool metadata previously synced for one server (no network)."""
        require_scope(principal, "tools:read")  # read-side scope shared with the existing federation list endpoint
        ns = f"mcp.{connection_name}"
        rows = db.scalars(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == principal.tenant_id,
                ToolRegistryRecord.namespace == ns,
            )
        ).all()
        return [
            {
                "full_name": f"{r.namespace}.{r.name}",
                "trust_status": r.trust_status,
                "input_schema": r.input_schema,
                "origin_ref": (r.compatibility or {}).get("origin_ref"),
            }
            for r in rows
        ]

    async def close_all_sessions(self) -> None:
        """Teardown hook for the API lifespan shutdown."""
        await self.pool.close_all()

    def revoke_connection(self, db: Session, *, principal: Principal, connection_id: str) -> McpConnection:
        require_scope(principal, "federation:write")
        conn = db.get(McpConnection, connection_id)
        if conn is None:
            raise NotFoundError(f"MCP connection '{connection_id}' not found.")
        require_tenant_match(principal, conn.tenant_id)
        conn.is_revoked = True
        conn.is_enabled = False
        conn.health_status = "revoked"
        conn.credential_ref = None
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="mcp.connection_revoke",
            resource_type="mcp_connection",
            resource_id=conn.id,
        )
        db.flush()
        return conn

    @staticmethod
    def serialize(conn: McpConnection) -> dict[str, Any]:
        return {
            "id": conn.id,
            "name": conn.name,
            "transport": conn.transport,
            "endpoint": conn.endpoint,
            "auth_type": conn.auth_type,
            "has_credential": bool(conn.credential_ref),
            "health_status": conn.health_status,
            "is_enabled": conn.is_enabled,
            "is_revoked": conn.is_revoked,
            "timeout_seconds": conn.timeout_seconds,
            "rate_limit_rpm": conn.rate_limit_rpm,
            "discovered_tools_count": conn.discovered_tools_count,
            "last_sync_at": conn.last_sync_at.isoformat() if conn.last_sync_at else None,
        }
