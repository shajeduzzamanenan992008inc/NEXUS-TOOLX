"""Engine #6 — Context Intelligence Engine.

Builds budgeted, deduplicated, provenance-tagged context packets from memory,
tools, and research sources without blowing token limits.
"""

from __future__ import annotations

from typing import Any


class ContextIntelligenceEngine:
    """Packs relevant memories, tools, and evidence into a bounded context window."""

    def assemble(
        self,
        *,
        objective: str,
        memories: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        research_sources: list[dict[str, Any]] | None = None,
        max_chars: int = 8000,
    ) -> dict[str, Any]:
        used = len(objective)
        selected_memories: list[dict[str, Any]] = []
        seen_titles: set[str] = set()
        for mem in memories:
            title = str(mem.get("title", "")).strip()
            if title.lower() in seen_titles:
                continue
            cost = len(str(mem.get("content", ""))) + len(title)
            if used + cost > max_chars:
                continue
            seen_titles.add(title.lower())
            selected_memories.append(
                {
                    "id": mem.get("id"),
                    "category": mem.get("category"),
                    "title": title,
                    "content": mem.get("content"),
                    "source": mem.get("source", ""),
                    "confidence": mem.get("confidence", 0.7),
                }
            )
            used += cost

        selected_tools = [
            {
                "id": t.get("id"),
                "full_name": t.get("full_name"),
                "category": t.get("category"),
                "trust_status": t.get("trust_status"),
            }
            for t in tools[:10]
        ]
        sources = (research_sources or [])[:10]
        return {
            "objective": objective,
            "budget_chars": max_chars,
            "used_chars": used,
            "utilization": round(used / max(max_chars, 1), 3),
            "memories": selected_memories,
            "recommended_tools": selected_tools,
            "research_sources": sources,
        }
