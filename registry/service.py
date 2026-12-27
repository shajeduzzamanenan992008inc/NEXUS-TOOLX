"""Three-level Tool Registry Service (Personal / Project / Global Verified).

Never automatically promotes personal or project tools to the global registry.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError, ValidationFailureError
from core.types import TOOL_CATEGORIES, Principal, RegistryScope, ToolSource, TrustStatus, UserRole
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_role, require_scope, require_tenant_match
from registry.registries import RegistryStructureService
from storage.models import (
    ApprovalRequest,
    ToolDependency,
    ToolPermission,
    ToolProvenance,
    ToolRegistryRecord,
    ToolVersion,
)


def compute_dedup_hash(namespace: str, name: str, description: str, input_schema: dict[str, Any]) -> str:
    canonical = f"{namespace.strip().lower()}:{name.strip().lower()}:{description.strip().lower()}:{sorted(input_schema.get('properties', {}).keys())}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ToolRegistryService:
    """Manages ownership, namespaces, deduplication, versioning, approval, revocation, and rollback."""

    def register_tool(
        self,
        db: Session,
        *,
        principal: Principal,
        namespace: str,
        name: str,
        description: str,
        category: str,
        registry_scope: RegistryScope = RegistryScope.PERSONAL,
        source: ToolSource = ToolSource.IMPORTED,
        project_id: str | None = None,
        version: str = "1.0.0",
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        source_code: str | None = None,
        tags: list[str] | None = None,
        dependencies: list[dict[str, str]] | None = None,
        permissions: list[dict[str, str]] | None = None,
        license_spdx: str = "UNLICENSED",
        origin_ref: str = "",
        trust_status: TrustStatus = TrustStatus.UNTRUSTED,
        canonical_id: str | None = None,
        source_repository: str = "",
        source_mcp_server: str = "",
        original_tool_id: str = "",
        runtime_requirements: dict[str, Any] | None = None,
        source_revision: str = "",
    ) -> ToolRegistryRecord:
        require_scope(principal, "tools:create")
        if category not in TOOL_CATEGORIES:
            raise ValidationFailureError(f"Unknown category '{category}'. Must be one of the 25 supported categories.")

        # Direct registration only creates private tools. Tools enter the Global Registry only
        # through verified publication, and Temporary/Quarantine only through the registry service.
        if registry_scope in {RegistryScope.GLOBAL, RegistryScope.TEMPORARY, RegistryScope.QUARANTINE}:
            registry_scope = RegistryScope.PERSONAL

        in_schema = input_schema or {"type": "object", "properties": {}}
        out_schema = output_schema or {"type": "object"}
        dedup = compute_dedup_hash(namespace, name, description, in_schema)

        existing = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == principal.tenant_id,
                ToolRegistryRecord.registry_scope == registry_scope.value,
                ToolRegistryRecord.namespace == namespace,
                ToolRegistryRecord.name == name,
            )
        )
        if existing is not None:
            raise ConflictError(f"Tool '{namespace}.{name}' already exists in '{registry_scope.value}' registry.")

        code_hash = hashlib.sha256((source_code or "").encode("utf-8")).hexdigest() if source_code else dedup

        tool = ToolRegistryRecord(
            tenant_id=principal.tenant_id,
            project_id=project_id or principal.project_id,
            owner_user_id=principal.actor_id if principal.actor_type == "user" else None,
            registry_scope=registry_scope.value,
            namespace=namespace.strip(),
            name=name.strip(),
            description=description.strip(),
            category=category,
            source=source.value,
            creator=principal.actor_id,
            version=version,
            trust_status=trust_status.value,
            security_status="pending" if trust_status == TrustStatus.UNTRUSTED else "analyzed",
            test_status="pending",
            input_schema=in_schema,
            output_schema=out_schema,
            compatibility={"origin_ref": origin_ref} if origin_ref else {},
            tags=tags or [],
            dedup_hash=dedup,
            canonical_id=(canonical_id or f"{namespace}.{name}")[:320],
            source_repository=source_repository,
            source_mcp_server=source_mcp_server,
            original_tool_id=original_tool_id,
            runtime_requirements=runtime_requirements or {},
            execution_status="enabled" if trust_status == TrustStatus.APPROVED else "not_verified",
            lifecycle_status="active",
        )
        db.add(tool)
        db.flush()

        db.add(
            ToolVersion(
                tenant_id=principal.tenant_id,
                tool_id=tool.id,
                version=version,
                changelog="Initial registration.",
                source_code=source_code,
                code_hash=code_hash,
                input_schema=in_schema,
                output_schema=out_schema,
                source_revision=source_revision,
                integrity_hash=code_hash,
                manifest={
                    "canonical_id": canonical_id or f"{namespace}.{name}",
                    "namespace": namespace,
                    "name": name,
                    "version": version,
                    "source_type": source.value,
                },
                is_active=True,
                created_by=principal.actor_id,
            )
        )
        for dep in dependencies or []:
            db.add(
                ToolDependency(
                    tenant_id=principal.tenant_id,
                    tool_id=tool.id,
                    package_name=dep.get("package_name", ""),
                    version_spec=dep.get("version_spec", ""),
                    dep_type=dep.get("dep_type", "runtime"),
                    approved=False,
                )
            )
        for perm in permissions or []:
            db.add(
                ToolPermission(
                    tenant_id=principal.tenant_id,
                    tool_id=tool.id,
                    permission=perm.get("permission", "compute:pure"),
                    risk_level=perm.get("risk_level", "low"),
                    required_autonomy=perm.get("required_autonomy", "L2"),
                    justification=perm.get("justification", ""),
                )
            )
        db.add(
            ToolProvenance(
                tenant_id=principal.tenant_id,
                tool_id=tool.id,
                origin_type=source.value,
                origin_ref=origin_ref,
                license_spdx=license_spdx,
                author_identity=principal.actor_id,
                artifact_sha256=code_hash,
            )
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            actor_type=principal.actor_type,
            action="tool.register",
            resource_type="tool",
            resource_id=tool.id,
            details={"scope": registry_scope.value, "name": f"{namespace}.{name}", "category": category},
        )
        db.flush()
        return tool

    def add_version(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_id: str,
        version: str,
        changelog: str,
        source_code: str | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        source_revision: str = "",
        manifest: dict[str, Any] | None = None,
        dependencies: list[dict[str, Any]] | None = None,
        compatibility: dict[str, Any] | None = None,
        integrity_hash: str = "",
    ) -> ToolVersion:
        require_scope(principal, "tools:create")
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)

        for prev in db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id)):
            prev.is_active = False

        in_s = input_schema or tool.input_schema
        out_s = output_schema or tool.output_schema
        code_hash = hashlib.sha256((source_code or "").encode("utf-8")).hexdigest()
        ver = ToolVersion(
            tenant_id=principal.tenant_id,
            tool_id=tool.id,
            version=version,
            changelog=changelog,
            source_code=source_code,
            code_hash=code_hash,
            input_schema=in_s,
            output_schema=out_s,
            source_revision=source_revision,
            manifest=manifest or {},
            dependencies=dependencies or [],
            compatibility=compatibility or {},
            integrity_hash=integrity_hash or code_hash,
            is_active=True,
            created_by=principal.actor_id,
        )
        db.add(ver)
        tool.version = version
        tool.input_schema = in_s
        tool.output_schema = out_s
        tool.trust_status = TrustStatus.UNTRUSTED.value
        tool.test_status = "pending"
        if tool.registry_scope == RegistryScope.GLOBAL.value:
            # A published tool with a new version must be re-verified in the Temporary Registry.
            RegistryStructureService().on_new_version(db, tool)
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.version_added",
            resource_type="tool",
            resource_id=tool.id,
            details={"version": version},
        )
        db.flush()
        return ver

    def rollback_version(self, db: Session, *, principal: Principal, tool_id: str, target_version: str) -> ToolRegistryRecord:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR, UserRole.DEVELOPER})
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)

        versions = list(db.scalars(select(ToolVersion).where(ToolVersion.tool_id == tool.id)))
        target = next((v for v in versions if v.version == target_version), None)
        if target is None:
            raise NotFoundError(f"Version '{target_version}' not found for tool '{tool.name}'.")
        for v in versions:
            v.is_active = v.id == target.id
        tool.version = target.version
        tool.input_schema = target.input_schema
        tool.output_schema = target.output_schema
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.rollback",
            resource_type="tool",
            resource_id=tool.id,
            details={"target_version": target_version},
        )
        db.flush()
        return tool

    def request_global_promotion(self, db: Session, *, principal: Principal, tool_id: str, summary: str) -> ApprovalRequest:
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        if tool.trust_status not in {TrustStatus.VERIFIED.value, TrustStatus.APPROVED.value}:
            raise ValidationFailureError("Only VERIFIED or APPROVED tools can be submitted for global promotion.")
        RegistryStructureService().prepare_promotion(db, principal=principal, tool=tool)
        req = ApprovalRequest(
            tenant_id=principal.tenant_id,
            project_id=tool.project_id,
            requested_by=principal.actor_id,
            action_type="promote_tool_global",
            target_type="tool",
            target_id=tool.id,
            risk_level="medium",
            status="pending",
            summary=summary or f"Promote {tool.namespace}.{tool.name} to global verified registry",
            payload={"tool_id": tool.id, "version": tool.version},
        )
        db.add(req)
        db.flush()
        return req

    def revoke_tool(self, db: Session, *, principal: Principal, tool_id: str, reason: str = "") -> ToolRegistryRecord:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        tool.is_revoked = True
        tool.trust_status = TrustStatus.REVOKED.value
        RegistryStructureService().sync_revoked(db, tool=tool, reason=reason)
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="tool.revoke",
            resource_type="tool",
            resource_id=tool.id,
            details={"reason": reason},
        )
        db.flush()
        return tool

    def quarantine_tool(self, db: Session, *, principal: Principal, tool_id: str, reason: str = "") -> ToolRegistryRecord:
        require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
        tool = db.get(ToolRegistryRecord, tool_id)
        if tool is None:
            raise NotFoundError(f"Tool '{tool_id}' not found.")
        require_tenant_match(principal, tool.tenant_id)
        RegistryStructureService().quarantine(
            db, principal=principal, tool_id=tool_id, category="failed", reason=reason
        )
        db.refresh(tool)
        return tool

    def find_duplicates(self, db: Session, tenant_id: str) -> list[dict[str, Any]]:
        """Find duplicate tools using dedup_hash and semantic similarity.

        Uses stable identity (namespace + name), source identity, input/output schema,
        capability, semantic similarity, and functional equivalence to detect duplicates.
        """
        # First, find exact dedup_hash matches
        rows = db.execute(
            select(ToolRegistryRecord.dedup_hash, func.count(ToolRegistryRecord.id))
            .where(ToolRegistryRecord.tenant_id == tenant_id, ToolRegistryRecord.dedup_hash != "")
            .group_by(ToolRegistryRecord.dedup_hash)
            .having(func.count(ToolRegistryRecord.id) > 1)
        ).all()
        duplicates: list[dict[str, Any]] = []
        for dhash, cnt in rows:
            tools = list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == tenant_id,
                        ToolRegistryRecord.dedup_hash == dhash,
                    )
                )
            )
            duplicates.append(
                {
                    "dedup_hash": dhash,
                    "count": cnt,
                    "tools": [{"id": t.id, "name": f"{t.namespace}.{t.name}", "scope": t.registry_scope} for t in tools],
                }
            )

        # Additional semantic similarity check: same name but different namespace/description
        # could indicate different functionality; same output schema with different input could
        # indicate wrapper implementations. We check for tools with the same name but different
        # namespace that might be semantically equivalent.
        same_name = db.execute(
            select(ToolRegistryRecord.namespace, ToolRegistryRecord.name, func.count(ToolRegistryRecord.id))
            .where(ToolRegistryRecord.tenant_id == tenant_id)
            .group_by(ToolRegistryRecord.namespace, ToolRegistryRecord.name)
            .having(func.count(ToolRegistryRecord.id) > 1)
        ).all()

        for ns, name, cnt in same_name:
            tools = list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == tenant_id,
                        ToolRegistryRecord.namespace == ns,
                        ToolRegistryRecord.name == name,
                    )
                )
            )
            # Check if these are truly different tools (different function) or duplicates
            has_different_description = len(set(t.description for t in tools)) > 1
            has_different_input_schema = len(set(str(t.input_schema) for t in tools)) > 1
            has_different_output_schema = len(set(str(t.output_schema) for t in tools)) > 1

            if has_different_description or has_different_input_schema or has_different_output_schema:
                # Same name but different function - not automatically a duplicate per directive rules
                # but we document it for review
                duplicates.append(
                    {
                        "type": "same_name_different_function",
                        "name": f"{ns}.{name}",
                        "count": cnt,
                        "tools": [{"id": t.id, "namespace": t.namespace, "description": t.description[:50]} for t in tools],
                        "note": "Same name but different function - review required per directive rules",
                    }
                )
            else:
                # Same name, same description - likely a duplicate
                duplicates.append(
                    {
                        "type": "same_name_duplicate",
                        "name": f"{ns}.{name}",
                        "count": cnt,
                        "tools": [{"id": t.id, "namespace": t.namespace, "scope": t.registry_scope} for t in tools],
                    }
                )

        # Check for semantic duplicates: different names but equivalent functionality
        # by comparing input/output schemas. This is a simplified check.
        all_tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(ToolRegistryRecord.tenant_id == tenant_id)
            )
        ).filter(lambda t: t.dedup_hash != "" and t.input_schema and t.output_schema)

        # Group tools by capability similarity (same input schema structure)
        schema_groups: dict[str, list[Any]] = {}
        for tool in all_tools:
            schema_key = str(tool.input_schema.get('properties', {}))
            if schema_key not in schema_groups:
                schema_groups[schema_key] = []
            schema_groups[schema_key].append(tool)

        for _schema_key, group in schema_groups.items():
            if len(group) > 1:
                # Same input schema structure - check if they're truly different
                descriptions = set(t.description for t in group)
                if len(descriptions) > 1:
                    # Different descriptions with same input schema - potential semantic duplicates
                    duplicates.append(
                        {
                            "type": "semantic_duplicate",
                            "description": f"Tools with similar input schema ({len(group)} found)",
                            "count": len(group),
                            "tools": [{"id": t.id, "name": f"{t.namespace}.{t.name}", "description": t.description[:50]} for t in group],
                            "note": "Same input schema structure but different descriptions - semantic similarity detected",
                        }
                    )

        return duplicates
