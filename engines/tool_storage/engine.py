"""Universal tool storage: permanent registry, portable import/export, collections,
version history, backups, operations and GitHub synchronization.

This engine extends the existing ``tool_registry`` tables. It does not create a
second tool registry. Imported code is never executed during import.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError, SecurityViolationError, ValidationFailureError
from core.types import Principal, RegistryScope, ToolSource, TrustStatus, utc_now
from engines.federation.engine import McpFederationEngine
from engines.tool_storage.common import (
    MANIFEST_VERSION,
    PACKAGE_FORMAT,
    PACKAGE_FORMAT_VERSION,
    SYSTEM_COLLECTIONS,
    canonical_json_bytes,
    contains_secret,
    content_hash,
    manifest_hash,
    manifest_summary,
    normalize_dependencies,
    safe_rel_path,
    sanitize_runtime_requirements,
    sha256_bytes,
    source_redistributable,
    suspicious_markers,
    tool_slug,
    validate_manifest,
)
from engines.tool_storage.github_sync import GitHubSyncMixin
from engines.tool_storage.storage import ArtifactStorage
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.sandbox.static_analyzer import analyze_python_code
from registry.service import ToolRegistryService
from storage.models import (
    AuditEvent,
    ToolBackup,
    ToolCollection,
    ToolCollectionMember,
    ToolDependency,
    ToolExecution,
    ToolImport,
    ToolOperation,
    ToolPermission,
    ToolProvenance,
    ToolRegistryRecord,
    ToolVersion,
)

CONFLICT_ACTIONS = (
    "keep_existing",
    "import_new_version",
    "import_as_separate_tool",
    "replace_after_approval",
    "skip",
    "archive",
)

_ACTION_ALIASES = {
    "keep": "keep_existing",
    "keep_existing": "keep_existing",
    "import_new_version": "import_new_version",
    "import_as_new_version": "import_new_version",
    "import_as_separate_tool": "separate_tool",
    "separate_tool": "separate_tool",
    "replace_after_approval": "replace",
    "replace": "replace",
    "skip": "skip",
    "archive": "archive",
}


class UniversalToolStorageEngine(GitHubSyncMixin):
    def __init__(self, *, storage: ArtifactStorage | None = None, github_transport: Any = None) -> None:
        self.registry = ToolRegistryService()
        self.storage = storage or ArtifactStorage()
        self.federation = McpFederationEngine()
        self._github_transport = github_transport

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _version_manifest(tool: ToolRegistryRecord, version: ToolVersion) -> dict[str, Any]:
        license_spdx = "UNLICENSED"
        source_repo = tool.source_repository or ""
        stored = version.manifest or {}
        license_spdx = str(stored.get("license_spdx") or license_spdx)
        return {
            "manifest_version": MANIFEST_VERSION,
            "canonical_id": tool.canonical_id or f"{tool.namespace}.{tool.name}",
            "namespace": tool.namespace,
            "name": tool.name,
            "description": tool.description,
            "category": tool.category,
            "version": version.version,
            "source_type": stored.get("source_type") or tool.source,
            "source_repository": source_repo,
            "source_mcp_server": tool.source_mcp_server or "",
            "original_tool_id": tool.original_tool_id or "",
            "input_schema": version.input_schema or tool.input_schema,
            "output_schema": version.output_schema or tool.output_schema,
            "runtime_requirements": sanitize_runtime_requirements(tool.runtime_requirements),
            "dependencies": version.dependencies or [],
            "permissions": stored.get("permissions") or [],
            "tags": tool.tags or [],
            "license_spdx": license_spdx,
            "source_revision": version.source_revision or "",
            "changelog": version.changelog,
            "source_code": version.source_code,
            "source_export_allowed": source_redistributable(license_spdx, stored.get("redistribute_source", True)),
        }

    def _fingerprint(self, tool: ToolRegistryRecord, version: ToolVersion | None) -> str:
        if version is None:
            return ""
        return manifest_hash(self._version_manifest(tool, version))

    def _active_version(self, db: Session, tool: ToolRegistryRecord) -> ToolVersion | None:
        active = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        if active is not None:
            return active
        return db.scalar(
            select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()).limit(1)
        )

    def _tool(self, db: Session, principal: Principal, tool_id: str) -> ToolRegistryRecord:
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        return tool

    def _lookup_existing(self, db: Session, tenant_id: str, manifest: dict[str, Any]) -> ToolRegistryRecord | None:
        canonical = manifest.get("canonical_id") or f"{manifest['namespace']}.{manifest['name']}"
        tool = db.scalar(
            select(ToolRegistryRecord)
            .where(ToolRegistryRecord.tenant_id == tenant_id, ToolRegistryRecord.canonical_id == canonical)
            .order_by(ToolRegistryRecord.updated_at.desc())
            .limit(1)
        )
        if tool is not None:
            return tool
        return db.scalar(
            select(ToolRegistryRecord)
            .where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.namespace == manifest["namespace"],
                ToolRegistryRecord.name == manifest["name"],
            )
            .order_by(ToolRegistryRecord.updated_at.desc())
            .limit(1)
        )

    def _start_operation(
        self,
        db: Session,
        principal: Principal,
        operation_type: str,
        source: str,
        summary: str,
        total: int = 0,
        details: dict[str, Any] | None = None,
    ) -> ToolOperation:
        op = ToolOperation(
            tenant_id=principal.tenant_id,
            operation_type=operation_type,
            status="running",
            source=source,
            actor_id=principal.actor_id,
            summary=summary,
            total=total,
            details=details or {},
            started_at=utc_now(),
        )
        db.add(op)
        db.flush()
        return op

    def _finish(
        self,
        db: Session,
        op: ToolOperation,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> ToolOperation:
        op.status = status
        op.result = result or {}
        op.error_message = error
        op.finished_at = utc_now()
        db.flush()
        return op

    @staticmethod
    def _serialize_operation(op: ToolOperation) -> dict[str, Any]:
        return {
            "id": op.id,
            "operation_type": op.operation_type,
            "status": op.status,
            "source": op.source,
            "actor_id": op.actor_id,
            "summary": op.summary,
            "progress": op.progress,
            "total": op.total,
            "cancellable": op.cancellable,
            "details": op.details or {},
            "result": op.result,
            "error_message": op.error_message,
            "created_at": op.created_at.isoformat() if op.created_at else None,
            "finished_at": op.finished_at.isoformat() if op.finished_at else None,
        }

    def serialize_tool(self, db: Session, tool: ToolRegistryRecord, *, detail: bool = False) -> dict[str, Any]:
        versions = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()))
        )
        provenance = db.scalar(select(ToolProvenance).where(ToolProvenance.tool_id == tool.id).limit(1))
        deps = list(db.scalars(select(ToolDependency).where(ToolDependency.tool_id == tool.id)))
        perms = list(db.scalars(select(ToolPermission).where(ToolPermission.tool_id == tool.id)))
        active = next((v for v in versions if v.is_active), versions[0] if versions else None)
        data: dict[str, Any] = {
            "id": tool.id,
            "canonical_id": tool.canonical_id or f"{tool.namespace}.{tool.name}",
            "tenant_id": tool.tenant_id,
            "project_id": tool.project_id,
            "registry_scope": tool.registry_scope,
            "namespace": tool.namespace,
            "name": tool.name,
            "full_name": f"{tool.namespace}.{tool.name}",
            "description": tool.description,
            "category": tool.category,
            "source": tool.source,
            "source_repository": tool.source_repository,
            "source_mcp_server": tool.source_mcp_server,
            "original_tool_id": tool.original_tool_id,
            "creator": tool.creator,
            "version": tool.version,
            "version_count": len(versions),
            "trust_status": tool.trust_status,
            "verification_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "is_revoked": tool.is_revoked,
            "created_at": tool.created_at.isoformat() if tool.created_at else None,
            "updated_at": tool.updated_at.isoformat() if tool.updated_at else None,
            "deprecated_at": tool.deprecated_at.isoformat() if tool.deprecated_at else None,
            "input_schema": active.input_schema if active else tool.input_schema,
            "output_schema": active.output_schema if active else tool.output_schema,
            "runtime_requirements": sanitize_runtime_requirements(tool.runtime_requirements),
            "dependencies": [
                {"package_name": dep.package_name, "version_spec": dep.version_spec, "dep_type": dep.dep_type, "approved": dep.approved}
                for dep in deps
            ],
            "permissions": [
                {
                    "permission": perm.permission,
                    "risk_level": perm.risk_level,
                    "required_autonomy": perm.required_autonomy,
                    "justification": perm.justification,
                }
                for perm in perms
            ],
            "tags": tool.tags or [],
            "compatibility": tool.compatibility or {},
            "provenance": (
                {
                    "origin_type": provenance.origin_type,
                    "origin_ref": provenance.origin_ref,
                    "license_spdx": provenance.license_spdx,
                    "author_identity": provenance.author_identity,
                    "artifact_sha256": provenance.artifact_sha256,
                }
                if provenance
                else {}
            ),
            "integrity_hash": active.integrity_hash if active else "",
            "has_source": bool(active and active.source_code),
        }
        if detail:
            data["versions"] = [
                {
                    "id": v.id,
                    "version": v.version,
                    "changelog": v.changelog,
                    "source_revision": v.source_revision,
                    "code_hash": v.code_hash,
                    "integrity_hash": v.integrity_hash,
                    "is_active": v.is_active,
                    "created_by": v.created_by,
                    "created_at": v.created_at.isoformat() if v.created_at else None,
                    "has_source": bool(v.source_code),
                    "dependencies": v.dependencies or [],
                    "compatibility": v.compatibility or {},
                }
                for v in versions
            ]
            audit_rows = list(
                db.scalars(
                    select(AuditEvent)
                    .where(AuditEvent.tenant_id == tool.tenant_id, AuditEvent.resource_id == tool.id)
                    .order_by(AuditEvent.created_at.desc())
                    .limit(50)
                )
            )
            data["history"] = [
                {
                    "action": row.action,
                    "outcome": row.outcome,
                    "details": row.details,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
                for row in audit_rows
            ]
        return data

    # ------------------------------------------------------------- collections
    def ensure_system_collections(self, db: Session, tenant_id: str) -> None:
        for spec in SYSTEM_COLLECTIONS:
            exists = db.scalar(
                select(ToolCollection).where(
                    ToolCollection.tenant_id == tenant_id,
                    ToolCollection.name == spec["name"],
                    ToolCollection.is_system.is_(True),
                )
            )
            if exists is None:
                db.add(
                    ToolCollection(
                        tenant_id=tenant_id,
                        name=spec["name"],
                        description=spec["description"],
                        is_system=True,
                        filter_json=spec["filter"],
                        created_by="system",
                    )
                )
        db.flush()

    @staticmethod
    def _system_matches(tool: ToolRegistryRecord, spec: dict[str, Any]) -> bool:
        kind = spec.get("kind")
        if kind == "all":
            return not tool.is_benchmark
        if kind == "external":
            return tool.source == ToolSource.EXTERNAL_MCP.value or bool(tool.source_repository)
        sources = spec.get("source") or []
        if sources and tool.source not in sources:
            return False
        trust = spec.get("trust") or []
        if trust and tool.trust_status not in trust:
            return False
        categories = spec.get("categories") or []
        if categories and tool.category not in categories:
            return False
        lifecycle = spec.get("lifecycle") or []
        return not lifecycle or tool.lifecycle_status in lifecycle

    def _collection_tools(self, db: Session, collection: ToolCollection) -> list[ToolRegistryRecord]:
        if collection.is_system:
            all_tools = list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == collection.tenant_id,
                        ToolRegistryRecord.is_benchmark.is_(False),
                    )
                )
            )
            return [tool for tool in all_tools if self._system_matches(tool, collection.filter_json or {})]
        members = list(
            db.scalars(select(ToolCollectionMember).where(ToolCollectionMember.collection_id == collection.id))
        )
        if not members:
            return []
        ids = [member.tool_id for member in members]
        return list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == collection.tenant_id,
                    ToolRegistryRecord.id.in_(ids),
                )
            )
        )

    def _collection(self, db: Session, principal: Principal, collection_id: str) -> ToolCollection:
        collection = db.get(ToolCollection, collection_id)
        if collection is None:
            raise NotFoundError(f"Tool collection '{collection_id}' not found.")
        require_tenant_match(principal, collection.tenant_id)
        return collection

    def list_collections(self, db: Session, principal: Principal) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        self.ensure_system_collections(db, principal.tenant_id)
        rows = list(
            db.scalars(
                select(ToolCollection)
                .where(ToolCollection.tenant_id == principal.tenant_id)
                .order_by(ToolCollection.is_system.desc(), ToolCollection.name)
            )
        )
        result = []
        for collection in rows:
            tools = self._collection_tools(db, collection)
            result.append(
                {
                    "id": collection.id,
                    "name": collection.name,
                    "description": collection.description,
                    "is_system": collection.is_system,
                    "filter_json": collection.filter_json or {},
                    "tool_count": len(tools),
                    "tool_ids": [tool.id for tool in tools] if not collection.is_system else [],
                    "created_at": collection.created_at.isoformat() if collection.created_at else None,
                }
            )
        return result

    def create_collection(self, db: Session, principal: Principal, *, name: str, description: str = "") -> dict[str, Any]:
        require_scope(principal, "collections:manage")
        name = name.strip()
        if len(name) < 2:
            raise ValidationFailureError("Collection name must have at least 2 characters.")
        exists = db.scalar(
            select(ToolCollection).where(ToolCollection.tenant_id == principal.tenant_id, ToolCollection.name == name)
        )
        if exists is not None:
            raise ConflictError(f"Collection '{name}' already exists.")
        collection = ToolCollection(
            tenant_id=principal.tenant_id,
            name=name[:160],
            description=description[:2000],
            is_system=False,
            filter_json={},
            created_by=principal.actor_id,
        )
        db.add(collection)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="collection.create",
            resource_type="tool_collection",
            resource_id=collection.id,
            details={"name": collection.name},
        )
        return {"id": collection.id, "name": collection.name, "description": collection.description, "is_system": False}

    def rename_collection(self, db: Session, principal: Principal, collection_id: str, *, name: str, description: str | None = None) -> dict[str, Any]:
        require_scope(principal, "collections:manage")
        collection = self._collection(db, principal, collection_id)
        if collection.is_system:
            raise SecurityViolationError("System collections cannot be renamed.")
        name = name.strip()
        if not name:
            raise ValidationFailureError("Collection name is required.")
        duplicate = db.scalar(
            select(ToolCollection).where(
                ToolCollection.tenant_id == principal.tenant_id,
                ToolCollection.name == name,
                ToolCollection.id != collection.id,
            )
        )
        if duplicate is not None:
            raise ConflictError(f"Collection '{name}' already exists.")
        collection.name = name[:160]
        if description is not None:
            collection.description = description[:2000]
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="collection.rename",
            resource_type="tool_collection",
            resource_id=collection.id,
            details={"name": collection.name},
        )
        db.flush()
        return {"id": collection.id, "name": collection.name, "description": collection.description}

    def delete_collection(self, db: Session, principal: Principal, collection_id: str, *, confirm: str) -> None:
        require_scope(principal, "collections:manage")
        collection = self._collection(db, principal, collection_id)
        if collection.is_system:
            raise SecurityViolationError("System collections cannot be deleted.")
        if confirm != "DELETE":
            raise ValidationFailureError("Collection deletion requires confirm='DELETE'.")
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="collection.delete",
            resource_type="tool_collection",
            resource_id=collection.id,
            details={"name": collection.name, "tools_preserved": True},
        )
        db.delete(collection)
        db.flush()

    def add_to_collection(self, db: Session, principal: Principal, collection_id: str, tool_ids: list[str]) -> dict[str, Any]:
        require_scope(principal, "collections:manage")
        collection = self._collection(db, principal, collection_id)
        if collection.is_system:
            raise SecurityViolationError("System collections are computed automatically and cannot be edited.")
        added = 0
        for tool_id in list(dict.fromkeys(tool_ids))[:500]:
            tool = self._tool(db, principal, tool_id)
            exists = db.scalar(
                select(ToolCollectionMember).where(
                    ToolCollectionMember.collection_id == collection.id,
                    ToolCollectionMember.tool_id == tool.id,
                )
            )
            if exists is None:
                db.add(
                    ToolCollectionMember(
                        tenant_id=principal.tenant_id,
                        collection_id=collection.id,
                        tool_id=tool.id,
                        added_by=principal.actor_id,
                    )
                )
                added += 1
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="collection.add_tools",
            resource_type="tool_collection",
            resource_id=collection.id,
            details={"added": added},
        )
        db.flush()
        return {"collection_id": collection.id, "added": added, "tool_count": len(self._collection_tools(db, collection))}

    def remove_from_collection(self, db: Session, principal: Principal, collection_id: str, tool_id: str) -> dict[str, Any]:
        require_scope(principal, "collections:manage")
        collection = self._collection(db, principal, collection_id)
        if collection.is_system:
            raise SecurityViolationError("System collections are computed automatically and cannot be edited.")
        member = db.scalar(
            select(ToolCollectionMember).where(
                ToolCollectionMember.collection_id == collection.id,
                ToolCollectionMember.tool_id == tool_id,
            )
        )
        if member is None:
            raise NotFoundError("Tool is not in this collection.")
        db.delete(member)
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="collection.remove_tool",
            resource_type="tool_collection",
            resource_id=collection.id,
            details={"tool_id": tool_id, "tool_preserved": True},
        )
        db.flush()
        return {"collection_id": collection.id, "removed": tool_id, "tool_preserved": True}

    def _select_tools(
        self,
        db: Session,
        principal: Principal,
        *,
        tool_ids: list[str] | None = None,
        collection_id: str | None = None,
        all_eligible: bool = False,
        include_revoked: bool = False,
    ) -> tuple[list[ToolRegistryRecord], dict[str, Any] | None]:
        require_scope(principal, "tools:read")
        collection_info: dict[str, Any] | None = None
        if collection_id:
            collection = self._collection(db, principal, collection_id)
            tools = self._collection_tools(db, collection)
            collection_info = {"id": collection.id, "name": collection.name, "description": collection.description}
        elif tool_ids:
            tools = [self._tool(db, principal, tool_id) for tool_id in list(dict.fromkeys(tool_ids))[: get_settings().tool_max_export_tools]]
        elif all_eligible:
            tools = list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.is_benchmark.is_(False),
                    )
                )
            )
        else:
            raise ValidationFailureError("Select tool_ids, a collection_id, or all_eligible=true.")
        if not include_revoked and not collection_id and not tool_ids:
            tools = [tool for tool in tools if not tool.is_revoked]
        if len(tools) > get_settings().tool_max_export_tools:
            raise ValidationFailureError(f"Selection exceeds the {get_settings().tool_max_export_tools} tool export limit.")
        return tools, collection_info

    # --------------------------------------------------------------- manifests
    def _manifest_for_version(
        self,
        tool: ToolRegistryRecord,
        version: ToolVersion,
        *,
        include_source: bool,
        source_path: str | None = None,
    ) -> tuple[dict[str, Any], bytes | None, str | None]:
        manifest = self._version_manifest(tool, version)
        source = version.source_code
        manifest["source_code"] = None
        manifest["source_included"] = False
        manifest["source_excluded_reason"] = None
        asset: bytes | None = None
        excluded: str | None = None
        if not source:
            excluded = "source_unavailable"
        elif not include_source:
            excluded = "source_not_requested"
        elif not manifest.get("source_export_allowed", True):
            excluded = f"license_restricts_redistribution:{manifest['license_spdx']}"
        elif contains_secret(source):
            excluded = "secret_detected"
        if excluded is None and source:
            manifest["source_included"] = True
            if source_path:
                manifest["source_file"] = source_path
                asset = source.encode("utf-8")
            else:
                manifest["source_code"] = source
        else:
            manifest["source_excluded_reason"] = excluded
            manifest["source_sha256"] = hashlib.sha256(source.encode("utf-8")).hexdigest() if source else ""
        manifest["source_export_allowed"] = manifest.get("source_export_allowed", True) and excluded != "secret_detected"
        return manifest, asset, excluded

    def _collections_snapshot(self, db: Session, tenant_id: str) -> list[dict[str, Any]]:
        self.ensure_system_collections(db, tenant_id)
        rows = list(db.scalars(select(ToolCollection).where(ToolCollection.tenant_id == tenant_id)))
        snapshot = []
        for collection in rows:
            tools = self._collection_tools(db, collection)
            canonical = [tool.canonical_id or f"{tool.namespace}.{tool.name}" for tool in tools]
            snapshot.append(
                {
                    "name": collection.name,
                    "description": collection.description,
                    "is_system": collection.is_system,
                    "filter": collection.filter_json or {},
                    "tools": sorted(canonical),
                }
            )
        return sorted(snapshot, key=lambda item: (item["is_system"], item["name"]))

    def _build_package(
        self,
        db: Session,
        principal: Principal,
        tools: list[ToolRegistryRecord],
        *,
        package_type: str,
        zip_mode: bool,
        include_source: bool = True,
        include_history: bool = False,
        only_version: str | None = None,
        collection_info: dict[str, Any] | None = None,
    ) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
        settings = get_settings()
        files: dict[str, bytes] = {}
        zip_tools: list[dict[str, Any]] = []
        json_tools: list[dict[str, Any]] = []
        generated_from = None
        for tool in tools:
            versions = list(
                db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()))
            )
            current = next((v for v in versions if v.is_active), versions[0] if versions else None)
            if current is None:
                continue
            if only_version:
                versions = [v for v in versions if v.version == only_version]
                if not versions:
                    continue
                current = versions[0]
            version_set = versions if include_history else [current]
            if tool.updated_at and (generated_from is None or tool.updated_at > generated_from):
                generated_from = tool.updated_at
            slug = tool_slug(tool.canonical_id or f"{tool.namespace}.{tool.name}")
            manifest_file = f"tools/manifests/{slug}.json"
            history: list[dict[str, Any]] = []
            current_manifest = None
            for version in version_set:
                source_path = f"sources/{slug}/{version.version}.py" if zip_mode else None
                manifest, asset, excluded = self._manifest_for_version(
                    tool, version, include_source=include_source, source_path=source_path
                )
                manifest["source_excluded_reason"] = excluded
                if version.id == current.id:
                    current_manifest = manifest
                    if asset is not None and source_path:
                        files[source_path] = asset
                else:
                    history.append(
                        {
                            "version": version.version,
                            "changelog": version.changelog,
                            "source_revision": version.source_revision,
                            "code_hash": version.code_hash,
                            "integrity_hash": version.integrity_hash,
                            "input_schema": version.input_schema,
                            "output_schema": version.output_schema,
                            "dependencies": version.dependencies or [],
                            "compatibility": version.compatibility or {},
                            "manifest": version.manifest or {},
                            "source_included": asset is not None,
                            "source_file": source_path if asset is not None else None,
                            "source_excluded_reason": excluded,
                            "source_sha256": hashlib.sha256((version.source_code or "").encode("utf-8")).hexdigest(),
                        }
                    )
                    if asset is not None and source_path:
                        files[source_path] = asset
            if current_manifest is None:
                continue
            current_manifest["version_history"] = sorted(history, key=lambda row: row["version"])
            if zip_mode:
                manifest_bytes = canonical_json_bytes(current_manifest)
                files[manifest_file] = manifest_bytes
                zip_tools.append(
                    {
                        "canonical_id": current_manifest["canonical_id"],
                        "version": current_manifest["version"],
                        "manifest_file": manifest_file,
                        "sha256": sha256_bytes(manifest_bytes),
                    }
                )
            else:
                json_tools.append(current_manifest)
        package: dict[str, Any] = {
            "format": PACKAGE_FORMAT,
            "format_version": PACKAGE_FORMAT_VERSION,
            "package_type": package_type,
            "generated_from": generated_from.isoformat() if generated_from else None,
            "tool_count": len(zip_tools) if zip_mode else len(json_tools),
            "collection": collection_info,
            "tools": sorted(zip_tools, key=lambda item: item["canonical_id"]) if zip_mode else sorted(json_tools, key=lambda item: item["canonical_id"]),
            "collections": self._collections_snapshot(db, principal.tenant_id) if package_type == "backup" else [],
            "integrity": {"algorithm": "sha256"},
        }
        if zip_mode:
            package["integrity"]["files"] = {path: sha256_bytes(files[path]) for path in sorted(files)}
        else:
            package["integrity"]["tools_sha256"] = content_hash(package["tools"])
        package["integrity"]["package_sha256"] = content_hash({key: value for key, value in package.items() if key != "integrity"})
        if zip_mode:
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                all_files = dict(files)
                all_files["package.json"] = canonical_json_bytes(package)
                for path in sorted(all_files):
                    info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o644 << 16
                    archive.writestr(info, all_files[path])
            data = buffer.getvalue()
        else:
            data = canonical_json_bytes(package) + b"\n"
        if len(data) > settings.tool_max_export_bytes:
            raise ValidationFailureError("Export exceeds the configured maximum package size.")
        meta = {
            "format": "zip" if zip_mode else "json",
            "package_type": package_type,
            "tool_count": package["tool_count"],
            "sha256": sha256_bytes(data),
            "size_bytes": len(data),
            "integrity": package["integrity"],
        }
        return data, package, meta

    # --------------------------------------------------------- package parsing
    def _check_zip(self, data: bytes) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
        settings = get_settings()
        if len(data) > settings.tool_max_upload_bytes:
            raise SecurityViolationError("Archive exceeds the maximum upload size.")
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise ValidationFailureError("Uploaded file is not a valid ZIP archive.") from exc
        infos = archive.infolist()
        if len(infos) > settings.tool_max_zip_entries:
            raise SecurityViolationError("Archive has too many entries.")
        total = 0
        by_name: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            try:
                safe_rel_path(info.filename)
            except ValueError as exc:
                raise SecurityViolationError(f"Unsafe archive path: {exc}") from exc
            if info.flag_bits & 0x1:
                raise SecurityViolationError("Encrypted ZIP entries are not supported.")
            file_type = (info.external_attr >> 16) & 0o170000
            if file_type == 0o120000:
                raise SecurityViolationError("Symbolic links are not allowed in tool archives.")
            if info.is_dir():
                continue
            if info.file_size > settings.tool_max_upload_bytes:
                raise SecurityViolationError(f"Archive entry {info.filename!r} is too large.")
            total += info.file_size
            if total > settings.tool_max_uncompressed_bytes:
                raise SecurityViolationError("Archive expands beyond the configured size limit.")
            if info.file_size > 1024 * 1024 and info.compress_size > 0 and info.file_size / info.compress_size > 200:
                raise SecurityViolationError(f"Possible ZIP bomb in entry {info.filename!r}.")
            allowed = {".json", ".py", ".md", ".txt", ".toml", ".yml", ".yaml", ".license"}
            suffix = "." + info.filename.rsplit(".", 1)[-1].lower() if "." in info.filename else ""
            if suffix and suffix not in allowed:
                raise SecurityViolationError(f"Unsupported file type in archive: {info.filename!r}")
            by_name[info.filename] = info
        return archive, by_name

    @staticmethod
    def _read_zip_entry(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
        with archive.open(info, "r") as handle:
            data = handle.read(limit + 1)
        if len(data) > limit:
            raise SecurityViolationError(f"Archive entry {info.filename!r} exceeds the read limit.")
        return data

    def _parse_package(self, data: bytes, *, filename: str = "") -> dict[str, Any]:
        settings = get_settings()
        warnings: list[str] = []
        integrity_verified = False
        if data[:2] == b"PK":
            archive, by_name = self._check_zip(data)
            with archive:
                package_info = next(
                    (
                        info
                        for name, info in by_name.items()
                        if name == "package.json" or name.endswith("/package.json")
                    ),
                    None,
                )
                package: dict[str, Any] | None = None
                if package_info is not None:
                    raw = self._read_zip_entry(archive, package_info, min(settings.tool_max_uncompressed_bytes, 10 * 1024 * 1024))
                    try:
                        candidate = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        raise ValidationFailureError("package.json is not valid JSON.") from exc
                    if candidate.get("format") == PACKAGE_FORMAT:
                        package = candidate
                        integrity = package.get("integrity") or {}
                        expected_pkg = integrity.get("package_sha256")
                        if not expected_pkg:
                            raise ValidationFailureError("Tool package has no package integrity hash.")
                        calculated = content_hash({key: value for key, value in package.items() if key != "integrity"})
                        if calculated != expected_pkg:
                            raise SecurityViolationError("Tool package integrity verification failed (package.json changed).")
                        required_files = integrity.get("files") or {}
                        for path, expected in required_files.items():
                            info = by_name.get(path)
                            if info is None:
                                raise SecurityViolationError(f"Package file missing: {path}")
                            if sha256_bytes(self._read_zip_entry(archive, info, settings.tool_max_uncompressed_bytes)) != expected:
                                raise SecurityViolationError(f"Package file integrity failed: {path}")
                        integrity_verified = True
                        tools: list[dict[str, Any]] = []
                        for entry in package.get("tools") or []:
                            manifest_file = entry.get("manifest_file")
                            info = by_name.get(manifest_file)
                            if info is None:
                                raise SecurityViolationError(f"Manifest file missing: {manifest_file}")
                            raw_manifest = self._read_zip_entry(archive, info, 2 * 1024 * 1024)
                            if entry.get("sha256") and sha256_bytes(raw_manifest) != entry["sha256"]:
                                raise SecurityViolationError(f"Manifest integrity failed: {manifest_file}")
                            manifest = json.loads(raw_manifest)
                            if manifest.get("source_file"):
                                source_info = by_name.get(manifest["source_file"])
                                if source_info is not None:
                                    manifest["source_code"] = self._read_zip_entry(archive, source_info, 2 * 1024 * 1024).decode("utf-8", errors="strict")
                            for history in manifest.get("version_history") or []:
                                source_file = history.get("source_file")
                                if not source_file and isinstance(history.get("manifest"), dict):
                                    source_file = history["manifest"].get("source_file")
                                if source_file and source_file in by_name:
                                    history["source_code"] = self._read_zip_entry(archive, by_name[source_file], 2 * 1024 * 1024).decode("utf-8", errors="strict")
                            tools.append(manifest)
                        return {
                            "package": package,
                            "package_type": package.get("package_type", "export"),
                            "tools": tools,
                            "collections": package.get("collections") or [],
                            "integrity_verified": integrity_verified,
                            "warnings": warnings,
                        }

                # GitHub repository archive layout: <prefix>/tools/manifests/*.json
                manifest_infos = [
                    (name, info)
                    for name, info in sorted(by_name.items())
                    if name.endswith(".json") and "/tools/manifests/" in name
                ]
                if not manifest_infos:
                    manifest_infos = [
                        (name, info)
                        for name, info in sorted(by_name.items())
                        if "/" not in name and name.endswith(".json") and name != "package.json"
                    ]
                tools = []
                for name, info in manifest_infos[: settings.tool_max_export_tools]:
                    try:
                        raw = self._read_zip_entry(archive, info, 2 * 1024 * 1024)
                        manifest = json.loads(raw)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        warnings.append(f"Skipped non-manifest JSON file: {name}")
                        continue
                    if isinstance(manifest, dict) and ("namespace" in manifest or "canonical_id" in manifest):
                        tools.append(manifest)
                if not tools:
                    raise ValidationFailureError("No tool manifests were found in the archive.")
                collections = []
                for name, info in by_name.items():
                    if "/tools/collections/" in name and name.endswith(".json"):
                        try:
                            collections.append(json.loads(self._read_zip_entry(archive, info, 1024 * 1024)))
                        except json.JSONDecodeError:
                            warnings.append(f"Skipped invalid collection file: {name}")
                warnings.append("Repository archive has no package-level integrity file; per-manifest hashes are computed.")
                return {
                    "package": None,
                    "package_type": "repository",
                    "tools": tools,
                    "collections": collections,
                    "integrity_verified": False,
                    "warnings": warnings,
                }

        try:
            package = json.loads(data.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValidationFailureError("JSON manifest or package is not valid UTF-8 JSON.") from exc
        if not isinstance(package, dict):
            raise ValidationFailureError("JSON package must be an object.")
        if package.get("format") == PACKAGE_FORMAT:
            integrity = package.get("integrity") or {}
            if not integrity.get("package_sha256"):
                raise ValidationFailureError("Tool package has no package integrity hash.")
            calculated = content_hash({key: value for key, value in package.items() if key != "integrity"})
            if calculated != integrity["package_sha256"]:
                raise SecurityViolationError("Tool package integrity verification failed.")
            if integrity.get("tools_sha256") and content_hash(package.get("tools") or []) != integrity["tools_sha256"]:
                raise SecurityViolationError("Tool package tool list integrity verification failed.")
            return {
                "package": package,
                "package_type": package.get("package_type", "export"),
                "tools": package.get("tools") or [],
                "collections": package.get("collections") or [],
                "integrity_verified": True,
                "warnings": warnings,
            }
        if isinstance(package.get("tools"), list):
            warnings.append("JSON bundle has no package integrity metadata; each manifest is validated separately.")
            return {
                "package": None,
                "package_type": "bundle",
                "tools": package["tools"],
                "collections": package.get("collections") or [],
                "integrity_verified": False,
                "warnings": warnings,
            }
        warnings.append("Single JSON manifest imported without package integrity metadata.")
        return {
            "package": None,
            "package_type": "manifest",
            "tools": [package],
            "collections": [],
            "integrity_verified": False,
            "warnings": warnings,
        }

    def _prepare_item(
        self,
        db: Session,
        principal: Principal,
        raw: Any,
        *,
        source_repository: str = "",
        restore: bool = False,
    ) -> dict[str, Any]:
        validation = validate_manifest(raw)
        manifest = validation["manifest"]
        item: dict[str, Any] = {
            "canonical_id": manifest.get("canonical_id") or "",
            "namespace": manifest.get("namespace") or "",
            "name": manifest.get("name") or "",
            "version": manifest.get("version") or "",
            "status": "rejected",
            "action": None,
            "recommended_action": None,
            "errors": validation["errors"],
            "warnings": list(validation["warnings"]),
            "security": None,
            "conflict": None,
            "tool_id": None,
            "manifest": manifest,
        }
        if not validation["ok"]:
            return item
        source_code = manifest.get("source_code")
        analysis = None
        if source_code:
            analysis = analyze_python_code(source_code, require_run_entrypoint=True)
            item["security"] = analysis.to_dict()
            if not analysis.passed:
                item["status"] = "rejected_security"
                item["errors"] = ["Static security analysis failed."] + [
                    finding["message"] for finding in analysis.to_dict()["findings"] if finding["severity"] in {"critical", "high"}
                ]
                return item
            if contains_secret(source_code):
                item["status"] = "rejected_security"
                item["errors"] = ["Hardcoded secret detected in source code."]
                return item
        else:
            item["warnings"].append("Manifest has no source code; tool can be registered but not executed.")
        markers = suspicious_markers(source_code or "")
        if markers:
            item["warnings"].append("Suspicious text markers: " + ", ".join(markers))
        if source_repository and not manifest.get("source_repository"):
            manifest["source_repository"] = source_repository

        existing = self._lookup_existing(db, principal.tenant_id, manifest)
        if existing is None:
            item["action"] = "import_new"
            item["status"] = "new"
            return item

        current = self._active_version(db, existing)
        incoming_hash = manifest_hash(manifest)
        existing_hash = self._fingerprint(existing, current) if current else ""
        same_version = bool(current and current.version == manifest["version"])
        version_row = next(
            (
                row
                for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == existing.id))
                if row.version == manifest["version"]
            ),
            None,
        )
        if same_version and incoming_hash == existing_hash:
            item.update({"action": "skip_duplicate", "status": "duplicate", "tool_id": existing.id})
            return item
        if version_row is not None:
            existing_version_hash = self._fingerprint(existing, version_row)
            if existing_version_hash == incoming_hash:
                item.update({"action": "skip_existing_version", "status": "duplicate", "tool_id": existing.id})
                return item
            item.update({"action": "conflict_same_version", "status": "conflict", "tool_id": existing.id})
        elif same_version:
            item.update({"action": "conflict_same_version", "status": "conflict", "tool_id": existing.id})
        else:
            item.update({"action": "import_new_version", "status": "new_version", "tool_id": existing.id})

        if item["status"] == "conflict":
            incoming_summary = manifest_summary(manifest)
            existing_summary = manifest_summary(self._version_manifest(existing, version_row or current)) if (version_row or current) else {}
            differences: dict[str, Any] = {}
            for field in ("description", "category", "input_schema", "output_schema", "dependencies", "source_code_hash", "license_spdx"):
                if incoming_summary.get(field) != existing_summary.get(field):
                    differences[field] = {"existing": existing_summary.get(field), "incoming": incoming_summary.get(field)}
            available = list(CONFLICT_ACTIONS)
            if version_row is not None or same_version:
                available = [action for action in available if action != "import_new_version"]
            item["conflict"] = {
                "existing": {
                    "id": existing.id,
                    "canonical_id": existing.canonical_id or f"{existing.namespace}.{existing.name}",
                    "version": current.version if current else existing.version,
                    "source": existing.source,
                    "source_repository": existing.source_repository,
                    "integrity_hash": existing_hash,
                    "updated_at": existing.updated_at.isoformat() if existing.updated_at else None,
                },
                "incoming": {
                    "canonical_id": manifest["canonical_id"],
                    "version": manifest["version"],
                    "source": manifest["source_type"],
                    "source_repository": manifest.get("source_repository", ""),
                    "integrity_hash": incoming_hash,
                },
                "differences": differences,
                "available_actions": available,
                "recommended_action": "replace_after_approval" if (version_row or same_version) else "import_new_version",
            }
            if restore:
                item["conflict"]["recommended_action"] = "keep_existing"
        return item

    # --------------------------------------------------------------- imports
    def _add_version_metadata(self, db: Session, tool: ToolRegistryRecord, version: ToolVersion, manifest: dict[str, Any]) -> None:
        version.source_revision = manifest.get("source_revision") or ""
        version.integrity_hash = manifest_hash(manifest)
        stored = {key: value for key, value in manifest.items() if key != "source_code"}
        version.manifest = stored
        version.dependencies = manifest.get("dependencies") or []
        version.compatibility = {"source_repository": manifest.get("source_repository", ""), "source_type": manifest.get("source_type")}
        tool.source_repository = manifest.get("source_repository") or tool.source_repository
        tool.source_mcp_server = manifest.get("source_mcp_server") or tool.source_mcp_server
        tool.original_tool_id = manifest.get("original_tool_id") or tool.original_tool_id
        tool.runtime_requirements = sanitize_runtime_requirements(manifest.get("runtime_requirements"))
        tool.canonical_id = manifest.get("canonical_id") or tool.canonical_id or f"{tool.namespace}.{tool.name}"
        tool.compatibility = {"source_type": manifest.get("source_type"), "source_repository": manifest.get("source_repository", "")}
        tool.updated_at = utc_now()
        db.flush()

    def _write_dependencies(self, db: Session, principal: Principal, tool: ToolRegistryRecord, manifest: dict[str, Any]) -> None:
        db.execute(delete(ToolDependency).where(ToolDependency.tool_id == tool.id))
        for dep in normalize_dependencies(manifest.get("dependencies"))[0]:
            db.add(
                ToolDependency(
                    tenant_id=principal.tenant_id,
                    tool_id=tool.id,
                    package_name=dep["package_name"],
                    version_spec=dep["version_spec"],
                    dep_type="runtime",
                    approved=False,
                )
            )
        existing = {
            perm.permission
            for perm in db.scalars(select(ToolPermission).where(ToolPermission.tool_id == tool.id))
        }
        for perm in manifest.get("permissions") or []:
            if perm["permission"] in existing:
                continue
            db.add(
                ToolPermission(
                    tenant_id=principal.tenant_id,
                    tool_id=tool.id,
                    permission=perm["permission"],
                    risk_level=perm["risk_level"],
                    required_autonomy=perm["required_autonomy"],
                    justification=perm["justification"],
                )
            )
        db.flush()

    def _import_new_tool(
        self,
        db: Session,
        principal: Principal,
        manifest: dict[str, Any],
        *,
        collection_id: str | None = None,
        trust_status: TrustStatus = TrustStatus.UNTRUSTED,
    ) -> ToolRegistryRecord:
        source_type = manifest.get("source_type") or "imported"
        source = ToolSource(source_type) if source_type in {item.value for item in ToolSource} else ToolSource.IMPORTED
        tool = self.registry.register_tool(
            db,
            principal=principal,
            namespace=manifest["namespace"],
            name=manifest["name"],
            description=manifest["description"],
            category=manifest["category"],
            registry_scope=RegistryScope.PERSONAL,
            source=source,
            version=manifest["version"],
            input_schema=manifest["input_schema"],
            output_schema=manifest["output_schema"],
            source_code=manifest.get("source_code"),
            tags=manifest.get("tags") or [],
            dependencies=manifest.get("dependencies") or [],
            permissions=manifest.get("permissions") or [],
            license_spdx=manifest.get("license_spdx") or "UNLICENSED",
            origin_ref=manifest.get("source_repository") or f"import://{manifest['canonical_id']}",
            trust_status=trust_status,
            canonical_id=manifest["canonical_id"],
            source_repository=manifest.get("source_repository") or "",
            source_mcp_server=manifest.get("source_mcp_server") or "",
            original_tool_id=manifest.get("original_tool_id") or "",
            runtime_requirements=manifest.get("runtime_requirements") or {},
            source_revision=manifest.get("source_revision") or "",
        )
        tool.trust_status = trust_status.value
        tool.security_status = "analyzed" if manifest.get("source_code") else "unverified"
        tool.test_status = "pending"
        tool.execution_status = "enabled" if trust_status == TrustStatus.APPROVED else "not_verified"
        tool.lifecycle_status = "active"
        version = self._active_version(db, tool)
        if version is not None:
            version.changelog = manifest.get("changelog") or "Imported tool registration."
            self._add_version_metadata(db, tool, version, manifest)
        self._write_dependencies(db, principal, tool, manifest)
        if collection_id:
            self._add_to_collection_internal(db, principal, collection_id, tool.id)
        return tool

    def _add_to_collection_internal(self, db: Session, principal: Principal, collection_id: str, tool_id: str) -> None:
        collection = self._collection(db, principal, collection_id)
        if collection.is_system:
            return
        exists = db.scalar(
            select(ToolCollectionMember).where(
                ToolCollectionMember.collection_id == collection.id,
                ToolCollectionMember.tool_id == tool_id,
            )
        )
        if exists is None:
            db.add(
                ToolCollectionMember(
                    tenant_id=principal.tenant_id,
                    collection_id=collection.id,
                    tool_id=tool_id,
                    added_by=principal.actor_id,
                )
            )
            db.flush()

    def _add_new_version(self, db: Session, principal: Principal, tool: ToolRegistryRecord, manifest: dict[str, Any]) -> ToolVersion:
        if db.scalar(
            select(ToolVersion).where(ToolVersion.tool_id == tool.id, ToolVersion.version == manifest["version"])
        ):
            raise ConflictError(f"Version '{manifest['version']}' already exists for this tool.")
        version = self.registry.add_version(
            db,
            principal=principal,
            tool_id=tool.id,
            version=manifest["version"],
            changelog=manifest.get("changelog") or "Imported version.",
            source_code=manifest.get("source_code"),
            input_schema=manifest["input_schema"],
            output_schema=manifest["output_schema"],
            source_revision=manifest.get("source_revision") or "",
            manifest={key: value for key, value in manifest.items() if key != "source_code"},
            dependencies=manifest.get("dependencies") or [],
            compatibility={"source_repository": manifest.get("source_repository", "")},
            integrity_hash=manifest_hash(manifest),
        )
        tool.trust_status = TrustStatus.UNTRUSTED.value
        tool.execution_status = "not_verified"
        tool.test_status = "pending"
        tool.lifecycle_status = "active"
        version.changelog = manifest.get("changelog") or "Imported version."
        self._add_version_metadata(db, tool, version, manifest)
        self._write_dependencies(db, principal, tool, manifest)
        db.add(
            ToolProvenance(
                tenant_id=principal.tenant_id,
                tool_id=tool.id,
                origin_type=manifest.get("source_type") or "imported",
                origin_ref=manifest.get("source_repository") or f"import://{manifest['canonical_id']}",
                license_spdx=manifest.get("license_spdx") or "UNLICENSED",
                author_identity=principal.actor_id,
                artifact_sha256=sha256_bytes((manifest.get("source_code") or "").encode("utf-8")),
            )
        )
        return version

    def _replace_tool(self, db: Session, principal: Principal, tool: ToolRegistryRecord, manifest: dict[str, Any]) -> ToolVersion:
        require_scope(principal, "tools:approve")
        version = next(
            (
                row
                for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id))
                if row.version == manifest["version"]
            ),
            None,
        )
        if version is None:
            version = self._add_new_version(db, principal, tool, manifest)
        else:
            for row in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id)):
                row.is_active = row.id == version.id
            version.source_code = manifest.get("source_code")
            version.input_schema = manifest["input_schema"]
            version.output_schema = manifest["output_schema"]
            version.code_hash = sha256_bytes((manifest.get("source_code") or "").encode("utf-8"))
            version.changelog = manifest.get("changelog") or "Replaced after approval."
            self._add_version_metadata(db, tool, version, manifest)
            self._write_dependencies(db, principal, tool, manifest)
        tool.version = version.version
        tool.input_schema = manifest["input_schema"]
        tool.output_schema = manifest["output_schema"]
        tool.trust_status = TrustStatus.UNTRUSTED.value
        tool.execution_status = "not_verified"
        tool.test_status = "pending"
        tool.security_status = "analyzed"
        tool.lifecycle_status = "active"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.replace_after_approval",
            resource_type="tool",
            resource_id=tool.id,
            details={"version": version.version, "requires_new_approval": True},
        )
        return version

    def _separate_tool(
        self,
        db: Session,
        principal: Principal,
        manifest: dict[str, Any],
        resolution: dict[str, Any],
        *,
        base_conflict: dict[str, Any] | None,
    ) -> ToolRegistryRecord:
        namespace = str(resolution.get("namespace") or "").strip()
        name = str(resolution.get("name") or "").strip()
        if not namespace or not name:
            suffix = 2
            conflicts = base_conflict or {}
            existing = conflicts.get("existing", {})
            namespace = existing.get("canonical_id", "").rsplit(".", 1)[0] if "." in existing.get("canonical_id", "") else manifest["namespace"]
            while True:
                name = f"{manifest['name']}-import-{suffix}"
                candidate = dict(manifest)
                candidate["namespace"] = namespace
                candidate["name"] = name
                candidate["canonical_id"] = f"{namespace}.{name}"
                if self._lookup_existing(db, principal.tenant_id, candidate) is None:
                    break
                suffix += 1
        separate = dict(manifest)
        separate["namespace"] = namespace
        separate["name"] = name
        separate["canonical_id"] = f"{namespace}.{name}"
        return self._import_new_tool(db, principal, separate)

    @staticmethod
    def _resolution(resolutions: dict[str, Any], canonical_id: str, index: int) -> dict[str, Any]:
        raw = resolutions.get(canonical_id) or resolutions.get(str(index)) or {}
        if isinstance(raw, str):
            return {"action": raw}
        return dict(raw) if isinstance(raw, dict) else {}

    def import_payload(
        self,
        db: Session,
        principal: Principal,
        *,
        data: bytes | None = None,
        manifest: dict[str, Any] | None = None,
        filename: str = "",
        source: str = "json",
        apply: bool = False,
        resolutions: dict[str, Any] | None = None,
        collection_id: str | None = None,
        source_repository: str = "",
        restore_history: bool = False,
        operation_type: str | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:import")
        settings = get_settings()
        resolutions = resolutions or {}
        if data is None and manifest is None:
            raise ValidationFailureError("Provide a ZIP file, JSON package, or JSON manifest.")
        raw_bytes = data if data is not None else canonical_json_bytes(manifest)
        if len(raw_bytes) > settings.tool_max_upload_bytes:
            raise SecurityViolationError("Upload exceeds the configured maximum size.")
        parsed = self._parse_package(raw_bytes, filename=filename)
        items_raw = parsed["tools"]
        if len(items_raw) > settings.tool_max_export_tools:
            raise ValidationFailureError("Package has too many tools.")
        op = self._start_operation(
            db,
            principal,
            operation_type or ("import" if apply else "import_preview"),
            source or parsed["package_type"],
            f"{'Import' if apply else 'Preview import'} of {len(items_raw)} tool(s) from {source}.",
            total=len(items_raw),
            details={
                "filename": filename[:200],
                "integrity_verified": parsed["integrity_verified"],
                "package_type": parsed["package_type"],
                "source_repository": source_repository,
            },
        )
        prepared = []
        for raw in items_raw:
            prepared.append(
                self._prepare_item(db, principal, raw, source_repository=source_repository, restore=restore_history)
            )
        results: list[dict[str, Any]] = []
        counts: dict[str, int] = {}
        cancelled = False
        for index, item in enumerate(prepared):
            db.refresh(op)
            if op.status == "cancelled":
                cancelled = True
                break
            op.progress = index
            outcome = dict(item)
            outcome.pop("manifest", None)
            if item["status"] in {"rejected", "rejected_security", "duplicate"}:
                results.append(outcome)
                counts[item["status"]] = counts.get(item["status"], 0) + 1
                continue
            if not apply:
                results.append(outcome)
                counts[item["status"]] = counts.get(item["status"], 0) + 1
                continue
            resolution = self._resolution(resolutions, item["canonical_id"], index)
            action = _ACTION_ALIASES.get(str(resolution.get("action") or ""), "")
            manifest_value = item["manifest"]
            try:
                if item["status"] == "conflict" and not action:
                    outcome["status"] = "conflict_unresolved"
                    results.append(outcome)
                    counts["conflict_unresolved"] = counts.get("conflict_unresolved", 0) + 1
                    continue
                if item["action"] in {"import_new", "import_new_version"}:
                    action = action or item["action"]
                if action in {"keep_existing", "skip", ""} and item["status"] == "conflict":
                    outcome["status"] = "kept_existing"
                elif action in {"keep_existing", "skip"}:
                    outcome["status"] = "skipped"
                elif action == "archive":
                    existing = db.get(ToolRegistryRecord, item["tool_id"]) if item["tool_id"] else None
                    if existing is not None:
                        existing.lifecycle_status = "archived"
                        existing.execution_status = "disabled"
                        existing.deprecated_at = utc_now()
                        record_audit(
                            db,
                            tenant_id=principal.tenant_id,
                            actor_id=principal.actor_id,
                            action="tool.archived",
                            resource_type="tool",
                            resource_id=existing.id,
                            details={"reason": "import_conflict_resolution"},
                        )
                    outcome["status"] = "archived_existing"
                elif action == "replace":
                    existing = db.get(ToolRegistryRecord, item["tool_id"]) if item["tool_id"] else None
                    if existing is None:
                        raise NotFoundError("Conflict target tool was not found.")
                    version = self._replace_tool(db, principal, existing, manifest_value)
                    outcome.update({"status": "replaced", "tool_id": existing.id, "version": version.version})
                elif action == "separate_tool":
                    tool = self._separate_tool(db, principal, manifest_value, resolution, base_conflict=item.get("conflict"))
                    outcome.update({"status": "imported_separate", "tool_id": tool.id, "canonical_id": tool.canonical_id})
                    if collection_id:
                        self._add_to_collection_internal(db, principal, collection_id, tool.id)
                elif item["action"] == "import_new_version" or action == "import_new_version":
                    existing = db.get(ToolRegistryRecord, item["tool_id"]) if item["tool_id"] else None
                    if existing is None:
                        tool = self._import_new_tool(db, principal, manifest_value, collection_id=collection_id)
                        outcome.update({"status": "imported", "tool_id": tool.id})
                    else:
                        version = self._add_new_version(db, principal, existing, manifest_value)
                        outcome.update({"status": "imported_version", "tool_id": existing.id, "version": version.version})
                else:
                    tool = self._import_new_tool(db, principal, manifest_value, collection_id=collection_id)
                    outcome.update({"status": "imported", "tool_id": tool.id})
                counts[outcome["status"]] = counts.get(outcome["status"], 0) + 1
                if outcome.get("tool_id"):
                    record_audit(
                        db,
                        tenant_id=principal.tenant_id,
                        actor_id=principal.actor_id,
                        action="tool.import",
                        resource_type="tool",
                        resource_id=outcome["tool_id"],
                        details={
                            "source": source,
                            "canonical_id": outcome.get("canonical_id") or outcome.get("canonical_id"),
                            "version": outcome.get("version"),
                            "status": outcome["status"],
                        },
                    )
            except SecurityViolationError as exc:
                outcome["status"] = "rejected_security"
                outcome["errors"] = [str(exc)]
                counts["rejected_security"] = counts.get("rejected_security", 0) + 1
            except Exception as exc:  # one bad tool must not abort the whole package
                outcome["status"] = "error"
                outcome["errors"] = [f"{type(exc).__name__}: {exc}"]
                counts["error"] = counts.get("error", 0) + 1
            results.append(outcome)
            op.progress = index + 1
            db.flush()
        summary = {"total": len(prepared), "counts": counts, "applied": apply and not cancelled}
        if apply:
            first_tool = next((item.get("tool_id") for item in results if item.get("tool_id")), None)
            db.add(
                ToolImport(
                    tenant_id=principal.tenant_id,
                    project_id=principal.project_id,
                    tool_id=first_tool,
                    import_format=source or parsed["package_type"],
                    status="completed" if not cancelled else "cancelled",
                    validation_report={"summary": summary, "integrity_verified": parsed["integrity_verified"], "warnings": parsed["warnings"][:20]},
                    payload_hash=sha256_bytes(raw_bytes),
                )
            )
            (record_audit if not cancelled else (lambda *args, **kwargs: None))(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="tool.import_operation",
                resource_type="tool_operation",
                resource_id=op.id,
                details={"summary": summary, "source": source},
            )
        self._finish(db, op, status="cancelled" if cancelled else "completed", result={"summary": summary})
        return {
            "operation_id": op.id,
            "preview": not apply,
            "source": source,
            "package_type": parsed["package_type"],
            "integrity_verified": parsed["integrity_verified"],
            "warnings": parsed["warnings"],
            "summary": summary,
            "items": results,
            "collections_in_package": parsed.get("collections") or [],
        }

    # ----------------------------------------------------------------- exports
    def export_tools(
        self,
        db: Session,
        principal: Principal,
        *,
        tool_ids: list[str] | None = None,
        collection_id: str | None = None,
        all_eligible: bool = False,
        version: str | None = None,
        export_format: str = "zip",
        include_source: bool = True,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:export")
        export_format = export_format.lower()
        if export_format not in {"zip", "json"}:
            raise ValidationFailureError("export_format must be 'zip' or 'json'.")
        tools, collection_info = self._select_tools(
            db,
            principal,
            tool_ids=tool_ids,
            collection_id=collection_id,
            all_eligible=all_eligible,
        )
        if version and len(tools) != 1:
            raise ValidationFailureError("Version export requires exactly one selected tool.")
        data, package, meta = self._build_package(
            db,
            principal,
            tools,
            package_type="export",
            zip_mode=export_format == "zip",
            include_source=include_source,
            include_history=False,
            only_version=version,
            collection_info=collection_info,
        )
        op = self._start_operation(
            db,
            principal,
            "export",
            export_format,
            f"Export {meta['tool_count']} tool(s) as {export_format}.",
            total=meta["tool_count"],
            details={
                "collection_id": collection_id,
                "all_eligible": all_eligible,
                "version": version,
                "sha256": meta["sha256"],
                "tool_ids": [tool.id for tool in tools],
            },
        )
        self._finish(db, op, status="completed", result=meta)
        for tool in tools:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="tool.export",
                resource_type="tool",
                resource_id=tool.id,
                details={"format": export_format, "operation_id": op.id, "sha256": meta["sha256"]},
            )
        slug = collection_info["name"] if collection_info else ("tool" if len(tools) == 1 else "tools")
        safe_name = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in slug).strip("-") or "tools"
        filename = f"nexus-{safe_name}-{version or 'export'}.{export_format}"
        return {**meta, "data": data, "filename": filename, "operation_id": op.id, "package": package}

    # ---------------------------------------------------------------- backups
    def create_backup(
        self,
        db: Session,
        principal: Principal,
        *,
        backup_type: str = "registry",
        collection_id: str | None = None,
        tool_id: str | None = None,
        version: str | None = None,
        name: str = "",
    ) -> dict[str, Any]:
        require_scope(principal, "tools:export")
        backup_type = backup_type.lower()
        if backup_type not in {"registry", "collection", "version"}:
            raise ValidationFailureError("backup_type must be registry, collection or version.")
        if backup_type == "collection":
            if not collection_id:
                raise ValidationFailureError("collection_id is required for a collection backup.")
            tools, collection_info = self._select_tools(db, principal, collection_id=collection_id)
            only_version = None
        elif backup_type == "version":
            if not tool_id or not version:
                raise ValidationFailureError("tool_id and version are required for a version backup.")
            tools, collection_info = self._select_tools(db, principal, tool_ids=[tool_id])
            only_version = version
        else:
            tools, collection_info = self._select_tools(db, principal, all_eligible=True, include_revoked=True)
            only_version = None
        data, package, meta = self._build_package(
            db,
            principal,
            tools,
            package_type="backup",
            zip_mode=True,
            include_source=True,
            include_history=backup_type != "version",
            only_version=only_version,
            collection_info=collection_info,
        )
        op = self._start_operation(
            db,
            principal,
            "backup",
            "backup",
            f"Create {backup_type} backup with {meta['tool_count']} tool(s).",
            total=meta["tool_count"],
            details={"backup_type": backup_type, "collection_id": collection_id, "tool_id": tool_id, "version": version},
        )
        backup = ToolBackup(
            tenant_id=principal.tenant_id,
            name=(name or f"{backup_type}-backup-{utc_now().strftime('%Y%m%d-%H%M%S')}")[:200],
            backup_type=backup_type,
            file_path="pending",
            sha256=meta["sha256"],
            size_bytes=meta["size_bytes"],
            tool_count=meta["tool_count"],
            manifest={"package": package.get("integrity"), "tool_count": meta["tool_count"], "backup_type": backup_type},
            created_by=principal.actor_id,
        )
        db.add(backup)
        db.flush()
        relative = f"backups/{principal.tenant_id}/{backup.id}.zip"
        self.storage.save_bytes(relative, data)
        backup.file_path = relative
        self._finish(db, op, status="completed", result={"backup_id": backup.id, "sha256": backup.sha256, "size_bytes": backup.size_bytes})
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.backup",
            resource_type="tool_backup",
            resource_id=backup.id,
            details={"backup_type": backup_type, "tool_count": backup.tool_count, "sha256": backup.sha256, "operation_id": op.id},
        )
        return self.serialize_backup(backup) | {"operation_id": op.id}

    @staticmethod
    def serialize_backup(backup: ToolBackup) -> dict[str, Any]:
        return {
            "id": backup.id,
            "name": backup.name,
            "backup_type": backup.backup_type,
            "sha256": backup.sha256,
            "size_bytes": backup.size_bytes,
            "tool_count": backup.tool_count,
            "created_by": backup.created_by,
            "created_at": backup.created_at.isoformat() if backup.created_at else None,
        }

    def list_backups(self, db: Session, principal: Principal) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        rows = db.scalars(
            select(ToolBackup)
            .where(ToolBackup.tenant_id == principal.tenant_id)
            .order_by(ToolBackup.created_at.desc())
            .limit(100)
        )
        return [self.serialize_backup(row) for row in rows]

    def _restore_preview(self, db: Session, principal: Principal, parsed: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        items = []
        counts: dict[str, int] = {}
        for raw in parsed["tools"]:
            item = self._prepare_item(db, principal, raw, restore=True)
            item.pop("manifest", None)
            if item["status"] == "conflict":
                item["status"] = "conflict_requires_resolution"
            counts[item["status"]] = counts.get(item["status"], 0) + 1
            items.append(item)
        return items, {"total": len(items), "counts": counts}

    def restore_backup(
        self,
        db: Session,
        principal: Principal,
        backup_id: str,
        *,
        preview: bool = False,
        resolutions: dict[str, Any] | None = None,
        confirm: str = "",
    ) -> dict[str, Any]:
        require_scope(principal, "tools:restore")
        backup = db.get(ToolBackup, backup_id)
        if backup is None:
            raise NotFoundError(f"Backup '{backup_id}' not found.")
        require_tenant_match(principal, backup.tenant_id)
        try:
            data = self.storage.read_bytes(backup.file_path)
        except (OSError, ValueError) as exc:
            raise ValidationFailureError("Backup artifact is missing or unreadable.") from exc
        if sha256_bytes(data) != backup.sha256:
            raise SecurityViolationError("Backup artifact failed its integrity hash check.")
        parsed = self._parse_package(data, filename=f"{backup.name}.zip")
        if not parsed["integrity_verified"]:
            raise SecurityViolationError("Backup package has no valid package-level integrity.")
        items, summary = self._restore_preview(db, principal, parsed)
        if preview:
            return {
                "preview": True,
                "backup": self.serialize_backup(backup),
                "integrity_verified": True,
                "summary": summary,
                "items": items,
                "collections": parsed.get("collections") or [],
            }
        if confirm != "RESTORE":
            raise ValidationFailureError("Restore requires confirm='RESTORE'.")
        resolutions = resolutions or {}
        op = self._start_operation(
            db,
            principal,
            "restore",
            "backup",
            f"Restore backup {backup.name}.",
            total=len(parsed["tools"]),
            details={"backup_id": backup.id, "sha256": backup.sha256},
        )
        results = []
        counts: dict[str, int] = {}
        canonical_to_tool: dict[str, str] = {}
        for index, raw in enumerate(parsed["tools"]):
            db.refresh(op)
            if op.status == "cancelled":
                break
            op.progress = index
            item = self._prepare_item(db, principal, raw, restore=True)
            manifest = item.get("manifest") or {}
            canonical = item.get("canonical_id") or ""
            resolution = self._resolution(resolutions, canonical, index)
            action = _ACTION_ALIASES.get(str(resolution.get("action") or ""), "")
            outcome = {key: value for key, value in item.items() if key != "manifest"}
            try:
                if item["status"] in {"rejected", "rejected_security"}:
                    outcome["status"] = item["status"]
                elif item["status"] == "new":
                    tool = self._import_new_tool(db, principal, manifest)
                    self._restore_history_versions(db, principal, tool, manifest)
                    outcome.update({"status": "restored_new", "tool_id": tool.id})
                    canonical_to_tool[canonical] = tool.id
                elif item["status"] == "new_version":
                    existing = db.get(ToolRegistryRecord, item["tool_id"])
                    if existing is None:
                        raise NotFoundError("Existing tool disappeared during restore.")
                    version = self._add_new_version(db, principal, existing, manifest)
                    self._restore_history_versions(db, principal, existing, manifest)
                    outcome.update({"status": "restored_version", "tool_id": existing.id, "version": version.version})
                    canonical_to_tool[canonical] = existing.id
                else:
                    existing = db.get(ToolRegistryRecord, item["tool_id"])
                    if existing is None:
                        raise NotFoundError("Existing tool disappeared during restore.")
                    canonical_to_tool[canonical] = existing.id
                    if item["status"] == "duplicate":
                        outcome["status"] = "already_current"
                        if action == "restore_version":
                            self._activate_version(db, principal, existing, manifest["version"])
                            outcome["status"] = "restored_current_version"
                    elif action == "keep_existing" or action == "" or action == "skip":
                        outcome["status"] = "kept_existing"
                    elif action == "restore_version":
                        self._activate_version(db, principal, existing, manifest["version"])
                        outcome["status"] = "restored_current_version"
                    elif action == "separate_tool":
                        tool = self._separate_tool(db, principal, manifest, resolution, base_conflict=item.get("conflict"))
                        outcome.update({"status": "restored_separate", "tool_id": tool.id})
                        canonical_to_tool[canonical] = tool.id
                    else:
                        outcome["status"] = "conflict_unresolved"
                counts[outcome["status"]] = counts.get(outcome["status"], 0) + 1
            except Exception as exc:
                outcome["status"] = "error"
                outcome["errors"] = [f"{type(exc).__name__}: {exc}"]
                counts["error"] = counts.get("error", 0) + 1
            results.append(outcome)
            op.progress = index + 1
            db.flush()
        collections_restored = self._restore_collections(db, principal, parsed.get("collections") or [], canonical_to_tool)
        summary = {"total": len(parsed["tools"]), "counts": counts, "collections_restored": collections_restored}
        self._finish(db, op, status="completed", result=summary)
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.restore",
            resource_type="tool_backup",
            resource_id=backup.id,
            details={"summary": summary, "operation_id": op.id},
        )
        return {
            "preview": False,
            "backup": self.serialize_backup(backup),
            "operation_id": op.id,
            "summary": summary,
            "items": results,
        }

    def _restore_history_versions(self, db: Session, principal: Principal, tool: ToolRegistryRecord, manifest: dict[str, Any]) -> int:
        restored = 0
        for entry in manifest.get("version_history") or []:
            version = str(entry.get("version") or "")
            if not version:
                continue
            exists = db.scalar(select(ToolVersion).where(ToolVersion.tool_id == tool.id, ToolVersion.version == version))
            if exists is None:
                db.add(
                    ToolVersion(
                        tenant_id=principal.tenant_id,
                        tool_id=tool.id,
                        version=version,
                        changelog=str(entry.get("changelog") or "Restored historical version."),
                        source_code=entry.get("source_code"),
                        code_hash=str(entry.get("code_hash") or ""),
                        input_schema=entry.get("input_schema") or {},
                        output_schema=entry.get("output_schema") or {},
                        source_revision=str(entry.get("source_revision") or ""),
                        manifest=entry.get("manifest") or {},
                        dependencies=entry.get("dependencies") or [],
                        compatibility=entry.get("compatibility") or {},
                        integrity_hash=str(entry.get("integrity_hash") or ""),
                        is_active=False,
                        created_by=principal.actor_id,
                    )
                )
                restored += 1
        db.flush()
        return restored

    def _activate_version(self, db: Session, principal: Principal, tool: ToolRegistryRecord, version: str) -> None:
        self.registry.rollback_version(db, principal=principal, tool_id=tool.id, target_version=version)
        tool.trust_status = TrustStatus.UNTRUSTED.value
        tool.execution_status = "not_verified"
        tool.lifecycle_status = "active"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.version_restore",
            resource_type="tool",
            resource_id=tool.id,
            details={"version": version, "requires_new_approval": True},
        )
        db.flush()

    def _restore_collections(
        self,
        db: Session,
        principal: Principal,
        collections: list[dict[str, Any]],
        canonical_to_tool: dict[str, str],
    ) -> int:
        restored = 0
        for entry in collections:
            if entry.get("is_system"):
                continue
            name = str(entry.get("name") or "").strip()[:160]
            if len(name) < 2:
                continue
            collection = db.scalar(
                select(ToolCollection).where(ToolCollection.tenant_id == principal.tenant_id, ToolCollection.name == name)
            )
            if collection is None:
                collection = ToolCollection(
                    tenant_id=principal.tenant_id,
                    name=name,
                    description=str(entry.get("description") or "")[:2000],
                    is_system=False,
                    filter_json={},
                    created_by=principal.actor_id,
                )
                db.add(collection)
                db.flush()
                restored += 1
            if collection.is_system:
                continue
            for canonical in entry.get("tools") or []:
                tool_id = canonical_to_tool.get(canonical)
                if tool_id:
                    self._add_to_collection_internal(db, principal, collection.id, tool_id)
        return restored

    # ---------------------------------------------------------------- versions
    def list_versions(self, db: Session, principal: Principal, tool_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        tool = self._tool(db, principal, tool_id)
        versions = list(
            db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()))
        )
        return {
            "tool_id": tool.id,
            "canonical_id": tool.canonical_id,
            "current_version": tool.version,
            "versions": [
                {
                    "id": version.id,
                    "version": version.version,
                    "changelog": version.changelog,
                    "source_revision": version.source_revision,
                    "code_hash": version.code_hash,
                    "integrity_hash": version.integrity_hash,
                    "input_schema": version.input_schema,
                    "output_schema": version.output_schema,
                    "dependencies": version.dependencies or [],
                    "compatibility": version.compatibility or {},
                    "is_active": version.is_active,
                    "has_source": bool(version.source_code),
                    "created_by": version.created_by,
                    "created_at": version.created_at.isoformat() if version.created_at else None,
                }
                for version in versions
            ],
        }

    def compare_versions(self, db: Session, principal: Principal, tool_id: str, version_a: str, version_b: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        tool = self._tool(db, principal, tool_id)
        rows = list(db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id)))
        left = next((row for row in rows if row.version == version_a), None)
        right = next((row for row in rows if row.version == version_b), None)
        if left is None or right is None:
            raise NotFoundError("One or both requested versions were not found.")
        return {
            "tool_id": tool.id,
            "canonical_id": tool.canonical_id,
            "from": self._version_comparison(tool, left),
            "to": self._version_comparison(tool, right),
            "differences": {
                "source_changed": left.code_hash != right.code_hash,
                "schema_changed": left.input_schema != right.input_schema or left.output_schema != right.output_schema,
                "dependencies_changed": (left.dependencies or []) != (right.dependencies or []),
                "compatibility_changed": (left.compatibility or {}) != (right.compatibility or {}),
                "integrity_changed": left.integrity_hash != right.integrity_hash,
            },
            "compatible": left.input_schema == right.input_schema,
        }

    def _version_comparison(self, tool: ToolRegistryRecord, version: ToolVersion) -> dict[str, Any]:
        return {
            "version": version.version,
            "changelog": version.changelog,
            "source_revision": version.source_revision,
            "code_hash": version.code_hash,
            "integrity_hash": version.integrity_hash,
            "input_schema": version.input_schema,
            "output_schema": version.output_schema,
            "dependencies": version.dependencies or [],
            "compatibility": version.compatibility or {},
            "is_active": version.is_active,
            "created_at": version.created_at.isoformat() if version.created_at else None,
        }

    def restore_version(self, db: Session, principal: Principal, tool_id: str, version: str) -> dict[str, Any]:
        require_scope(principal, "tools:restore")
        tool = self._tool(db, principal, tool_id)
        self._activate_version(db, principal, tool, version)
        return self.serialize_tool(db, tool, detail=True)

    # ------------------------------------------------------- security/lifecycle
    def approve_tool(self, db: Session, principal: Principal, tool_id: str, *, note: str = "") -> dict[str, Any]:
        require_scope(principal, "tools:approve")
        tool = self._tool(db, principal, tool_id)
        if tool.lifecycle_status == "archived" or tool.is_revoked:
            raise SecurityViolationError("Archived or revoked tools cannot be approved.")
        tool.trust_status = TrustStatus.APPROVED.value
        tool.execution_status = "enabled"
        tool.test_status = "approved"
        tool.security_status = "reviewed"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.approve_import",
            resource_type="tool",
            resource_id=tool.id,
            details={"note": note[:1000], "execution_enabled": True},
        )
        db.flush()
        return self.serialize_tool(db, tool)

    def enable_execution(self, db: Session, principal: Principal, tool_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:enable")
        tool = self._tool(db, principal, tool_id)
        if tool.trust_status not in {TrustStatus.APPROVED.value, TrustStatus.VERIFIED.value}:
            raise SecurityViolationError("Only APPROVED or VERIFIED tools can have execution enabled.")
        if tool.lifecycle_status in {"archived", "deprecated", "missing"} or tool.is_revoked:
            raise SecurityViolationError("Archived, deprecated, missing or revoked tools cannot be executed.")
        tool.execution_status = "enabled"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.enable_execution",
            resource_type="tool",
            resource_id=tool.id,
        )
        db.flush()
        return self.serialize_tool(db, tool)

    def deprecate_tool(self, db: Session, principal: Principal, tool_id: str, reason: str = "") -> dict[str, Any]:
        require_scope(principal, "tools:manage")
        tool = self._tool(db, principal, tool_id)
        tool.lifecycle_status = "deprecated"
        tool.deprecated_at = utc_now()
        tool.execution_status = "disabled"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.deprecate",
            resource_type="tool",
            resource_id=tool.id,
            details={"reason": reason[:1000]},
        )
        db.flush()
        return self.serialize_tool(db, tool)

    def archive_tool(self, db: Session, principal: Principal, tool_id: str, reason: str = "") -> dict[str, Any]:
        require_scope(principal, "tools:manage")
        tool = self._tool(db, principal, tool_id)
        tool.lifecycle_status = "archived"
        tool.deprecated_at = utc_now()
        tool.execution_status = "disabled"
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.archive",
            resource_type="tool",
            resource_id=tool.id,
            details={"reason": reason[:1000], "versions_preserved": True},
        )
        db.flush()
        return self.serialize_tool(db, tool)

    def delete_tool(self, db: Session, principal: Principal, tool_id: str, *, confirm: str) -> dict[str, Any]:
        require_scope(principal, "tools:delete")
        tool = self._tool(db, principal, tool_id)
        if confirm != "DELETE":
            raise ValidationFailureError("Tool deletion requires confirm='DELETE'.")
        tool.is_revoked = True
        tool.lifecycle_status = "archived"
        tool.execution_status = "disabled"
        tool.trust_status = TrustStatus.REVOKED.value
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.delete",
            resource_type="tool",
            resource_id=tool.id,
            details={"soft_delete": True, "versions_preserved": True},
        )
        db.flush()
        return {"id": tool.id, "deleted": True, "soft_delete": True, "versions_preserved": True}

    def security_review(self, db: Session, principal: Principal, tool_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        tool = self._tool(db, principal, tool_id)
        version = self._active_version(db, tool)
        source = version.source_code if version else None
        static = analyze_python_code(source, require_run_entrypoint=False).to_dict() if source else None
        data = self.serialize_tool(db, tool)
        data.update(
            {
                "static_analysis": static,
                "secret_detected": contains_secret(source),
                "suspicious_markers": suspicious_markers(source),
                "source_preview": (source or "")[:20_000],
                "source_available": bool(source),
                "license_spdx": (self._version_manifest(tool, version).get("license_spdx") if version else "UNLICENSED"),
                "source_export_allowed": bool(self._version_manifest(tool, version).get("source_export_allowed")) if version else False,
            }
        )
        return data

    # --------------------------------------------------------- list/dashboard
    def list_tools(
        self,
        db: Session,
        principal: Principal,
        *,
        q: str = "",
        source: str | None = None,
        lifecycle: str | None = None,
        trust_status: str | None = None,
        collection_id: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        page = max(1, page)
        page_size = min(max(1, page_size), 200)
        if collection_id:
            collection = self._collection(db, principal, collection_id)
            all_tools = self._collection_tools(db, collection)
        else:
            all_tools = list(
                db.scalars(
                    select(ToolRegistryRecord)
                    .where(ToolRegistryRecord.tenant_id == principal.tenant_id)
                    .order_by(ToolRegistryRecord.updated_at.desc(), ToolRegistryRecord.name)
                )
            )
        if q.strip():
            needle = q.strip().lower()
            all_tools = [
                tool
                for tool in all_tools
                if needle in f"{tool.namespace}.{tool.name} {tool.description} {' '.join(tool.tags or [])}".lower()
            ]
        if source:
            all_tools = [tool for tool in all_tools if tool.source == source]
        if lifecycle:
            all_tools = [tool for tool in all_tools if tool.lifecycle_status == lifecycle]
        if trust_status:
            all_tools = [tool for tool in all_tools if tool.trust_status == trust_status]
        total = len(all_tools)
        start = (page - 1) * page_size
        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": [self.serialize_tool(db, tool) for tool in all_tools[start : start + page_size]],
        }

    def summary(self, db: Session, principal: Principal) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        tenant = principal.tenant_id
        tool_count = db.scalar(
            select(func.count(ToolRegistryRecord.id)).where(
                ToolRegistryRecord.tenant_id == tenant, ToolRegistryRecord.is_benchmark.is_(False)
            )
        ) or 0
        imported = db.scalar(
            select(func.count(ToolRegistryRecord.id)).where(
                ToolRegistryRecord.tenant_id == tenant,
                ToolRegistryRecord.source.in_([ToolSource.IMPORTED.value, ToolSource.EXTERNAL_MCP.value, ToolSource.AGENT_GENERATED.value]),
                ToolRegistryRecord.is_benchmark.is_(False),
            )
        ) or 0
        executions = db.scalar(select(func.count(ToolExecution.id)).where(ToolExecution.tenant_id == tenant)) or 0
        version_count = db.scalar(select(func.count(ToolVersion.id)).where(ToolVersion.tenant_id == tenant)) or 0
        collection_count = db.scalar(select(func.count(ToolCollection.id)).where(ToolCollection.tenant_id == tenant)) or 0
        backup_count = db.scalar(select(func.count(ToolBackup.id)).where(ToolBackup.tenant_id == tenant)) or 0
        operations = db.scalar(select(func.count(ToolOperation.id)).where(ToolOperation.tenant_id == tenant)) or 0
        latest_backup = db.scalar(
            select(ToolBackup).where(ToolBackup.tenant_id == tenant).order_by(ToolBackup.created_at.desc()).limit(1)
        )
        return {
            "tools": int(tool_count),
            "imported_or_external_tools": int(imported),
            "native_or_other_tools": int(tool_count) - int(imported),
            "tool_versions": int(version_count),
            "collections": int(collection_count),
            "operations": int(operations),
            "executions": int(executions),
            "backups": int(backup_count),
            "latest_backup": self.serialize_backup(latest_backup) if latest_backup else None,
            "storage": self.storage_usage(db, principal),
        }

    def storage_usage(self, db: Session, principal: Principal) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        source_bytes = db.scalar(
            select(func.coalesce(func.sum(func.length(ToolVersion.source_code)), 0)).where(
                ToolVersion.tenant_id == principal.tenant_id
            )
        ) or 0
        return {
            "artifact_storage": self.storage.usage(),
            "database_source_bytes": int(source_bytes),
            "backend": "local_artifact_storage",
            "note": "Packages and backups are stored outside database records.",
        }

    def list_executions(self, db: Session, principal: Principal, limit: int = 100) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        rows = list(
            db.execute(
                select(ToolExecution, ToolRegistryRecord)
                .join(ToolRegistryRecord, ToolRegistryRecord.id == ToolExecution.tool_id)
                .where(ToolExecution.tenant_id == principal.tenant_id)
                .order_by(ToolExecution.started_at.desc())
                .limit(min(max(limit, 1), 500))
            )
        )
        return [
            {
                "id": execution.id,
                "tool_id": execution.tool_id,
                "tool": f"{tool.namespace}.{tool.name}",
                "status": execution.status,
                "sandbox_mode": execution.sandbox_mode,
                "duration_ms": execution.duration_ms,
                "started_at": execution.started_at.isoformat() if execution.started_at else None,
                "finished_at": execution.finished_at.isoformat() if execution.finished_at else None,
                "error_message": execution.error_message,
            }
            for execution, tool in rows
        ]

    def list_operations(self, db: Session, principal: Principal, *, limit: int = 100) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        rows = db.scalars(
            select(ToolOperation)
            .where(ToolOperation.tenant_id == principal.tenant_id)
            .order_by(ToolOperation.created_at.desc())
            .limit(min(max(limit, 1), 500))
        )
        return [self._serialize_operation(row) for row in rows]

    def get_operation(self, db: Session, principal: Principal, operation_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        op = db.get(ToolOperation, operation_id)
        if op is None:
            raise NotFoundError(f"Operation '{operation_id}' not found.")
        require_tenant_match(principal, op.tenant_id)
        return self._serialize_operation(op)

    def cancel_operation(self, db: Session, principal: Principal, operation_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:manage")
        op = db.get(ToolOperation, operation_id)
        if op is None:
            raise NotFoundError(f"Operation '{operation_id}' not found.")
        require_tenant_match(principal, op.tenant_id)
        if op.status not in {"queued", "running"}:
            raise ConflictError("Only queued or running operations can be cancelled.")
        op.status = "cancelled"
        op.finished_at = utc_now()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.operation_cancel",
            resource_type="tool_operation",
            resource_id=op.id,
        )
        db.flush()
        return self._serialize_operation(op)

    def recover_stale_operations(self, db: Session, principal: Principal, *, older_than_minutes: int = 30) -> dict[str, Any]:
        require_scope(principal, "tools:manage")
        cutoff = utc_now() - timedelta(minutes=max(1, older_than_minutes))
        rows = list(
            db.scalars(
                select(ToolOperation).where(
                    ToolOperation.tenant_id == principal.tenant_id,
                    ToolOperation.status == "running",
                    ToolOperation.created_at < cutoff,
                )
            )
        )
        for op in rows:
            op.status = "failed"
            op.error_message = "Interrupted operation marked failed. Retry is safe; no force-push is used."
            op.finished_at = utc_now()
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="tool.operation_recover",
                resource_type="tool_operation",
                resource_id=op.id,
                details={"previous_status": "running"},
            )
        db.flush()
        return {"recovered": len(rows), "operation_ids": [op.id for op in rows]}

    # -------------------------------------------------------------------- MCP
    async def import_from_mcp(self, db: Session, principal: Principal, connection_id: str) -> dict[str, Any]:
        require_scope(principal, "tools:import")
        op = self._start_operation(
            db,
            principal,
            "mcp_import",
            "mcp",
            "Collect tools from an MCP server.",
            details={"connection_id": connection_id},
        )
        try:
            result = await self.federation.discover_remote_tools(db, principal=principal, connection_id=connection_id)
            self.ensure_system_collections(db, principal.tenant_id)
            counts = {
                "discovered": result.get("tools_count", 0),
                "newly_imported": len(result.get("newly_imported") or []),
                "missing_marked": len(result.get("missing_tools") or []),
            }
            self._finish(db, op, status="completed", result=counts)
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="tool.mcp_import",
                resource_type="mcp_connection",
                resource_id=connection_id,
                details=counts,
            )
            return {**result, "operation_id": op.id}
        except Exception as exc:
            self._finish(db, op, status="failed", error=f"{type(exc).__name__}: {exc}")
            raise
