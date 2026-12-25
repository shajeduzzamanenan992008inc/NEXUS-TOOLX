"""Engine #8 — Knowledge Graph Engine.

Stores typed tenant-isolated entities and weighted evidence-backed relationships,
supports bounded BFS traversal, and flags contradictory relationships.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from core.types import Principal
from execution.permissions.rbac import require_scope, require_tenant_match
from storage.models import KnowledgeEntity, KnowledgeRelationship

_OPPOSITE_RELATIONS = {
    ("supports", "contradicts"),
    ("contradicts", "supports"),
    ("enables", "blocks"),
    ("blocks", "enables"),
    ("compatible_with", "incompatible_with"),
    ("incompatible_with", "compatible_with"),
}


class KnowledgeGraphEngine:
    """Persistent knowledge graph with provenance and bounded traversal."""

    def upsert_entity(
        self,
        db: Session,
        *,
        principal: Principal,
        entity_type: str,
        name: str,
        description: str = "",
        properties: dict[str, Any] | None = None,
        confidence: float = 0.8,
        source: str = "",
    ) -> KnowledgeEntity:
        require_scope(principal, "knowledge:write")
        entity = db.scalar(
            select(KnowledgeEntity).where(
                KnowledgeEntity.tenant_id == principal.tenant_id,
                KnowledgeEntity.entity_type == entity_type.strip(),
                KnowledgeEntity.name == name.strip(),
            )
        )
        if entity is None:
            entity = KnowledgeEntity(
                tenant_id=principal.tenant_id,
                project_id=principal.project_id,
                entity_type=entity_type.strip(),
                name=name.strip(),
                description=description,
                properties=properties or {},
                confidence=max(0.0, min(1.0, confidence)),
                source=source,
            )
            db.add(entity)
        else:
            if description:
                entity.description = description
            if properties:
                entity.properties = {**(entity.properties or {}), **properties}
            entity.confidence = max(0.0, min(1.0, confidence))
            if source:
                entity.source = source
        db.flush()
        return entity

    def link_entities(
        self,
        db: Session,
        *,
        principal: Principal,
        source_id: str,
        target_id: str,
        relation_type: str,
        weight: float = 1.0,
        confidence: float = 0.8,
        evidence: str = "",
    ) -> dict[str, Any]:
        require_scope(principal, "knowledge:write")
        src = db.get(KnowledgeEntity, source_id)
        tgt = db.get(KnowledgeEntity, target_id)
        if src is None or tgt is None:
            raise NotFoundError("Both source and target entities must exist.")
        require_tenant_match(principal, src.tenant_id)
        require_tenant_match(principal, tgt.tenant_id)

        rel_type = relation_type.strip().lower()
        existing = list(
            db.scalars(
                select(KnowledgeRelationship).where(
                    KnowledgeRelationship.tenant_id == principal.tenant_id,
                    KnowledgeRelationship.source_id == source_id,
                    KnowledgeRelationship.target_id == target_id,
                )
            )
        )
        contradictions = [
            e.id for e in existing if (e.relation_type, rel_type) in _OPPOSITE_RELATIONS
        ]

        rel = KnowledgeRelationship(
            tenant_id=principal.tenant_id,
            source_id=source_id,
            target_id=target_id,
            relation_type=rel_type,
            weight=weight,
            confidence=max(0.0, min(1.0, confidence)),
            evidence=evidence,
        )
        db.add(rel)
        db.flush()
        return {
            "id": rel.id,
            "source_id": rel.source_id,
            "target_id": rel.target_id,
            "relation_type": rel.relation_type,
            "weight": rel.weight,
            "confidence": rel.confidence,
            "evidence": rel.evidence,
            "contradicting_relationship_ids": contradictions,
        }

    def subgraph(
        self,
        db: Session,
        *,
        principal: Principal,
        root_entity_id: str | None = None,
        max_depth: int = 2,
        limit: int = 100,
    ) -> dict[str, Any]:
        require_scope(principal, "knowledge:read")
        if root_entity_id is None:
            nodes = list(
                db.scalars(
                    select(KnowledgeEntity)
                    .where(KnowledgeEntity.tenant_id == principal.tenant_id)
                    .order_by(KnowledgeEntity.updated_at.desc())
                    .limit(limit)
                )
            )
            node_ids = {n.id for n in nodes}
            edges = list(
                db.scalars(
                    select(KnowledgeRelationship)
                    .where(
                        KnowledgeRelationship.tenant_id == principal.tenant_id,
                        KnowledgeRelationship.source_id.in_(node_ids) if node_ids else False,
                    )
                    .limit(limit * 2)
                )
            ) if node_ids else []
            return {
                "nodes": [self.serialize_entity(n) for n in nodes],
                "edges": [self.serialize_rel(e) for e in edges if e.target_id in node_ids],
            }

        root = db.get(KnowledgeEntity, root_entity_id)
        if root is None:
            raise NotFoundError(f"Entity '{root_entity_id}' not found.")
        require_tenant_match(principal, root.tenant_id)

        max_depth = min(max(max_depth, 1), 4)
        visited: set[str] = {root.id}
        queue: deque[tuple[str, int]] = deque([(root.id, 0)])
        collected_edges: list[KnowledgeRelationship] = []

        while queue and len(visited) < limit:
            curr_id, depth = queue.popleft()
            if depth >= max_depth:
                continue
            rels = list(
                db.scalars(
                    select(KnowledgeRelationship).where(
                        KnowledgeRelationship.tenant_id == principal.tenant_id,
                        or_(
                            KnowledgeRelationship.source_id == curr_id,
                            KnowledgeRelationship.target_id == curr_id,
                        ),
                    )
                )
            )
            for rel in rels:
                collected_edges.append(rel)
                for nxt in (rel.source_id, rel.target_id):
                    if nxt not in visited and len(visited) < limit:
                        visited.add(nxt)
                        queue.append((nxt, depth + 1))

        nodes = list(db.scalars(select(KnowledgeEntity).where(KnowledgeEntity.id.in_(visited))))
        seen_edge: set[str] = set()
        unique_edges = []
        for e in collected_edges:
            if e.id not in seen_edge and e.source_id in visited and e.target_id in visited:
                seen_edge.add(e.id)
                unique_edges.append(self.serialize_rel(e))

        return {"nodes": [self.serialize_entity(n) for n in nodes], "edges": unique_edges}

    @staticmethod
    def serialize_entity(n: KnowledgeEntity) -> dict[str, Any]:
        return {
            "id": n.id,
            "entity_type": n.entity_type,
            "name": n.name,
            "description": n.description,
            "confidence": n.confidence,
            "source": n.source,
            "properties": n.properties or {},
        }

    @staticmethod
    def serialize_rel(e: KnowledgeRelationship) -> dict[str, Any]:
        return {
            "id": e.id,
            "source_id": e.source_id,
            "target_id": e.target_id,
            "relation_type": e.relation_type,
            "weight": e.weight,
            "confidence": e.confidence,
            "evidence": e.evidence,
        }
