"""Engine #7 — Persistent Memory Engine.

Supports working, episodic, semantic, procedural, project, agent, tool, and
research memory with secret-blocking, tenant isolation, version history,
contradiction flags, expiration/retention, and cosine-similarity retrieval.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import NotFoundError, SecurityViolationError, ValidationFailureError
from core.types import MemoryCategory, Principal, utc_now
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import require_scope, require_tenant_match
from storage.models import MemoryRecord, MemoryVersion

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{25,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"nx_[A-Za-z0-9\-_]{30,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(password|secret|api_key)\s*[:=]\s*['\"]?[^\s'\"]{8,}"),
)

_EMBED_DIM = 128


def compute_local_embedding(text: str, dim: int = _EMBED_DIM) -> list[float]:
    """Deterministic feature-hashing bag-of-tokens embedding for offline vector search.

    Honest label: lexical hashed embedding (not a neural transformer embedding).
    """
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        return vec
    for tok in tokens:
        h = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(h[:2], "big") % dim
        sign = 1.0 if (h[2] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 5) for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def contains_secret(text: str) -> bool:
    return any(pat.search(text) for pat in _SECRET_PATTERNS)


class PersistentMemoryEngine:
    """Permission-controlled persistent memory across all 8 categories."""

    def create_memory(
        self,
        db: Session,
        *,
        principal: Principal,
        category: MemoryCategory,
        title: str,
        content: str,
        source: str = "",
        confidence: float = 0.7,
        project_id: str | None = None,
        agent_id: str | None = None,
        tool_id: str | None = None,
        tags: list[str] | None = None,
        ttl_hours: int | None = None,
        contradicts_id: str | None = None,
    ) -> MemoryRecord:
        require_scope(principal, "memory:write")
        if contains_secret(content) or contains_secret(title):
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="high",
                event_type="memory_secret_blocked",
                actor_id=principal.actor_id,
                target="memory_records",
                message="Blocked attempt to store secret/credential pattern in ordinary memory.",
            )
            raise SecurityViolationError("Refused to store potential secret or credential inside memory.")
        if not (0.0 <= confidence <= 1.0):
            raise ValidationFailureError("confidence must be between 0.0 and 1.0.")

        expires_at = utc_now() + timedelta(hours=ttl_hours) if ttl_hours and ttl_hours > 0 else None
        embedding = compute_local_embedding(f"{title} {content} {' '.join(tags or [])}")

        record = MemoryRecord(
            tenant_id=principal.tenant_id,
            project_id=project_id or principal.project_id,
            agent_id=agent_id,
            tool_id=tool_id,
            category=category.value,
            title=title.strip()[:240],
            content=content.strip(),
            source=source.strip(),
            confidence=confidence,
            version=1,
            embedding_json=embedding,
            tags=tags or [],
            contradicts_id=contradicts_id,
            expires_at=expires_at,
        )
        db.add(record)
        db.flush()
        db.add(
            MemoryVersion(
                tenant_id=principal.tenant_id,
                memory_id=record.id,
                version=1,
                content=record.content,
                confidence=confidence,
                reason="Initial creation",
                changed_by=principal.actor_id,
            )
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="memory.create",
            resource_type="memory",
            resource_id=record.id,
            details={"category": category.value},
        )
        db.flush()
        return record

    def update_memory(
        self,
        db: Session,
        *,
        principal: Principal,
        memory_id: str,
        content: str,
        confidence: float | None = None,
        reason: str = "correction",
    ) -> MemoryRecord:
        require_scope(principal, "memory:write")
        rec = db.get(MemoryRecord, memory_id)
        if rec is None or rec.is_deleted:
            raise NotFoundError(f"Memory '{memory_id}' not found.")
        require_tenant_match(principal, rec.tenant_id)
        if contains_secret(content):
            raise SecurityViolationError("Refused to store potential secret inside memory.")

        rec.content = content.strip()
        if confidence is not None:
            rec.confidence = max(0.0, min(1.0, confidence))
        rec.version += 1
        rec.embedding_json = compute_local_embedding(f"{rec.title} {rec.content} {' '.join(rec.tags or [])}")
        db.add(
            MemoryVersion(
                tenant_id=principal.tenant_id,
                memory_id=rec.id,
                version=rec.version,
                content=rec.content,
                confidence=rec.confidence,
                reason=reason,
                changed_by=principal.actor_id,
            )
        )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="memory.update",
            resource_type="memory",
            resource_id=rec.id,
            details={"version": rec.version, "reason": reason},
        )
        db.flush()
        return rec

    def delete_memory(self, db: Session, *, principal: Principal, memory_id: str, hard: bool = False) -> None:
        require_scope(principal, "memory:write")
        rec = db.get(MemoryRecord, memory_id)
        if rec is None:
            raise NotFoundError(f"Memory '{memory_id}' not found.")
        require_tenant_match(principal, rec.tenant_id)
        if hard:
            db.delete(rec)
        else:
            rec.is_deleted = True
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="memory.delete",
            resource_type="memory",
            resource_id=memory_id,
            details={"hard": hard},
        )
        db.flush()

    def search_memories(
        self,
        db: Session,
        *,
        principal: Principal,
        query: str = "",
        category: str | None = None,
        project_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "memory:read")
        now = utc_now()
        stmt = select(MemoryRecord).where(
            MemoryRecord.tenant_id == principal.tenant_id,
            MemoryRecord.is_deleted.is_(False),
        )
        if category:
            stmt = stmt.where(MemoryRecord.category == category)
        if project_id:
            stmt = stmt.where(MemoryRecord.project_id == project_id)

        records = list(db.scalars(stmt.order_by(MemoryRecord.updated_at.desc()).limit(300)))
        active = [r for r in records if r.expires_at is None or r.expires_at > now]

        if not query.strip():
            return [self.serialize(r) for r in active[:limit]]

        q_vec = compute_local_embedding(query)
        q_low = query.lower()
        scored: list[tuple[float, MemoryRecord]] = []
        for rec in active:
            sim = cosine_similarity(q_vec, rec.embedding_json or [])
            lexical_bonus = 0.35 if q_low in rec.title.lower() or q_low in rec.content.lower() else 0.0
            # Do not return unrelated records just because they exist: a non-empty
            # query requires at least one real lexical/embedding signal.
            if sim <= 0.0 and lexical_bonus == 0.0:
                continue
            score = round(sim + lexical_bonus + rec.confidence * 0.1, 4)
            scored.append((score, rec))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [{**self.serialize(r), "similarity_score": s, "embedding_method": "lexical_hash_v1"} for s, r in scored[:limit]]

    def get_versions(self, db: Session, *, principal: Principal, memory_id: str) -> list[dict[str, Any]]:
        rec = db.get(MemoryRecord, memory_id)
        if rec is None:
            raise NotFoundError(f"Memory '{memory_id}' not found.")
        require_tenant_match(principal, rec.tenant_id)
        versions = list(
            db.scalars(
                select(MemoryVersion)
                .where(MemoryVersion.memory_id == memory_id)
                .order_by(MemoryVersion.version.desc())
            )
        )
        return [
            {
                "version": v.version,
                "content": v.content,
                "confidence": v.confidence,
                "reason": v.reason,
                "changed_by": v.changed_by,
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ]

    @staticmethod
    def serialize(rec: MemoryRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "category": rec.category,
            "title": rec.title,
            "content": rec.content,
            "source": rec.source,
            "confidence": rec.confidence,
            "version": rec.version,
            "tags": rec.tags or [],
            "project_id": rec.project_id,
            "agent_id": rec.agent_id,
            "tool_id": rec.tool_id,
            "contradicts_id": rec.contradicts_id,
            "expires_at": rec.expires_at.isoformat() if rec.expires_at else None,
            "created_at": rec.created_at.isoformat(),
            "updated_at": rec.updated_at.isoformat(),
        }
