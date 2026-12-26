"""Tool harvesting from MCP, agent and project sources with provenance.

Harvesting never equals trust:
- harvested metadata is recorded with full provenance and policy decisions;
- secrets/credentials are never captured (secrets are rejected and redacted);
- restricted/proprietary source code is never copied;
- harvesting never executes code and never auto-enables a tool;
- registry registration (when explicitly requested) is always UNTRUSTED.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import Principal, RegistryScope, ToolSource, TrustStatus, utc_now
from engines.tool_intelligence.common import canonical_capability, iso, sha256_text
from engines.tool_intelligence.events import event_bus
from engines.tool_storage.common import (
    SOURCE_RESTRICTED_LICENSES,
    contains_secret,
    redact_secrets,
    source_redistributable,
)
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from registry.service import ToolRegistryService
from storage.models import (
    AgentDelegation,
    HarvestEvent,
    McpConnection,
    ToolProvenance,
    ToolRegistryRecord,
    ToolVersion,
)

_MAX_PROJECT_FILES = 200
_MAX_PROJECT_FILE_BYTES = 2 * 1024 * 1024
_SKIP_DIR_NAMES = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", ".next", ".cache"}


def _safe_license(value: Any) -> str:
    raw = str(value or "UNLICENSED").strip().upper()[:80]
    if not raw or not all(ch.isalnum() or ch in ".+-" for ch in raw):
        return "UNLICENSED"
    return raw


_POLICY_FLAG_KEYS = frozenset({"secrets_captured", "secret_policy"})


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value)[:4000]
    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered not in _POLICY_FLAG_KEYS and any(
                token in lowered
                for token in ("secret", "password", "token", "credential", "api_key", "apikey", "authorization", "cookie", "private_key")
            ):
                continue
            clean[str(key)[:120]] = _scrub(item)
        return clean
    if isinstance(value, list):
        return [_scrub(item) for item in value[:100]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_secrets(str(value))[:1000]


def serialize_harvest_event(event: HarvestEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "tenant_id": event.tenant_id,
        "source_type": event.source_type,
        "source_identity": event.source_identity,
        "tool_id": event.tool_id,
        "canonical_id": event.canonical_id,
        "original_tool_id": event.original_tool_id,
        "publisher": event.publisher,
        "owner": event.owner,
        "license_spdx": event.license_spdx,
        "source_code_available": event.source_code_available,
        "source_code_sha256": event.source_code_sha256,
        "redistribution_allowed": event.redistribution_allowed,
        "remote_only": event.remote_only,
        "capture_policy": event.capture_policy or {},
        "metadata": event.metadata_json or {},
        "provenance": event.provenance_json or {},
        "capture_timestamp": iso(event.capture_timestamp),
        "created_by": event.created_by,
    }


class ToolHarvester:
    def __init__(self) -> None:
        self.registry = ToolRegistryService()

    @staticmethod
    def _active_version(db: Session, tool_id: str) -> ToolVersion | None:
        version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool_id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        if version is None:
            version = db.scalar(
                select(ToolVersion).where(ToolVersion.tool_id == tool_id).order_by(ToolVersion.created_at.desc()).limit(1)
            )
        return version

    @staticmethod
    def _provenance(db: Session, tool_id: str) -> ToolProvenance | None:
        return db.scalar(
            select(ToolProvenance).where(ToolProvenance.tool_id == tool_id).order_by(ToolProvenance.created_at.desc()).limit(1)
        )

    def _record_event(
        self,
        db: Session,
        *,
        principal: Principal,
        source_type: str,
        source_identity: str,
        tool_id: str | None = None,
        canonical_id: str = "",
        original_tool_id: str = "",
        publisher: str = "",
        owner: str = "",
        license_spdx: str = "UNLICENSED",
        source_code_available: bool = False,
        source_code_sha256: str = "",
        redistribution_allowed: bool = False,
        remote_only: bool = True,
        capture_policy: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        provenance: dict[str, Any] | None = None,
        commit: bool = True,
    ) -> HarvestEvent:
        event = HarvestEvent(
            tenant_id=principal.tenant_id,
            source_type=source_type,
            source_identity=redact_secrets(str(source_identity))[:240],
            tool_id=tool_id,
            canonical_id=str(canonical_id)[:320],
            original_tool_id=str(original_tool_id)[:320],
            publisher=redact_secrets(str(publisher))[:240],
            owner=redact_secrets(str(owner))[:240],
            license_spdx=_safe_license(license_spdx),
            source_code_available=bool(source_code_available),
            source_code_sha256=str(source_code_sha256)[:64],
            redistribution_allowed=bool(redistribution_allowed),
            remote_only=bool(remote_only),
            capture_policy=_scrub(capture_policy or {}),
            metadata_json=_scrub(metadata or {}),
            provenance_json=_scrub(provenance or {}),
            capture_timestamp=utc_now(),
            created_by=principal.actor_id,
        )
        db.add(event)
        db.flush()
        return event

    # --------------------------------------------------------------------- MCP
    def harvest_mcp(
        self,
        db: Session,
        *,
        principal: Principal,
        connection_name: str | None = None,
        register: bool = False,  # kept for API symmetry; MCP rows are already registry-backed
    ) -> list[HarvestEvent]:
        require_scope(principal, "tools:create")
        stmt = select(McpConnection).where(
            McpConnection.tenant_id == principal.tenant_id,
            McpConnection.is_revoked.is_(False),
        )
        if connection_name:
            stmt = stmt.where(McpConnection.name == connection_name)
        connections = list(db.scalars(stmt))
        if connection_name and not connections:
            raise NotFoundError(f"MCP connection '{connection_name}' not found.")
        events: list[HarvestEvent] = []
        settings = get_settings()
        for connection in connections:
            namespace = f"mcp.{connection.name}"
            tools = list(
                db.scalars(
                    select(ToolRegistryRecord)
                    .where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.namespace == namespace,
                        ToolRegistryRecord.is_benchmark.is_(False),
                    )
                    .order_by(ToolRegistryRecord.name.asc())
                )
            )
            for tool in tools:
                version = self._active_version(db, tool.id)
                provenance = self._provenance(db, tool.id)
                license_spdx = _safe_license(
                    (provenance.license_spdx if provenance else None) or (version.manifest or {}).get("license_spdx")
                )
                source_code = version.source_code if version else None
                allow_copy = bool(settings.tool_harvest_allow_external_source_copy) and source_redistributable(license_spdx)
                event = self._record_event(
                    db,
                    principal=principal,
                    source_type="mcp",
                    source_identity=f"mcp:{connection.name}",
                    tool_id=tool.id,
                    canonical_id=tool.canonical_id or f"{tool.namespace}.{tool.name}",
                    original_tool_id=tool.original_tool_id or tool.name,
                    publisher=connection.name,
                    owner=tool.creator or connection.name,
                    license_spdx=license_spdx,
                    source_code_available=bool(source_code),
                    source_code_sha256=sha256_text(source_code) if source_code else "",
                    # External MCP tools stay remote-only unless an explicit copy policy allows it.
                    redistribution_allowed=bool(allow_copy and source_redistributable(license_spdx)),
                    remote_only=not allow_copy,
                    capture_policy={
                        "source_kind": "mcp",
                        "metadata_only": True,
                        "copy_source": False,
                        "execute": False,
                        "auto_register": False,
                        "auto_activate": False,
                        "secrets_captured": False,
                        "external_source_copy_allowed": bool(settings.tool_harvest_allow_external_source_copy),
                        "license_source_export_allowed": source_redistributable(license_spdx),
                        "note": "Harvest records provenance only; MCP tool execution continues through the federation gateway.",
                    },
                    metadata={
                        "namespace": tool.namespace,
                        "name": tool.name,
                        "description": tool.description,
                        "category": tool.category,
                        "version": tool.version,
                        "trust_status": tool.trust_status,
                        "execution_status": tool.execution_status,
                        "lifecycle_status": tool.lifecycle_status,
                        "input_schema": tool.input_schema or {},
                        "tags": list(tool.tags or [])[:30],
                    },
                    provenance={
                        "origin_type": "external_mcp",
                        "origin_ref": (provenance.origin_ref if provenance else "") or (tool.compatibility or {}).get("origin_ref", ""),
                        "source_mcp_server": tool.source_mcp_server or connection.name,
                        "source_repository": tool.source_repository or "",
                        "captured_source_code": False,
                        "redacted": True,
                    },
                )
                events.append(event)
        if events:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.harvest_mcp",
                resource_type="tenant",
                resource_id=principal.tenant_id,
                details={"events": len(events), "connection_name": connection_name or "*"},
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="harvest.mcp.completed",
                aggregate_type="tenant",
                aggregate_id=principal.tenant_id,
                payload={"events": len(events), "event_ids": [e.id for e in events[:50]]},
            )
            db.flush()
        return events

    # ------------------------------------------------------------------ project
    def _iter_project_manifests(self, path_value: str) -> list[tuple[str, Any]]:
        if not path_value or not str(path_value).strip():
            raise ValidationFailureError("path is required for project harvesting.")
        root = Path(str(path_value)).expanduser().resolve()
        if not root.exists():
            raise NotFoundError("Project harvest path does not exist.")
        files: list[Path] = []
        if root.is_file():
            files = [root]
        elif root.is_dir():
            for child in sorted(root.rglob("*.json")):
                if any(part in _SKIP_DIR_NAMES or part.startswith(".") for part in child.relative_to(root).parts[:-1]):
                    continue
                if child.is_symlink() or not child.is_file():
                    continue
                files.append(child)
                if len(files) >= _MAX_PROJECT_FILES:
                    break
        else:
            raise ValidationFailureError("Project harvest path must be a file or directory.")
        found: list[tuple[str, Any]] = []
        for file_path in files:
            try:
                if file_path.stat().st_size > _MAX_PROJECT_FILE_BYTES:
                    continue
                raw_text = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            try:
                parsed = json.loads(raw_text)
            except json.JSONDecodeError:
                continue
            rel = file_path.name if root.is_file() else str(file_path.relative_to(root)).replace("\\", "/")
            if isinstance(parsed, dict) and isinstance(parsed.get("tools"), list):
                for idx, item in enumerate(parsed["tools"][:100]):
                    found.append((f"{rel}#{idx}", item))
            elif isinstance(parsed, list):
                for idx, item in enumerate(parsed[:100]):
                    found.append((f"{rel}#{idx}", item))
            else:
                found.append((rel, parsed))
        return found

    def harvest_project(
        self,
        db: Session,
        *,
        principal: Principal,
        path: str | None = None,
        manifests: list[dict[str, Any]] | None = None,
        register: bool = False,
    ) -> list[HarvestEvent]:
        require_scope(principal, "tools:create")
        settings = get_settings()
        entries: list[tuple[str, Any]] = []
        if manifests is not None:
            for idx, item in enumerate(manifests[:200]):
                entries.append((f"payload[{idx}]", item))
        elif path:
            entries = self._iter_project_manifests(path)
        else:
            raise ValidationFailureError("Either path or manifests is required for project harvesting.")

        events: list[HarvestEvent] = []
        for source_identity, raw in entries:
            raw_text = json.dumps(raw, default=str, ensure_ascii=False)
            if not isinstance(raw, dict):
                event = self._record_event(
                    db,
                    principal=principal,
                    source_type="project",
                    source_identity=source_identity,
                    capture_policy={"metadata_only": True, "copy_source": False, "execute": False, "secrets_captured": False},
                    metadata={"rejected": True, "reason": "manifest_not_object"},
                )
                events.append(event)
                continue
            candidate = raw.get("manifest") if isinstance(raw.get("manifest"), dict) else raw
            if contains_secret(raw_text):
                # Reject entirely; never persist the secret-bearing payload.
                event = self._record_event(
                    db,
                    principal=principal,
                    source_type="project",
                    source_identity=source_identity,
                    capture_policy={
                        "metadata_only": True,
                        "copy_source": False,
                        "execute": False,
                        "secrets_captured": False,
                        "secret_policy": "rejected",
                    },
                    metadata={"rejected": True, "reason": "secret_detected", "filename": Path(source_identity.split("#", 1)[0]).name},
                )
                events.append(event)
                continue

            namespace = str(candidate.get("namespace") or "").strip()[:160]
            name = str(candidate.get("name") or "").strip()[:160]
            if not namespace or not name:
                event = self._record_event(
                    db,
                    principal=principal,
                    source_type="project",
                    source_identity=source_identity,
                    capture_policy={"metadata_only": True, "copy_source": False, "execute": False, "secrets_captured": False},
                    metadata={"rejected": True, "reason": "missing_namespace_or_name"},
                )
                events.append(event)
                continue
            description = redact_secrets(str(candidate.get("description") or "").strip())[:2000]
            category = str(candidate.get("category") or "custom_ai_tools").strip()
            license_spdx = _safe_license(candidate.get("license_spdx"))
            source_code_raw = candidate.get("source_code")
            source_code = source_code_raw if isinstance(source_code_raw, str) and source_code_raw.strip() else None
            if source_code and contains_secret(source_code):
                event = self._record_event(
                    db,
                    principal=principal,
                    source_type="project",
                    source_identity=source_identity,
                    canonical_id=str(candidate.get("canonical_id") or f"{namespace}.{name}")[:320],
                    original_tool_id=str(candidate.get("original_tool_id") or f"{namespace}.{name}")[:320],
                    license_spdx=license_spdx,
                    capture_policy={"metadata_only": True, "copy_source": False, "execute": False, "secrets_captured": False, "secret_policy": "rejected"},
                    metadata={"rejected": True, "reason": "secret_detected_in_source", "namespace": namespace, "name": name},
                )
                events.append(event)
                continue
            restricted = license_spdx in SOURCE_RESTRICTED_LICENSES
            export_allowed = source_redistributable(license_spdx)
            source_copy_allowed = bool(source_code and export_allowed and settings.tool_harvest_allow_external_source_copy)
            canonical = str(candidate.get("canonical_id") or f"{namespace}.{name}")[:320]
            original_tool_id = str(candidate.get("original_tool_id") or f"{namespace}.{name}")[:320]
            publisher = str(candidate.get("publisher") or candidate.get("author") or "local_project")[:240]
            owner = str(candidate.get("owner") or publisher)[:240]
            tool_id: str | None = None
            registered = False
            registration_skipped_reason = ""
            if register:
                existing = db.scalar(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.registry_scope == "personal",
                        ToolRegistryRecord.namespace == namespace,
                        ToolRegistryRecord.name == name,
                    )
                )
                if existing is not None:
                    tool_id = existing.id
                    registration_skipped_reason = "existing_tool_preserved"
                elif category not in _tool_categories():
                    registration_skipped_reason = "invalid_category"
                else:
                    try:
                        tool = self.registry.register_tool(
                            db,
                            principal=principal,
                            namespace=namespace,
                            name=name,
                            description=description or f"Harvested project tool {namespace}.{name}",
                            category=category,
                            registry_scope=RegistryScope.PERSONAL,
                            source=ToolSource.IMPORTED,
                            version=str(candidate.get("version") or "1.0.0"),
                            input_schema=candidate.get("input_schema") if isinstance(candidate.get("input_schema"), dict) else None,
                            output_schema=candidate.get("output_schema") if isinstance(candidate.get("output_schema"), dict) else None,
                            source_code=source_code if source_copy_allowed else None,
                            tags=[*(candidate.get("tags") if isinstance(candidate.get("tags"), list) else []), "harvested", "unverified"][:30],
                            license_spdx=license_spdx,
                            origin_ref=f"harvest:project:{source_identity}",
                            trust_status=TrustStatus.UNTRUSTED,
                            canonical_id=canonical,
                            source_repository=str(candidate.get("source_repository") or "")[:500],
                            original_tool_id=original_tool_id,
                        )
                    except (ValidationFailureError, ConflictError) as exc:
                        registration_skipped_reason = f"registration_rejected: {exc.message[:200]}"
                        tool = None
                    if tool is not None:
                        # Harvested tools are never verified or executable until independently verified.
                        tool.execution_status = "not_verified"
                        tool.trust_status = TrustStatus.UNTRUSTED.value
                        tool.lifecycle_status = "active"
                        provenance = self._provenance(db, tool.id)
                        if provenance is not None:
                            provenance.author_identity = owner[:200]
                            provenance.notes = {
                                "harvest_source": source_identity,
                                "source_code_copied": bool(source_copy_allowed),
                                "auto_executed": False,
                            }
                        tool_id = tool.id
                        registered = True
            event = self._record_event(
                db,
                principal=principal,
                source_type="project",
                source_identity=source_identity,
                tool_id=tool_id,
                canonical_id=canonical,
                original_tool_id=original_tool_id,
                publisher=publisher,
                owner=owner,
                license_spdx=license_spdx,
                source_code_available=bool(source_code),
                source_code_sha256=hashlib.sha256(source_code.encode("utf-8")).hexdigest() if source_code else "",
                redistribution_allowed=export_allowed and not restricted,
                remote_only=not source_copy_allowed,
                capture_policy={
                    "source_kind": "project",
                    "metadata_only": True,
                    "copy_source": False,
                    "source_code_copied": bool(source_copy_allowed),
                    "execute": False,
                    "auto_register": False,
                    "auto_activate": False,
                    "secrets_captured": False,
                    "restricted_license": restricted,
                    "source_export_allowed": export_allowed,
                    "external_source_copy_allowed": bool(settings.tool_harvest_allow_external_source_copy),
                },
                metadata={
                    "namespace": namespace,
                    "name": name,
                    "description": description,
                    "category": category,
                    "version": str(candidate.get("version") or "1.0.0"),
                    "tags": [str(t)[:80] for t in (candidate.get("tags") or []) if str(t).strip()][:30] if isinstance(candidate.get("tags"), list) else [],
                    "registered": registered,
                    "registry_tool_id": tool_id,
                    "registration_skipped_reason": registration_skipped_reason,
                    "source_code_included_in_registry": bool(source_copy_allowed),
                },
                provenance={
                    "origin_type": "project",
                    "origin_ref": source_identity,
                    "publisher": publisher,
                    "owner": owner,
                    "license_spdx": license_spdx,
                    "captured_source_code": False,
                    "redacted": True,
                },
            )
            events.append(event)

        if events:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.harvest_project",
                resource_type="tenant",
                resource_id=principal.tenant_id,
                details={
                    "events": len(events),
                    "registered": sum(1 for e in events if (e.metadata_json or {}).get("registered")),
                    "rejected": sum(1 for e in events if (e.metadata_json or {}).get("rejected")),
                },
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="harvest.project.completed",
                aggregate_type="tenant",
                aggregate_id=principal.tenant_id,
                payload={"events": len(events), "event_ids": [e.id for e in events[:50]]},
            )
            db.flush()
        return events

    # -------------------------------------------------------------------- agent
    def harvest_agent(
        self,
        db: Session,
        *,
        principal: Principal,
        agent_id: str | None = None,
    ) -> list[HarvestEvent]:
        require_scope(principal, "tools:create")
        delegated_tool_ids: dict[str, str] = {}
        delegation_stmt = select(AgentDelegation).where(AgentDelegation.tenant_id == principal.tenant_id)
        if agent_id:
            delegation_stmt = delegation_stmt.where(AgentDelegation.agent_id == agent_id)
        for delegation in db.scalars(delegation_stmt):
            if delegation.result_tool_id:
                delegated_tool_ids[delegation.result_tool_id] = delegation.agent_id or "delegated"

        stmt = select(ToolRegistryRecord).where(
            ToolRegistryRecord.tenant_id == principal.tenant_id,
            ToolRegistryRecord.is_benchmark.is_(False),
        )
        tools = list(db.scalars(stmt))
        selected: list[tuple[ToolRegistryRecord, str | None]] = []
        for tool in tools:
            if tool.id in delegated_tool_ids:
                if agent_id and delegated_tool_ids[tool.id] != agent_id:
                    continue
                selected.append((tool, delegated_tool_ids[tool.id]))
            elif tool.source == ToolSource.AGENT_GENERATED.value and not agent_id:
                selected.append((tool, None))
        events: list[HarvestEvent] = []
        for tool, linked_agent in selected:
            version = self._active_version(db, tool.id)
            provenance = self._provenance(db, tool.id)
            source_code = version.source_code if version else None
            license_spdx = _safe_license((provenance.license_spdx if provenance else None) or "UNLICENSED")
            export_allowed = source_redistributable(license_spdx)
            source_identity = f"agent:{linked_agent or agent_id or 'delegated'}"
            event = self._record_event(
                db,
                principal=principal,
                source_type="agent",
                source_identity=source_identity,
                tool_id=tool.id,
                canonical_id=tool.canonical_id or f"{tool.namespace}.{tool.name}",
                original_tool_id=tool.original_tool_id or tool.name,
                publisher=f"agent:{linked_agent or agent_id or 'delegated'}",
                owner=(provenance.author_identity if provenance else "") or tool.creator,
                license_spdx=license_spdx,
                source_code_available=bool(source_code),
                source_code_sha256=sha256_text(source_code) if source_code else "",
                redistribution_allowed=export_allowed,
                remote_only=False,
                capture_policy={
                    "source_kind": "agent",
                    "metadata_only": True,
                    "copy_source": False,
                    "execute": False,
                    "auto_register": False,
                    "auto_activate": False,
                    "secrets_captured": False,
                    "note": "Agent submissions remain untrusted provenance records; verification evidence is tracked separately.",
                },
                metadata={
                    "namespace": tool.namespace,
                    "name": tool.name,
                    "description": tool.description,
                    "category": tool.category,
                    "version": tool.version,
                    "source": tool.source,
                    "trust_status": tool.trust_status,
                    "execution_status": tool.execution_status,
                    "lifecycle_status": tool.lifecycle_status,
                },
                provenance={
                    "origin_type": "agent_generated",
                    "origin_ref": (provenance.origin_ref if provenance else "") or (tool.compatibility or {}).get("origin_ref", ""),
                    "agent_id": linked_agent or agent_id or "",
                    "verified_at": iso(provenance.verified_at) if provenance else None,
                    "captured_source_code": False,
                    "redacted": True,
                },
            )
            events.append(event)
        if events:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.harvest_agent",
                resource_type="tenant",
                resource_id=principal.tenant_id,
                details={"events": len(events), "agent_id": agent_id or "*"},
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="harvest.agent.completed",
                aggregate_type="tenant",
                aggregate_id=principal.tenant_id,
                payload={"events": len(events), "event_ids": [e.id for e in events[:50]]},
            )
            db.flush()
        return events

    # ------------------------------------------------------------------ public
    def harvest(
        self,
        db: Session,
        *,
        principal: Principal,
        source: str = "all",
        connection_name: str | None = None,
        path: str | None = None,
        manifests: list[dict[str, Any]] | None = None,
        register: bool = False,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:create")
        source = (source or "all").strip().lower()
        if source not in {"mcp", "project", "agent", "all"}:
            raise ValidationFailureError("source must be one of: mcp, project, agent, all.")
        settings = get_settings()
        if not settings.tool_harvest_default_enabled:
            raise ValidationFailureError("Harvesting is disabled by platform policy.")
        events: list[HarvestEvent] = []
        if source in {"mcp", "all"}:
            events.extend(self.harvest_mcp(db, principal=principal, connection_name=connection_name))
        if source == "project":
            events.extend(self.harvest_project(db, principal=principal, path=path, manifests=manifests, register=register))
        elif source == "all" and (path or manifests):
            events.extend(self.harvest_project(db, principal=principal, path=path, manifests=manifests, register=register))
        if source in {"agent", "all"}:
            events.extend(self.harvest_agent(db, principal=principal, agent_id=agent_id))
        return {
            "source": source,
            "events_count": len(events),
            "events": [serialize_harvest_event(e) for e in events],
            "policy": {
                "harvesting_is_not_trust": True,
                "auto_executed": False,
                "secrets_captured": False,
                "auto_activate": False,
                "external_source_copy_allowed": bool(settings.tool_harvest_allow_external_source_copy),
            },
        }

    def list_events(
        self,
        db: Session,
        *,
        principal: Principal,
        source_type: str | None = None,
        tool_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(HarvestEvent).where(HarvestEvent.tenant_id == principal.tenant_id)
        if source_type:
            stmt = stmt.where(HarvestEvent.source_type == source_type)
        if tool_id:
            stmt = stmt.where(HarvestEvent.tool_id == tool_id)
        rows = db.scalars(stmt.order_by(HarvestEvent.capture_timestamp.desc()).limit(max(1, min(limit, 500))))
        return [serialize_harvest_event(row) for row in rows]


def _tool_categories() -> tuple[str, ...]:
    from core.types import TOOL_CATEGORIES

    return TOOL_CATEGORIES
