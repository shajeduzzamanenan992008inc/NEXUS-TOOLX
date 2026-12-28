"""Engine #19 — Universal Tool Discovery Engine.

Real SQL-backed search, category filtering, scope isolation, ranking, and
capability recommendation over personal, project, and global registries.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from core.types import TOOL_CATEGORIES, Principal, RegistryScope, UserRole
from execution.permissions.rbac import require_role
from registry.registries import global_eligibility_clause, registry_of
from storage.models import ToolRegistryRecord

_RESTRICTED_SCOPES = {RegistryScope.TEMPORARY.value, RegistryScope.QUARANTINE.value}


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 2]


def _visibility_for(principal: Principal) -> Any:
    """Own private tools plus publicly available Global Registry tools only.

    Temporary Registry and Quarantine Registry tools never appear in normal discovery.
    """
    own_private = and_(
        ToolRegistryRecord.tenant_id == principal.tenant_id,
        ToolRegistryRecord.registry_scope.in_([RegistryScope.PERSONAL.value, RegistryScope.PROJECT.value]),
    )
    return or_(own_private, global_eligibility_clause())


class UniversalToolDiscoveryEngine:
    """Discovers and ranks tools strictly honoring tenant/scope isolation."""

    def search(
        self,
        db: Session,
        *,
        principal: Principal,
        query: str = "",
        category: str | None = None,
        scope: str | None = None,
        trust_status: str | None = None,
        include_benchmark: bool = False,
        include_revoked: bool = False,
        provider: str | None = None,
        family: str | None = None,
        artifact_format: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)

        # Tenant isolation: own private tools plus publicly available Global Registry tools.
        if scope in _RESTRICTED_SCOPES:
            require_role(principal, {UserRole.ADMIN, UserRole.OPERATOR})
            visibility = ToolRegistryRecord.tenant_id == principal.tenant_id
        else:
            visibility = _visibility_for(principal)
        filters = [visibility]
        if category:
            filters.append(ToolRegistryRecord.category == category)
        if scope:
            filters.append(ToolRegistryRecord.registry_scope == scope)
        if trust_status:
            filters.append(ToolRegistryRecord.trust_status == trust_status)
        if not include_benchmark:
            filters.append(ToolRegistryRecord.is_benchmark.is_(False))
        if not include_revoked:
            filters.append(ToolRegistryRecord.is_revoked.is_(False))

        if query.strip():
            tokens = _tokenize(query)[:6]
            for tok in tokens:
                like = f"%{tok}%"
                filters.append(
                    or_(
                        func.lower(ToolRegistryRecord.name).like(like),
                        func.lower(ToolRegistryRecord.namespace).like(like),
                        func.lower(ToolRegistryRecord.description).like(like),
                        func.lower(ToolRegistryRecord.category).like(like),
                    )
                )

        tag_filters = {
            key: value.strip().lower()
            for key, value in (("provider", provider), ("family", family), ("format", artifact_format))
            if value and value.strip()
        }
        stmt = (
            select(ToolRegistryRecord)
            .where(*filters)
            .order_by(
                ToolRegistryRecord.is_benchmark.asc(),
                ToolRegistryRecord.usage_count.desc(),
                ToolRegistryRecord.updated_at.desc(),
            )
        )
        if tag_filters:
            candidates = list(db.scalars(stmt.limit(10000)))
            matched = [
                tool
                for tool in candidates
                if all(
                    f"{key}:{value}" in {str(tag).strip().lower() for tag in (tool.tags or [])}
                    for key, value in tag_filters.items()
                )
            ]
            total = len(matched)
            items = matched[(page - 1) * page_size : page * page_size]
        else:
            total = db.scalar(select(func.count(ToolRegistryRecord.id)).where(*filters)) or 0
            items = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)))

        return {
            "total": int(total),
            "page": page,
            "page_size": page_size,
            "items": [self.serialize(t) for t in items],
        }

    def recommend(self, db: Session, *, principal: Principal, intent: str, limit: int = 5) -> list[dict[str, Any]]:
        """Score non-benchmark visible tools against a task intent description."""
        tokens = set(_tokenize(intent))
        visibility = _visibility_for(principal)
        candidates = list(
            db.scalars(
                select(ToolRegistryRecord)
                .where(
                    visibility,
                    ToolRegistryRecord.is_benchmark.is_(False),
                    ToolRegistryRecord.is_revoked.is_(False),
                )
                .limit(500)
            )
        )
        scored: list[tuple[float, ToolRegistryRecord]] = []
        for tool in candidates:
            haystack = set(_tokenize(f"{tool.namespace} {tool.name} {tool.description} {tool.category} {' '.join(tool.tags or [])}"))
            overlap = len(tokens & haystack)
            if overlap == 0 and tokens:
                continue
            trust_bonus = {"APPROVED": 2.0, "VERIFIED": 1.5, "TESTED": 1.0, "ANALYZED": 0.5}.get(tool.trust_status, 0.0)
            score = round(overlap * 3.0 + trust_bonus + min(tool.usage_count * 0.05, 1.0), 3)
            scored.append((score, tool))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [{**self.serialize(t), "relevance_score": s} for s, t in scored[:limit]]

    def category_summary(self, db: Session, *, principal: Principal, include_benchmark: bool = False) -> list[dict[str, Any]]:
        visibility = _visibility_for(principal)
        filters = [visibility]
        if not include_benchmark:
            filters.append(ToolRegistryRecord.is_benchmark.is_(False))
        rows = db.execute(
            select(ToolRegistryRecord.category, func.count(ToolRegistryRecord.id))
            .where(*filters)
            .group_by(ToolRegistryRecord.category)
        ).all()
        counts = {cat: int(cnt) for cat, cnt in rows}
        return [{"category": cat, "count": counts.get(cat, 0)} for cat in TOOL_CATEGORIES]

    @staticmethod
    def serialize(tool: ToolRegistryRecord) -> dict[str, Any]:
        return {
            "id": tool.id,
            "tenant_id": tool.tenant_id,
            "project_id": tool.project_id,
            "registry_scope": tool.registry_scope,
            "registry": registry_of(tool),
            "namespace": tool.namespace,
            "name": tool.name,
            "full_name": f"{tool.namespace}.{tool.name}",
            "description": tool.description,
            "category": tool.category,
            "source": tool.source,
            "creator": tool.creator,
            "version": tool.version,
            "trust_status": tool.trust_status,
            "security_status": tool.security_status,
            "test_status": tool.test_status,
            "is_revoked": tool.is_revoked,
            "is_benchmark": tool.is_benchmark,
            "input_schema": tool.input_schema,
            "output_schema": tool.output_schema,
            "compatibility": tool.compatibility,
            "tags": tool.tags or [],
            "usage_count": tool.usage_count,
            "error_count": tool.error_count,
            "avg_latency_ms": tool.avg_latency_ms,
            "canonical_id": tool.canonical_id,
            "execution_status": tool.execution_status,
            "lifecycle_status": tool.lifecycle_status,
            "deprecated_at": tool.deprecated_at.isoformat() if tool.deprecated_at else None,
            "source_repository": tool.source_repository,
            "source_mcp_server": tool.source_mcp_server,
            "original_tool_id": tool.original_tool_id,
            "runtime_requirements": tool.runtime_requirements or {},
            "risk_level": next(
                (str(tag).split(":", 1)[1] for tag in (tool.tags or []) if str(tag).startswith("risk:")),
                None,
            ),
            "providers": sorted(
                str(tag).split(":", 1)[1] for tag in (tool.tags or []) if str(tag).startswith("provider:")
            ),
            "family": next(
                (str(tag).split(":", 1)[1] for tag in (tool.tags or []) if str(tag).startswith("family:")),
                None,
            ),
            "artifact_formats": sorted(
                str(tag).split(":", 1)[1] for tag in (tool.tags or []) if str(tag).startswith("format:")
            ),
            "created_at": tool.created_at.isoformat() if tool.created_at else None,
            "updated_at": tool.updated_at.isoformat() if tool.updated_at else None,
        }
