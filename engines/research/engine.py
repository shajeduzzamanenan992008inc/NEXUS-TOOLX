"""Engines #9 & #10 — Research Intelligence Engine & Knowledge Synthesis Engine.

Persists sources with citations, credibility scoring, epistemic labels,
contradiction detection, and transparent synthesis (never fabricating citations).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.types import EpistemicLabel, Principal
from execution.permissions.rbac import require_scope
from storage.models import ResearchSource

_HIGH_CRED_DOMAINS = (".gov", ".edu", "arxiv.org", "nature.com", "science.org", "ieee.org", "acm.org", "rfc-editor.org", "w3.org", "github.com", "python.org", "postgresql.org")
_NEGATION_RE = re.compile(r"\b(not|no|never|fails|disproves|contradicts|false|invalid|unable)\b", re.I)


def assess_source_credibility(url: str, source_type: str, has_citation: bool) -> float:
    score = 0.45
    if source_type in {"peer_reviewed", "official_spec", "experimental_result"}:
        score += 0.35
    elif source_type in {"technical_doc", "repository", "benchmark"}:
        score += 0.25
    elif source_type in {"opinion", "blog", "unverified"}:
        score += 0.05

    if url:
        host = (urlparse(url).hostname or "").lower()
        if any(host.endswith(d) or host == d for d in _HIGH_CRED_DOMAINS):
            score += 0.15
    if has_citation:
        score += 0.05
    return round(min(1.0, max(0.05, score)), 3)


class ResearchIntelligenceEngine:
    """Engine #9 — Stores real evidence sources with citations and credibility metadata."""

    def add_source(
        self,
        db: Session,
        *,
        principal: Principal,
        title: str,
        excerpt: str,
        url: str = "",
        source_type: str = "technical_doc",
        epistemic_label: EpistemicLabel = EpistemicLabel.EVIDENCE,
        citation: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> ResearchSource:
        require_scope(principal, "research:write")
        cred = assess_source_credibility(url, source_type, bool(citation.strip()))
        src = ResearchSource(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            title=title.strip()[:300],
            url=url.strip(),
            source_type=source_type,
            credibility_score=cred,
            epistemic_label=epistemic_label.value,
            excerpt=excerpt.strip(),
            citation=citation.strip() or f"{title.strip()} ({url.strip() or 'internal record'})",
            metadata_json=metadata or {},
        )
        db.add(src)
        db.flush()
        return src

    def list_sources(self, db: Session, *, principal: Principal, limit: int = 50) -> list[dict[str, Any]]:
        require_scope(principal, "research:read")
        rows = list(
            db.scalars(
                select(ResearchSource)
                .where(ResearchSource.tenant_id == principal.tenant_id)
                .order_by(ResearchSource.created_at.desc())
                .limit(limit)
            )
        )
        return [
            {
                "id": r.id,
                "title": r.title,
                "url": r.url,
                "source_type": r.source_type,
                "credibility_score": r.credibility_score,
                "epistemic_label": r.epistemic_label,
                "excerpt": r.excerpt,
                "citation": r.citation,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


class KnowledgeSynthesisEngine:
    """Engine #10 — Synthesizes stored sources, detects contradictions, reports uncertainty."""

    def synthesize(self, *, topic: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
        if not sources:
            return {
                "topic": topic,
                "status": "insufficient_evidence",
                "facts_and_evidence": [],
                "hypotheses_and_opinions": [],
                "contradictions": [],
                "citations": [],
                "uncertainty_score": 1.0,
                "summary": "No sources supplied; cannot produce evidence-backed synthesis.",
            }

        evidence_items = []
        hypothesis_items = []
        citations = []
        polarity: list[tuple[str, bool, set[str]]] = []

        for s in sources:
            label = s.get("epistemic_label", "hypothesis")
            excerpt = str(s.get("excerpt", ""))
            entry = {
                "title": s.get("title"),
                "label": label,
                "credibility_score": s.get("credibility_score", 0.5),
                "excerpt": excerpt[:300],
            }
            if label in {EpistemicLabel.FACT.value, EpistemicLabel.EVIDENCE.value}:
                evidence_items.append(entry)
            else:
                hypothesis_items.append(entry)
            citations.append(s.get("citation") or s.get("title"))
            toks = set(re.findall(r"[a-z]{4,}", excerpt.lower()))
            polarity.append((str(s.get("title")), bool(_NEGATION_RE.search(excerpt)), toks))

        contradictions = []
        for i in range(len(polarity)):
            for j in range(i + 1, len(polarity)):
                t1, neg1, tok1 = polarity[i]
                t2, neg2, tok2 = polarity[j]
                if neg1 != neg2 and len(tok1 & tok2) >= 3:
                    contradictions.append(
                        {
                            "source_a": t1,
                            "source_b": t2,
                            "shared_terms": sorted(tok1 & tok2)[:6],
                            "note": "Opposite polarity detected over shared terms; manual verification advised.",
                        }
                    )

        avg_cred = sum(float(s.get("credibility_score", 0.5)) for s in sources) / len(sources)
        uncertainty = round(max(0.05, min(0.98, 1.0 - (avg_cred * 0.7) + (0.15 if contradictions else 0.0))), 3)
        return {
            "topic": topic,
            "status": "synthesized_with_contradictions" if contradictions else "synthesized",
            "facts_and_evidence": evidence_items,
            "hypotheses_and_opinions": hypothesis_items,
            "contradictions": contradictions,
            "citations": citations,
            "average_credibility": round(avg_cred, 3),
            "uncertainty_score": uncertainty,
            "summary": (
                f"Synthesized {len(sources)} source(s): {len(evidence_items)} evidence/fact, "
                f"{len(hypothesis_items)} hypothesis/opinion, {len(contradictions)} potential contradiction(s)."
            ),
        }
