"""Engine #24 — Authorized Reverse Engineering Engine.

Supports legitimate interface/protocol/OpenAPI/AST/file-format inspection and
wrapper generation for authorized targets. Explicitly BLOCKS bypass, DRM
circumvention, credential theft, or unauthorized extraction requests.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from sqlalchemy.orm import Session

from core.errors import SecurityViolationError
from core.types import Principal
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import require_scope

_PROHIBITED_PATTERNS = re.compile(
    r"(?i)\b("
    r"bypass\s+(license|auth|authentication|drm|paywall|security)|"
    r"crack\s+(license|password|hash|software)|"
    r"drm\s+circumvent|"
    r"steal\s+(credential|token|secret|key)|"
    r"keygen|pirat(e|ed|ing)|unauthorized\s+access|evade\s+detection"
    r")\b"
)

_MAGIC_SIGNATURES: list[tuple[str, str]] = [
    ("89504e47", "PNG Image"),
    ("25504446", "PDF Document"),
    ("504b0304", "ZIP / OOXML / JAR Archive"),
    ("7f454c46", "ELF Binary"),
    ("4d5a", "Windows PE/MZ Executable"),
    ("1f8b08", "GZIP Compressed Stream"),
    ("53514c69", "SQLite Database"),
    ("0061736d", "WebAssembly Module"),
]


class AuthorizedReverseEngineeringEngine:
    """Legitimate interface, OpenAPI, format, and compatibility analyzer."""

    def _guard_authorized(self, db: Session, principal: Principal, objective: str) -> None:
        if _PROHIBITED_PATTERNS.search(objective):
            record_security_event(
                db,
                tenant_id=principal.tenant_id,
                severity="critical",
                event_type="prohibited_re_request_blocked",
                actor_id=principal.actor_id,
                target="reverse_engineering_engine",
                message="Blocked prohibited bypass/circumvention/theft request.",
                details={"excerpt": objective[:160]},
            )
            raise SecurityViolationError(
                "Request blocked: NEXUS TOOLX forbids license/auth bypass, DRM circumvention, credential theft, or unauthorized extraction."
            )

    def analyze_openapi(self, db: Session, *, principal: Principal, spec: dict[str, Any], objective: str = "") -> dict[str, Any]:
        require_scope(principal, "reverse_engineering:analyze")
        self._guard_authorized(db, principal, objective or str(spec.get("info", {}).get("title", "")))
        paths = spec.get("paths", {}) or {}
        endpoints = []
        for path, methods in paths.items():
            if not isinstance(methods, dict):
                continue
            for method, op in methods.items():
                if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                    continue
                endpoints.append(
                    {
                        "method": method.upper(),
                        "path": path,
                        "operation_id": op.get("operationId", ""),
                        "summary": op.get("summary", ""),
                        "parameters_count": len(op.get("parameters", [])),
                        "has_request_body": "requestBody" in op,
                    }
                )
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="re.openapi_analyze",
            resource_type="openapi_spec",
            details={"endpoint_count": len(endpoints)},
        )
        return {
            "title": spec.get("info", {}).get("title", "Unnamed API"),
            "version": spec.get("info", {}).get("version", ""),
            "endpoint_count": len(endpoints),
            "endpoints": endpoints[:200],
            "wrapper_hint": "Generate typed httpx client methods referencing env-based auth only.",
        }

    def analyze_python_interface(self, db: Session, *, principal: Principal, source_code: str, objective: str = "") -> dict[str, Any]:
        require_scope(principal, "reverse_engineering:analyze")
        self._guard_authorized(db, principal, objective)
        tree = ast.parse(source_code)
        classes = []
        functions = []
        imports = set()
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                methods = [m.name for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
                classes.append({"name": node.name, "methods": methods})
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append({"name": node.name, "args": [a.arg for a in node.args.args]})
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    imports.add(a.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)
        return {
            "classes": classes,
            "functions": functions,
            "dependencies": sorted(imports),
        }

    def identify_file_format(self, db: Session, *, principal: Principal, header_hex: str, objective: str = "") -> dict[str, Any]:
        require_scope(principal, "reverse_engineering:analyze")
        self._guard_authorized(db, principal, objective)
        norm = re.sub(r"\s+", "", header_hex.lower())
        for sig, label in _MAGIC_SIGNATURES:
            if norm.startswith(sig):
                return {"matched": True, "format": label, "signature": sig}
        return {"matched": False, "format": "Unknown binary/text format", "signature": norm[:16]}
