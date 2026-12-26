"""Multi-signal semantic deduplication for Mission 27.

Combines identity, name, description, JSON schema shape, AST/behavior signature
and optional sandbox probe output comparison to classify pairs of tools as
``exact``, ``equivalent``, ``similar``, ``related`` or ``distinct``.
Relationships are advisory: the engine never deletes or mutates tools; it
suggests merge/alias/archive actions that require explicit approval.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError, ValidationFailureError
from core.types import Principal, TrustStatus, utc_now
from engines.tool_intelligence.common import (
    behavior_signature,
    behavior_similarity,
    canonical_json,
    description_similarity,
    iso,
    probe_similarity,
    schema_similarity,
    sha256_text,
)
from engines.tool_intelligence.events import event_bus
from execution.permissions.audit import record_audit
from execution.permissions.rbac import require_scope, require_tenant_match
from execution.sandbox.runner import execute_python_in_sandbox
from execution.sandbox.static_analyzer import analyze_python_code
from storage.models import DuplicateRelationship, ToolRegistryRecord, ToolVersion

_MAX_SCAN_TOOLS = 250
_MAX_PROBE_INPUTS = 10


def serialize_relationship(rel: DuplicateRelationship, *, tool_names: dict[str, str] | None = None) -> dict[str, Any]:
    names = tool_names or {}
    return {
        "id": rel.id,
        "tool_a_id": rel.tool_a_id,
        "tool_b_id": rel.tool_b_id,
        "tool_a_name": names.get(rel.tool_a_id, ""),
        "tool_b_name": names.get(rel.tool_b_id, ""),
        "classification": rel.classification,
        "similarity_score": rel.similarity_score,
        "evidence": rel.evidence or {},
        "thresholds": rel.thresholds or {},
        "created_by": rel.created_by,
        "created_at": iso(rel.created_at),
    }


class SemanticDeduplicator:
    def _source_for(self, db: Session, tool: ToolRegistryRecord) -> tuple[str | None, ToolVersion | None]:
        version = db.scalar(
            select(ToolVersion)
            .where(ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True))
            .order_by(ToolVersion.created_at.desc())
            .limit(1)
        )
        if version is None:
            version = db.scalar(
                select(ToolVersion).where(ToolVersion.tool_id == tool.id).order_by(ToolVersion.created_at.desc()).limit(1)
            )
        return (version.source_code if version else None), version

    @staticmethod
    def _thresholds() -> dict[str, float]:
        settings = get_settings()
        return {
            "exact": float(settings.tool_dedup_exact_threshold),
            "equivalent": float(settings.tool_dedup_equivalent_threshold),
            "similar": float(settings.tool_dedup_similar_threshold),
            "related": float(settings.tool_dedup_related_threshold),
            "schema": float(settings.tool_dedup_schema_threshold),
            "behavior": float(settings.tool_dedup_behavior_threshold),
        }

    def _probe_outputs(self, source_code: str | None, probe_inputs: list[dict[str, Any]]) -> list[Any] | None:
        if not source_code or not probe_inputs:
            return None
        analysis = analyze_python_code(source_code, require_run_entrypoint=True)
        if not analysis.passed:
            return None
        settings = get_settings()
        outputs: list[Any] = []
        for raw in probe_inputs[:_MAX_PROBE_INPUTS]:
            params = raw.get("input", raw.get("params", {})) if isinstance(raw, dict) else {}
            if not isinstance(params, dict):
                outputs.append({"__probe_error__": "invalid_input"})
                continue
            try:
                result = execute_python_in_sandbox(
                    source_code,
                    params,
                    timeout_seconds=min(settings.tool_verification_timeout_seconds, 10.0),
                    memory_limit_mb=settings.tool_verification_memory_mb,
                )
                if result.ok:
                    out = result.output
                    outputs.append(out if isinstance(out, dict) else {"result": out})
                else:
                    outputs.append({"__probe_error__": "execution_failed"})
            except Exception:  # noqa: BLE001 - probes are best-effort similarity evidence
                outputs.append({"__probe_error__": "execution_error"})
        return outputs

    def compare_records(
        self,
        db: Session,
        tool_a: ToolRegistryRecord,
        tool_b: ToolRegistryRecord,
        *,
        probe: bool = False,
        probe_inputs: list[dict[str, Any]] | None = None,
        source_a: str | None = None,
        source_b: str | None = None,
    ) -> dict[str, Any]:
        """Compute a multi-signal duplicate classification for two tool rows."""
        thresholds = self._thresholds()
        if source_a is None and source_b is None:
            source_a, _ = self._source_for(db, tool_a)
            source_b, _ = self._source_for(db, tool_b)
        hash_a = sha256_text(source_a) if source_a else ""
        hash_b = sha256_text(source_b) if source_b else ""
        same_code = bool(hash_a and hash_b and hash_a == hash_b)
        canonical_a = (tool_a.canonical_id or f"{tool_a.namespace}.{tool_a.name}").strip().lower()
        canonical_b = (tool_b.canonical_id or f"{tool_b.namespace}.{tool_b.name}").strip().lower()
        same_canonical = canonical_a == canonical_b

        name_sim = description_similarity(tool_a.name.replace("_", " "), tool_b.name.replace("_", " "))
        desc_sim = description_similarity(tool_a.description, tool_b.description)
        schema_in = schema_similarity(tool_a.input_schema or {}, tool_b.input_schema or {})
        schema_out = schema_similarity(tool_a.output_schema or {}, tool_b.output_schema or {})
        schema_sim = round(0.65 * schema_in + 0.35 * schema_out, 4)
        behavior_sim = behavior_similarity(source_a, source_b) if (source_a and source_b) else 0.0
        if same_code:
            behavior_sim = 1.0

        base_score = 0.15 * name_sim + 0.25 * desc_sim + 0.20 * schema_sim + 0.40 * behavior_sim
        if same_canonical:
            base_score = min(1.0, base_score + 0.08)

        probe_sim: float | None = None
        probe_used = False
        if probe and probe_inputs:
            outputs_a = self._probe_outputs(source_a, probe_inputs)
            outputs_b = self._probe_outputs(source_b, probe_inputs)
            if outputs_a and outputs_b:
                non_error_a = [o for o in outputs_a if not (isinstance(o, dict) and "__probe_error__" in o)]
                non_error_b = [o for o in outputs_b if not (isinstance(o, dict) and "__probe_error__" in o)]
                if non_error_a and non_error_b:
                    probe_sim = probe_similarity(outputs_a, outputs_b)
                    probe_used = probe_sim is not None

        if probe_used and probe_sim is not None:
            score = round(0.80 * base_score + 0.20 * probe_sim, 4)
        else:
            score = round(base_score, 4)
        score = max(0.0, min(1.0, score))

        if same_code:
            classification = "exact"
            score = max(score, 1.0)
        elif (
            not hash_a
            and not hash_b
            and same_canonical
            and desc_sim >= thresholds["exact"]
            and schema_sim >= thresholds["exact"]
        ):
            classification = "exact"
            score = 1.0
        elif score >= thresholds["equivalent"] and (
            schema_sim >= thresholds["schema"]
            or behavior_sim >= thresholds["behavior"]
            or (same_canonical and score >= thresholds["equivalent"])
        ):
            classification = "equivalent"
        elif score >= thresholds["equivalent"]:
            classification = "equivalent"
        elif score >= thresholds["similar"]:
            classification = "similar"
        elif score >= thresholds["related"] or same_canonical:
            classification = "related"
        else:
            classification = "distinct"

        signals = {
            "same_canonical_id": same_canonical,
            "same_source_code": same_code,
            "name_similarity": name_sim,
            "description_similarity": desc_sim,
            "input_schema_similarity": schema_in,
            "output_schema_similarity": schema_out,
            "schema_similarity": schema_sim,
            "behavior_similarity": behavior_sim,
            "probe_similarity": probe_sim,
            "probe_used": probe_used,
            "source_a_hash": hash_a[:16] if hash_a else "",
            "source_b_hash": hash_b[:16] if hash_b else "",
            "source_a_exists": bool(source_a),
            "source_b_exists": bool(source_b),
            "behavior_a": {k: behavior_signature(source_a).get(k) for k in ("imports", "calls", "has_run")} if source_a else {},
        }
        evidence = {
            "signals": signals,
            "tool_a": {
                "id": tool_a.id,
                "name": f"{tool_a.namespace}.{tool_a.name}",
                "canonical_id": tool_a.canonical_id,
                "trust_status": tool_a.trust_status,
                "lifecycle_status": tool_a.lifecycle_status,
                "execution_status": tool_a.execution_status,
                "version": tool_a.version,
            },
            "tool_b": {
                "id": tool_b.id,
                "name": f"{tool_b.namespace}.{tool_b.name}",
                "canonical_id": tool_b.canonical_id,
                "trust_status": tool_b.trust_status,
                "lifecycle_status": tool_b.lifecycle_status,
                "execution_status": tool_b.execution_status,
                "version": tool_b.version,
            },
        }
        suggestion = self._suggestion(tool_a, tool_b, classification)
        return {
            "tool_a_id": tool_a.id,
            "tool_b_id": tool_b.id,
            "classification": classification,
            "similarity_score": score,
            "evidence": evidence,
            "thresholds": thresholds,
            "suggestion": suggestion,
        }

    @staticmethod
    def _rank(tool: ToolRegistryRecord) -> tuple[int, int, int, int]:
        trust_rank = {
            TrustStatus.APPROVED.value: 4,
            TrustStatus.VERIFIED.value: 3,
            TrustStatus.TESTED.value: 2,
            TrustStatus.ANALYZED.value: 1,
            TrustStatus.UNTRUSTED.value: 0,
        }.get(tool.trust_status, -1)
        active_exec = 1 if tool.execution_status == "enabled" and tool.lifecycle_status == "active" else 0
        active_life = 1 if tool.lifecycle_status == "active" else 0
        return (active_exec, trust_rank, active_life, int(tool.usage_count or 0))

    def _suggestion(self, tool_a: ToolRegistryRecord, tool_b: ToolRegistryRecord, classification: str) -> dict[str, Any]:
        if classification == "distinct":
            return {
                "action": "none",
                "delete": False,
                "note": "Tools are semantically distinct; no merge or alias suggested.",
            }
        primary, secondary = (tool_a, tool_b) if self._rank(tool_a) >= self._rank(tool_b) else (tool_b, tool_a)
        action = "merge_or_alias"
        if classification == "exact":
            action = "keep_primary_alias_secondary_and_archive_secondary"
        elif classification == "equivalent":
            action = "keep_primary_alias_or_archive_secondary"
        elif classification == "similar":
            action = "review_merge_or_alias_candidates"
        else:
            action = "review_related_capabilities"
        return {
            "action": action,
            "delete": False,
            "requires_explicit_approval": True,
            "suggested_primary_tool_id": primary.id,
            "suggested_primary_name": f"{primary.namespace}.{primary.name}",
            "suggested_secondary_tool_id": secondary.id,
            "suggested_secondary_name": f"{secondary.namespace}.{secondary.name}",
            "suggested_alias": f"{secondary.namespace}.{secondary.name} -> {primary.namespace}.{primary.name}",
            "suggested_archive_secondary": classification in {"exact", "equivalent"},
            "note": "Advisory only. The engine never auto-deletes or auto-archives any implementation.",
        }

    def persist_relationship(
        self,
        db: Session,
        *,
        principal: Principal,
        result: dict[str, Any],
    ) -> DuplicateRelationship | None:
        if result["classification"] == "distinct":
            return None
        a_id, b_id = sorted([result["tool_a_id"], result["tool_b_id"]])
        existing = db.scalar(
            select(DuplicateRelationship).where(
                DuplicateRelationship.tenant_id == principal.tenant_id,
                or_(
                    (DuplicateRelationship.tool_a_id == a_id) & (DuplicateRelationship.tool_b_id == b_id),
                    (DuplicateRelationship.tool_a_id == b_id) & (DuplicateRelationship.tool_b_id == a_id),
                ),
            )
        )
        evidence = {**result["evidence"], "suggestion": result["suggestion"]}
        if existing is not None:
            existing.classification = result["classification"]
            existing.similarity_score = result["similarity_score"]
            existing.evidence = evidence
            existing.thresholds = result["thresholds"]
            existing.created_by = principal.actor_id
            db.flush()
            return existing
        rel = DuplicateRelationship(
            tenant_id=principal.tenant_id,
            tool_a_id=a_id,
            tool_b_id=b_id,
            classification=result["classification"],
            similarity_score=result["similarity_score"],
            evidence=evidence,
            thresholds=result["thresholds"],
            created_by=principal.actor_id,
        )
        db.add(rel)
        db.flush()
        return rel

    # ----------------------------------------------------------------- public
    def compare(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_a_id: str,
        tool_b_id: str,
        probe: bool = False,
        probe_inputs: list[dict[str, Any]] | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        if tool_a_id == tool_b_id:
            raise ValidationFailureError("Cannot compare a tool with itself.")
        tool_a = db.get(ToolRegistryRecord, tool_a_id)
        tool_b = db.get(ToolRegistryRecord, tool_b_id)
        if tool_a is None or tool_b is None:
            raise NotFoundError("One or both tools were not found.")
        require_tenant_match(principal, tool_a.tenant_id)
        require_tenant_match(principal, tool_b.tenant_id)
        result = self.compare_records(db, tool_a, tool_b, probe=probe, probe_inputs=probe_inputs)
        rel = self.persist_relationship(db, principal=principal, result=result) if persist else None
        if persist:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.dedup_compare",
                resource_type="tool",
                resource_id=tool_a.id,
                details={
                    "tool_a_id": tool_a.id,
                    "tool_b_id": tool_b.id,
                    "classification": result["classification"],
                    "similarity_score": result["similarity_score"],
                },
            )
            db.flush()
        if rel is not None:
            result["relationship_id"] = rel.id
        result["persisted"] = rel is not None
        return result

    def scan(
        self,
        db: Session,
        *,
        principal: Principal,
        tool_ids: list[str] | None = None,
        canonical_id: str | None = None,
        probe: bool = False,
        probe_inputs: list[dict[str, Any]] | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:read")
        stmt = select(ToolRegistryRecord).where(
            ToolRegistryRecord.tenant_id == principal.tenant_id,
            ToolRegistryRecord.is_benchmark.is_(False),
        )
        if tool_ids:
            stmt = stmt.where(ToolRegistryRecord.id.in_(tool_ids))
        if canonical_id:
            stmt = stmt.where(ToolRegistryRecord.canonical_id == canonical_id)
        tools = list(db.scalars(stmt.order_by(ToolRegistryRecord.created_at.asc()).limit(_MAX_SCAN_TOOLS)))
        if tool_ids:
            found = {tool.id for tool in tools}
            missing = [tid for tid in tool_ids if tid not in found]
            if missing:
                # Distinguish missing vs cross-tenant without leaking other tenant details.
                raise NotFoundError("One or more requested tools were not found.")
        comparisons = 0
        counts: dict[str, int] = {"exact": 0, "equivalent": 0, "similar": 0, "related": 0, "distinct": 0}
        relationships: list[dict[str, Any]] = []
        for left, right in combinations(tools, 2):
            result = self.compare_records(db, left, right, probe=probe, probe_inputs=probe_inputs)
            comparisons += 1
            counts[result["classification"]] = counts.get(result["classification"], 0) + 1
            rel = self.persist_relationship(db, principal=principal, result=result) if persist else None
            if result["classification"] != "distinct":
                item = {**result, "persisted": rel is not None, "relationship_id": rel.id if rel else None}
                relationships.append(item)

        relationships.sort(key=lambda item: (item["similarity_score"], item["tool_a_id"], item["tool_b_id"]), reverse=True)
        if persist:
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                actor_type=principal.actor_type,
                action="tool_intelligence.dedup_scan",
                resource_type="tenant",
                resource_id=principal.tenant_id,
                details={"tools_scanned": len(tools), "comparisons": comparisons, "counts": counts},
            )
            event_bus.publish(
                db,
                tenant_id=principal.tenant_id,
                event_type="dedup.scan.completed",
                aggregate_type="tenant",
                aggregate_id=principal.tenant_id,
                payload={"tools_scanned": len(tools), "counts": counts, "comparisons": comparisons},
            )
            db.flush()
        return {
            "tools_scanned": len(tools),
            "comparisons": comparisons,
            "counts": counts,
            "potential_duplicates": counts["exact"] + counts["equivalent"] + counts["similar"],
            "relationships": relationships,
            "thresholds": self._thresholds(),
            "canonical_policy": "One capability -> one canonical identity; advisory merges never delete implementations.",
        }

    def list_relationships(
        self,
        db: Session,
        *,
        principal: Principal,
        classification: str | None = None,
        tool_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        require_scope(principal, "tools:read")
        stmt = select(DuplicateRelationship).where(DuplicateRelationship.tenant_id == principal.tenant_id)
        if classification:
            stmt = stmt.where(DuplicateRelationship.classification == classification)
        if tool_id:
            stmt = stmt.where(
                or_(DuplicateRelationship.tool_a_id == tool_id, DuplicateRelationship.tool_b_id == tool_id)
            )
        rows = list(db.scalars(stmt.order_by(DuplicateRelationship.similarity_score.desc(), DuplicateRelationship.created_at.desc()).limit(max(1, min(limit, 500)))))
        ids = {row.tool_a_id for row in rows} | {row.tool_b_id for row in rows}
        names: dict[str, str] = {}
        if ids:
            for tool in db.scalars(select(ToolRegistryRecord).where(ToolRegistryRecord.id.in_(ids))):
                names[tool.id] = f"{tool.namespace}.{tool.name}"
        return [serialize_relationship(row, tool_names=names) for row in rows]
