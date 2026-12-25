"""Engine #21 — Agent Tool Import Engine.

Safely ingests tools created by connected AI agents (ChatGPT, Claude, Gemini,
custom agents) via JSON manifest + optional Python code, enforcing static
analysis, schema checks, sandbox validation, and provenance tracking.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import jsonschema
from sqlalchemy.orm import Session

from core.errors import SecurityViolationError, ValidationFailureError
from core.types import Principal, RegistryScope, ToolSource, TrustStatus
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from execution.permissions.audit import record_security_event
from execution.permissions.rbac import require_scope
from execution.sandbox.runner import execute_python_in_sandbox
from execution.sandbox.static_analyzer import analyze_python_code
from registry.service import ToolRegistryService
from storage.models import ToolImport


class AgentToolImportEngine:
    """Validates and registers agent-submitted tool packages."""

    def __init__(self) -> None:
        self.registry = ToolRegistryService()
        self.discovery = UniversalToolDiscoveryEngine()

    def import_tool(
        self,
        db: Session,
        *,
        principal: Principal,
        manifest: dict[str, Any],
        source_agent_id: str | None = None,
        import_format: str = "nexus_json_v1",
        run_smoke_test: bool = True,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:import")
        payload_hash = hashlib.sha256(json.dumps(manifest, sort_keys=True, default=str).encode("utf-8")).hexdigest()

        for required in ("namespace", "name", "description", "category"):
            if not str(manifest.get(required, "")).strip():
                raise ValidationFailureError(f"Imported tool manifest missing required field '{required}'.")

        in_schema = manifest.get("input_schema") or {"type": "object", "properties": {}}
        out_schema = manifest.get("output_schema") or {"type": "object"}
        try:
            jsonschema.Draft202012Validator.check_schema(in_schema)
            jsonschema.Draft202012Validator.check_schema(out_schema)
        except jsonschema.SchemaError as exc:
            raise ValidationFailureError(f"Invalid schema in imported manifest: {exc.message}") from exc

        source_code = manifest.get("source_code")
        report: dict[str, Any] = {"format": import_format, "static_analysis": None, "smoke_test": None}
        trust = TrustStatus.UNTRUSTED

        if source_code:
            analysis = analyze_python_code(str(source_code), require_run_entrypoint=True)
            report["static_analysis"] = analysis.to_dict()
            if not analysis.passed:
                imp = ToolImport(
                    tenant_id=principal.tenant_id,
                    project_id=principal.project_id,
                    source_agent_id=source_agent_id,
                    import_format=import_format,
                    status="rejected_security",
                    validation_report=report,
                    payload_hash=payload_hash,
                )
                db.add(imp)
                record_security_event(
                    db,
                    tenant_id=principal.tenant_id,
                    severity="high",
                    event_type="agent_import_blocked",
                    actor_id=principal.actor_id,
                    target=f"{manifest['namespace']}.{manifest['name']}",
                    message="Agent-imported tool blocked by static security analysis.",
                    details=analysis.to_dict(),
                )
                db.flush()
                raise SecurityViolationError(
                    "Imported tool source failed static security analysis.",
                    details=report,
                )
            trust = TrustStatus.ANALYZED
            if run_smoke_test:
                test_in = manifest.get("sample_input") or {}
                sbx = execute_python_in_sandbox(str(source_code), test_in, timeout_seconds=10.0)
                report["smoke_test"] = {
                    "passed": sbx.ok,
                    "error": sbx.error,
                    "duration_ms": round(sbx.duration_ms, 2),
                    "sandbox_mode": sbx.sandbox_mode,
                }
                if sbx.ok:
                    trust = TrustStatus.TESTED

        requested_scope = str(manifest.get("registry_scope", "personal")).lower()
        scope = RegistryScope.PROJECT if requested_scope == "project" else RegistryScope.PERSONAL
        tool = self.registry.register_tool(
            db,
            principal=principal,
            namespace=str(manifest["namespace"]),
            name=str(manifest["name"]),
            description=str(manifest["description"]),
            category=str(manifest["category"]),
            registry_scope=scope,
            source=ToolSource.AGENT_GENERATED,
            input_schema=in_schema,
            output_schema=out_schema,
            source_code=str(source_code) if source_code else None,
            tags=list(manifest.get("tags", ["agent-imported"])),
            license_spdx=str(manifest.get("license_spdx", "UNLICENSED")),
            origin_ref=f"agent:{source_agent_id or principal.actor_id}",
            trust_status=trust,
        )
        tool.test_status = "passed" if trust == TrustStatus.TESTED else "pending"

        imp = ToolImport(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            source_agent_id=source_agent_id,
            tool_id=tool.id,
            import_format=import_format,
            status="imported",
            validation_report=report,
            payload_hash=payload_hash,
        )
        db.add(imp)
        db.flush()
        return {"import_id": imp.id, "status": imp.status, "tool": self.discovery.serialize(tool), "validation_report": report}
