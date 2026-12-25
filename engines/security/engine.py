"""Engine #27 — Security Intelligence Engine.

Scans code and text payloads for unsafe patterns or secrets, summarizes
tenant security posture, and enforces defensive-only guardrails.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from execution.sandbox.static_analyzer import analyze_python_code
from memory.engine import contains_secret
from storage.models import ApprovalRequest, SecurityEvent, ToolRegistryRecord


class SecurityIntelligenceEngine:
    """Central defensive security posture & scanning service."""

    def scan_payload(self, *, text: str = "", python_code: str = "") -> dict[str, Any]:
        secret_detected = contains_secret(text) or contains_secret(python_code)
        code_report = analyze_python_code(python_code, require_run_entrypoint=False).to_dict() if python_code.strip() else None
        safe = (not secret_detected) and (code_report["passed"] if code_report else True)
        return {
            "safe": safe,
            "secret_detected": secret_detected,
            "static_analysis": code_report,
        }

    def posture_summary(self, db: Session, tenant_id: str) -> dict[str, Any]:
        total_events = db.scalar(select(func.count(SecurityEvent.id)).where(SecurityEvent.tenant_id == tenant_id)) or 0
        blocked_events = db.scalar(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.tenant_id == tenant_id,
                SecurityEvent.blocked.is_(True),
            )
        ) or 0
        pending_approvals = db.scalar(
            select(func.count(ApprovalRequest.id)).where(
                ApprovalRequest.tenant_id == tenant_id,
                ApprovalRequest.status == "pending",
            )
        ) or 0
        quarantined = db.scalar(
            select(func.count(ToolRegistryRecord.id)).where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.trust_status == "QUARANTINED",
            )
        ) or 0
        untrusted = db.scalar(
            select(func.count(ToolRegistryRecord.id)).where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.trust_status == "UNTRUSTED",
                ToolRegistryRecord.is_benchmark.is_(False),
            )
        ) or 0
        return {
            "security_events_total": int(total_events),
            "blocked_events_total": int(blocked_events),
            "pending_approvals": int(pending_approvals),
            "quarantined_tools": int(quarantined),
            "untrusted_tools": int(untrusted),
            "sandbox_mode": "isolated_subprocess_ast_sandbox",
        }
