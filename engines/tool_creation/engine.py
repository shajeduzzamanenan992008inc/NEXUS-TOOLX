"""Engine #20 — AI Tool Creation Engine (Autonomous Tool Factory).

Follows the safe factory pipeline:
1. Search existing tools & equivalent capabilities first.
2. Validate whether creation is genuinely needed.
3. Accept generated/agent-supplied Python source or build a typed scaffold.
4. Inspect imports/dependencies via AST static analysis.
5. Validate input/output JSON Schemas.
6. Run isolated sandbox smoke tests.
7. Register in personal/project scope (NEVER auto-publish globally) with provenance.
"""

from __future__ import annotations

import hashlib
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
from storage.models import ToolTest


def _default_template_code(name: str, description: str) -> str:
    return (
        f'"""Generated NEXUS TOOLX tool: {name}\n\n{description}\n"""\n\n'
        "def run(params: dict) -> dict:\n"
        '    value = params.get("value", "")\n'
        '    return {"tool": ' + repr(name) + ', "echo": value, "length": len(str(value))}\n'
    )


class AIToolCreationEngine:
    """Safely creates, statically analyzes, sandbox-tests, and registers tools."""

    def __init__(self) -> None:
        self.discovery = UniversalToolDiscoveryEngine()
        self.registry = ToolRegistryService()

    def build_tool(
        self,
        db: Session,
        *,
        principal: Principal,
        namespace: str,
        name: str,
        description: str,
        category: str,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        source_code: str | None = None,
        smoke_test_input: dict[str, Any] | None = None,
        registry_scope: RegistryScope = RegistryScope.PERSONAL,
        license_spdx: str = "MIT",
        tags: list[str] | None = None,
        force_create: bool = False,
    ) -> dict[str, Any]:
        require_scope(principal, "tools:create")
        existing_matches = self.discovery.recommend(db, principal=principal, intent=f"{name} {description}", limit=3)
        if existing_matches and existing_matches[0]["relevance_score"] >= 9.0 and not force_create:
            return {
                "created": False,
                "reason": "equivalent_tool_found",
                "existing_candidates": existing_matches,
            }

        in_schema = input_schema or {
            "type": "object",
            "properties": {"value": {"type": "string"}},
        }
        out_schema = output_schema or {"type": "object"}
        # Validate schemas themselves are valid JSON Schema Drafts.
        try:
            jsonschema.Draft202012Validator.check_schema(in_schema)
            jsonschema.Draft202012Validator.check_schema(out_schema)
        except jsonschema.SchemaError as exc:
            raise ValidationFailureError(f"Invalid JSON Schema specification: {exc.message}") from exc

        code = source_code.strip() if source_code and source_code.strip() else _default_template_code(name, description)
        analysis = analyze_python_code(code, require_run_entrypoint=True)
        if not analysis.passed:
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="high",
                event_type="tool_factory_static_block",
                actor_id=principal.actor_id,
                target=f"{namespace}.{name}",
                message="Generated tool blocked by AST static security analyzer.",
                details=analysis.to_dict(),
            )
            raise SecurityViolationError(
                "Generated tool failed static security analysis.",
                details={"static_analysis": analysis.to_dict()},
            )

        # Sandbox smoke test before granting TESTED status.
        test_input = smoke_test_input if smoke_test_input is not None else {"value": "nexus-smoke-test"}
        sbx = execute_python_in_sandbox(code, test_input, timeout_seconds=10.0)
        trust = TrustStatus.TESTED if sbx.ok else TrustStatus.ANALYZED
        test_status = "passed" if sbx.ok else "failed"

        tool = self.registry.register_tool(
            db,
            principal=principal,
            namespace=namespace,
            name=name,
            description=description,
            category=category,
            registry_scope=RegistryScope.PERSONAL if registry_scope == RegistryScope.GLOBAL else registry_scope,
            source=ToolSource.AI_GENERATED,
            input_schema=in_schema,
            output_schema=out_schema,
            source_code=code,
            tags=tags or ["factory-generated"],
            dependencies=[{"package_name": imp, "version_spec": "stdlib", "dep_type": "stdlib"} for imp in analysis.imports],
            license_spdx=license_spdx,
            origin_ref="engines/tool_creation/engine.py",
            trust_status=trust,
        )
        tool.security_status = "analyzed"
        tool.test_status = test_status

        db.add(
            ToolTest(
                tenant_id=principal.tenant_id,
                tool_id=tool.id,
                version=tool.version,
                test_suite="factory_smoke_test",
                status=test_status,
                passed_count=1 if sbx.ok else 0,
                failed_count=0 if sbx.ok else 1,
                duration_ms=round(sbx.duration_ms, 2),
                details={"error": sbx.error, "sandbox_mode": sbx.sandbox_mode, "peak_memory_mb": sbx.peak_memory_mb},
            )
        )
        db.flush()
        return {
            "created": True,
            "tool": self.discovery.serialize(tool),
            "static_analysis": analysis.to_dict(),
            "smoke_test": {
                "passed": sbx.ok,
                "output": sbx.output,
                "error": sbx.error,
                "duration_ms": round(sbx.duration_ms, 2),
                "sandbox_mode": sbx.sandbox_mode,
            },
            "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
        }
