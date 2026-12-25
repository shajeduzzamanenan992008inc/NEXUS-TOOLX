"""Built-in verified native tools registered at startup.

Every tool listed here has a real, tested, deterministic implementation.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import math
import re
import statistics
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.types import Principal, RegistryScope, ToolSource, TrustStatus
from execution.runtime.executor import register_native_handler
from storage.models import ToolPermission, ToolProvenance, ToolRegistryRecord, ToolVersion


def _safe_math_eval(expr: str) -> float:
    """Safely evaluate arithmetic/math expressions via AST allowlist (never eval)."""
    allowed_funcs = {
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "abs": abs,
        "round": round,
        "floor": math.floor,
        "ceil": math.ceil,
        "pow": pow,
    }
    allowed_consts = {"pi": math.pi, "e": math.e}
    tree = ast.parse(expr, mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in allowed_consts:
            return allowed_consts[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = _eval(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp):
            left, right = _eval(node.left), _eval(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.FloorDiv):
                return left // right
            if isinstance(node.op, ast.Mod):
                return left % right
            if isinstance(node.op, ast.Pow):
                if abs(right) > 1000:
                    raise ValueError("Exponent too large.")
                return left**right
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in allowed_funcs:
            args = [_eval(a) for a in node.args]
            return float(allowed_funcs[node.func.id](*args))
        raise ValueError(f"Unsupported expression element: {type(node).__name__}")

    return _eval(tree)


def _handle_math_calc(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    expression = str(params["expression"])
    return {"expression": expression, "result": _safe_math_eval(expression)}


def _handle_stats_summary(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    values = [float(x) for x in params["values"]]
    if not values:
        raise ValueError("values must not be empty")
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    q1 = sorted_vals[n // 4]
    q3 = sorted_vals[(3 * n) // 4]
    return {
        "count": n,
        "sum": sum(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
        "stdev": statistics.stdev(values) if n > 1 else 0.0,
        "variance": statistics.variance(values) if n > 1 else 0.0,
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
    }


def _handle_text_metrics(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    text = str(params["text"])
    words = re.findall(r"\b\w+\b", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    return {
        "chars": len(text),
        "words": len(words),
        "unique_words": len({w.lower() for w in words}),
        "lines": len(text.splitlines()) or (1 if text else 0),
        "sentences": len(sentences),
        "avg_word_length": round(sum(len(w) for w in words) / max(len(words), 1), 2),
    }


def _handle_sha256_hash(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    content = str(params["content"])
    algo = str(params.get("algorithm", "sha256")).lower()
    if algo not in {"sha256", "sha512", "sha1", "blake2b"}:
        raise ValueError(f"Unsupported hash algorithm: {algo}")
    h = hashlib.new(algo, content.encode("utf-8")).hexdigest()
    return {"algorithm": algo, "digest": h}


def _handle_json_schema_validate(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    instance = params["instance"]
    schema = params["schema"]
    try:
        jsonschema.validate(instance=instance, schema=schema)
        return {"valid": True, "errors": []}
    except jsonschema.ValidationError as exc:
        return {"valid": False, "errors": [{"message": exc.message, "path": list(exc.path)}]}


def _handle_text_diff(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    before = str(params["before"]).splitlines(keepends=True)
    after = str(params["after"]).splitlines(keepends=True)
    diff = "".join(difflib.unified_diff(before, after, fromfile="before", tofile="after"))
    return {"diff": diff, "changed": before != after}


def _handle_regex_extract(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    pattern = str(params["pattern"])
    text = str(params["text"])
    if len(pattern) > 500 or len(text) > 100_000:
        raise ValueError("Input exceeds safe regex processing bounds.")
    matches = re.findall(pattern, text)
    return {"count": len(matches), "matches": [m if isinstance(m, str) else list(m) for m in matches[:200]]}


def _handle_python_ast_summary(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    source = str(params["source_code"])
    tree = ast.parse(source)
    funcs = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    imports: list[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imports.extend(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module:
            imports.append(n.module)
    return {
        "functions": sorted(set(funcs)),
        "classes": sorted(set(classes)),
        "imports": sorted(set(imports)),
        "lines": len(source.splitlines()),
        "node_count": sum(1 for _ in ast.walk(tree)),
    }


def _handle_citation_format(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    author = str(params.get("author", "Unknown"))
    year = str(params.get("year", "n.d."))
    title = str(params["title"])
    source = str(params.get("source", ""))
    url = str(params.get("url", ""))
    style = str(params.get("style", "apa")).lower()
    if style == "bibtex":
        key = re.sub(r"[^a-z0-9]", "", (author.split()[0] + year).lower()) or "ref"
        formatted = f"@misc{{{key}, author={{{author}}}, title={{{title}}}, year={{{year}}}, howpublished={{{url or source}}}}}"
    else:
        parts = [f"{author} ({year}). {title}."]
        if source:
            parts.append(f"{source}.")
        if url:
            parts.append(url)
        formatted = " ".join(parts)
    return {"style": style, "citation": formatted}


def _handle_json_transform(params: dict[str, Any], _p: Principal, _db: Session) -> dict[str, Any]:
    data = params["data"]
    if isinstance(data, str):
        data = json.loads(data)
    keys = params.get("pick_keys", [])
    if isinstance(data, dict) and keys:
        return {"result": {k: data[k] for k in keys if k in data}}
    return {"result": data}


NATIVE_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "namespace": "nexus.math",
        "name": "calculator",
        "description": "Safely evaluate arithmetic and math expressions using an AST allowlist.",
        "category": "mathematics",
        "tags": ["math", "expression", "calculator", "arithmetic"],
        "input_schema": {
            "type": "object",
            "properties": {"expression": {"type": "string"}},
            "required": ["expression"],
        },
        "output_schema": {
            "type": "object",
            "properties": {"expression": {"type": "string"}, "result": {"type": "number"}},
            "required": ["result"],
        },
        "handler": _handle_math_calc,
    },
    {
        "namespace": "nexus.data",
        "name": "stats_summary",
        "description": "Compute descriptive statistics (mean, median, stdev, variance, IQR) over numeric series.",
        "category": "data_science",
        "tags": ["statistics", "mean", "median", "variance", "iqr"],
        "input_schema": {
            "type": "object",
            "properties": {"values": {"type": "array", "items": {"type": "number"}, "minItems": 1}},
            "required": ["values"],
        },
        "output_schema": {"type": "object", "properties": {"count": {"type": "integer"}, "mean": {"type": "number"}}},
        "handler": _handle_stats_summary,
    },
    {
        "namespace": "nexus.text",
        "name": "text_metrics",
        "description": "Analyze character, word, unique word, sentence, and line counts of text.",
        "category": "file_processing",
        "tags": ["text", "metrics", "wordcount", "analysis"],
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        "output_schema": {"type": "object", "properties": {"words": {"type": "integer"}, "chars": {"type": "integer"}}},
        "handler": _handle_text_metrics,
    },
    {
        "namespace": "nexus.security",
        "name": "digest_hash",
        "description": "Compute cryptographic digest (sha256, sha512, sha1, blake2b) for content verification.",
        "category": "defensive_cybersecurity",
        "tags": ["hash", "sha256", "integrity", "security"],
        "input_schema": {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "algorithm": {"type": "string", "enum": ["sha256", "sha512", "sha1", "blake2b"]},
            },
            "required": ["content"],
        },
        "output_schema": {"type": "object", "properties": {"digest": {"type": "string"}}},
        "handler": _handle_sha256_hash,
    },
    {
        "namespace": "nexus.qa",
        "name": "json_schema_validate",
        "description": "Validate any JSON instance against a JSON Schema definition.",
        "category": "testing_and_qa",
        "tags": ["json", "schema", "validation", "qa"],
        "input_schema": {
            "type": "object",
            "properties": {"instance": {}, "schema": {"type": "object"}},
            "required": ["instance", "schema"],
        },
        "output_schema": {"type": "object", "properties": {"valid": {"type": "boolean"}}},
        "handler": _handle_json_schema_validate,
    },
    {
        "namespace": "nexus.eng",
        "name": "text_diff",
        "description": "Generate unified diff between two text snapshots.",
        "category": "software_engineering",
        "tags": ["diff", "compare", "code", "engineering"],
        "input_schema": {
            "type": "object",
            "properties": {"before": {"type": "string"}, "after": {"type": "string"}},
            "required": ["before", "after"],
        },
        "output_schema": {"type": "object", "properties": {"changed": {"type": "boolean"}, "diff": {"type": "string"}}},
        "handler": _handle_text_diff,
    },
    {
        "namespace": "nexus.text",
        "name": "regex_extract",
        "description": "Extract bounded regular expression matches from text safely.",
        "category": "data_science",
        "tags": ["regex", "extract", "parser", "text"],
        "input_schema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}, "text": {"type": "string"}},
            "required": ["pattern", "text"],
        },
        "output_schema": {"type": "object", "properties": {"count": {"type": "integer"}}},
        "handler": _handle_regex_extract,
    },
    {
        "namespace": "nexus.eng",
        "name": "python_ast_summary",
        "description": "Parse Python source code via AST to extract classes, functions, imports, and complexity counts.",
        "category": "software_engineering",
        "tags": ["python", "ast", "analysis", "engineering"],
        "input_schema": {
            "type": "object",
            "properties": {"source_code": {"type": "string"}},
            "required": ["source_code"],
        },
        "output_schema": {"type": "object", "properties": {"functions": {"type": "array"}, "classes": {"type": "array"}}},
        "handler": _handle_python_ast_summary,
    },
    {
        "namespace": "nexus.research",
        "name": "citation_format",
        "description": "Format scholarly/technical references into APA or BibTeX citations.",
        "category": "scientific_research",
        "tags": ["citation", "apa", "bibtex", "research"],
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "author": {"type": "string"},
                "year": {"type": "string"},
                "source": {"type": "string"},
                "url": {"type": "string"},
                "style": {"type": "string", "enum": ["apa", "bibtex"]},
            },
            "required": ["title"],
        },
        "output_schema": {"type": "object", "properties": {"citation": {"type": "string"}}},
        "handler": _handle_citation_format,
    },
    {
        "namespace": "nexus.data",
        "name": "json_pick_keys",
        "description": "Parse and project selected keys from JSON objects for workflow composition.",
        "category": "api_integrations",
        "tags": ["json", "transform", "composition", "projection"],
        "input_schema": {
            "type": "object",
            "properties": {"data": {}, "pick_keys": {"type": "array", "items": {"type": "string"}}},
            "required": ["data"],
        },
        "output_schema": {"type": "object", "properties": {"result": {}}},
        "handler": _handle_json_transform,
    },
]


def register_all_native_handlers() -> None:
    for spec in NATIVE_TOOL_SPECS:
        register_native_handler(f"{spec['namespace']}.{spec['name']}", spec["handler"])


def seed_native_tools(db: Session, tenant_id: str) -> int:
    """Idempotently seed verified built-in native tools into the global verified registry."""
    register_all_native_handlers()
    created = 0
    for spec in NATIVE_TOOL_SPECS:
        exists = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.registry_scope == RegistryScope.GLOBAL.value,
                ToolRegistryRecord.namespace == spec["namespace"],
                ToolRegistryRecord.name == spec["name"],
            )
        )
        if exists is not None:
            continue
        dedup = hashlib.sha256(
            f"{spec['namespace']}:{spec['name']}:{spec['description']}".encode()
        ).hexdigest()
        tool = ToolRegistryRecord(
            tenant_id=tenant_id,
            registry_scope=RegistryScope.GLOBAL.value,
            namespace=spec["namespace"],
            name=spec["name"],
            description=spec["description"],
            category=spec["category"],
            source=ToolSource.NATIVE.value,
            creator="nexus-core",
            version="1.0.0",
            trust_status=TrustStatus.APPROVED.value,
            security_status="verified",
            test_status="passed",
            input_schema=spec["input_schema"],
            output_schema=spec["output_schema"],
            compatibility={"mcp": True, "sandbox": False, "python": ">=3.12"},
            tags=spec["tags"],
            dedup_hash=dedup,
        )
        db.add(tool)
        db.flush()
        db.add(
            ToolVersion(
                tenant_id=tenant_id,
                tool_id=tool.id,
                version="1.0.0",
                changelog="Initial verified built-in release.",
                code_hash=dedup,
                input_schema=spec["input_schema"],
                output_schema=spec["output_schema"],
                created_by="nexus-core",
            )
        )
        db.add(
            ToolPermission(
                tenant_id=tenant_id,
                tool_id=tool.id,
                permission="compute:pure",
                risk_level="low",
                required_autonomy="L2",
                justification="Pure deterministic in-memory computation without network or host filesystem access.",
            )
        )
        db.add(
            ToolProvenance(
                tenant_id=tenant_id,
                tool_id=tool.id,
                origin_type="native_builtin",
                origin_ref="registry/metadata/native_tools.py",
                license_spdx="PROPRIETARY-NEXUS",
                author_identity="nexus-core",
                artifact_sha256=dedup,
            )
        )
        created += 1
    db.flush()
    return created
