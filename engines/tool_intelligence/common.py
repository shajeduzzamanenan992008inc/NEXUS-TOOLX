"""Shared helpers for the autonomous tool intelligence engines (Mission 27)."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import statistics
from collections import Counter
from typing import Any

from core.types import utc_now  # noqa: F401 - re-exported for sibling modules

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "into", "your", "you",
        "tool", "tools", "using", "use", "used", "returns", "return", "given", "input",
        "output", "params", "param", "dict", "string", "list", "data", "value", "values",
        "created", "create", "generate", "generated", "simple", "helper", "function",
    }
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def canonical_capability(text: str) -> str:
    """Return a stable snake_case capability key from free-form capability text."""
    tokens = [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in {"a", "an", "the", "to", "of", "for"}]
    if not tokens:
        tokens = ["capability"]
    return "_".join(tokens[:8])[:120]


def slug_identifier(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (text or "tool").lower()).strip("_")
    if not cleaned:
        cleaned = "tool"
    if cleaned[0].isdigit():
        cleaned = f"tool_{cleaned}"
    return cleaned[:120]


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", (text or "").lower())
    if remove_stopwords:
        filtered = [t for t in raw if len(t) >= 2 and t not in _STOPWORDS]
        return filtered or [t for t in raw if len(t) >= 2]
    return [t for t in raw if len(t) >= 2]


def jaccard(a: set[str] | list[str], b: set[str] | list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def cosine_counter(a: list[str], b: list[str]) -> float:
    ca, cb = Counter(a), Counter(b)
    if not ca and not cb:
        return 1.0
    if not ca or not cb:
        return 0.0
    dot = sum(ca[k] * cb.get(k, 0) for k in ca)
    na = math.sqrt(sum(v * v for v in ca.values()))
    nb = math.sqrt(sum(v * v for v in cb.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def char_ngram_similarity(a: str, b: str, n: int = 3) -> float:
    a_norm = re.sub(r"\s+", " ", (a or "").lower()).strip()
    b_norm = re.sub(r"\s+", " ", (b or "").lower()).strip()
    if not a_norm or not b_norm:
        return 0.0
    if a_norm == b_norm:
        return 1.0
    ga = {a_norm[i : i + n] for i in range(max(len(a_norm) - n + 1, 0))}
    gb = {b_norm[i : i + n] for i in range(max(len(b_norm) - n + 1, 0))}
    return jaccard(ga, gb)


def description_similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    token_sim = 0.6 * cosine_counter(tokenize(a), tokenize(b)) + 0.4 * jaccard(tokenize(a), tokenize(b))
    ngram = char_ngram_similarity(a, b)
    return round(max(0.0, min(1.0, 0.7 * token_sim + 0.3 * ngram)), 4)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return round(float(values[0]), 3)
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    floor = int(math.floor(k))
    ceil = int(math.ceil(k))
    if floor == ceil:
        return round(float(ordered[floor]), 3)
    return round(float(ordered[floor] + (ordered[ceil] - ordered[floor]) * (k - floor)), 3)


def mean(values: list[float]) -> float:
    return round(float(statistics.fmean(values)), 3) if values else 0.0


def parse_weights(raw: str | dict[str, float] | None, defaults: dict[str, float] | None = None) -> dict[str, float]:
    defaults = defaults or {
        "reliability": 0.40,
        "performance": 0.25,
        "code_quality": 0.15,
        "resource_efficiency": 0.10,
        "maintainability": 0.10,
    }
    if isinstance(raw, dict):
        parsed = {str(k).strip(): float(v) for k, v in raw.items() if isinstance(v, (int, float))}
    else:
        parsed = {}
        for part in str(raw or "").split(","):
            if "=" not in part:
                continue
            key, _, val = part.partition("=")
            try:
                parsed[key.strip()] = float(val.strip())
            except ValueError:
                continue
    if not parsed or any(v < 0 for v in parsed.values()) or sum(parsed.values()) <= 0:
        return dict(defaults)
    # Always score all five weighted dimensions so one omitted key cannot silently drop out.
    for key, val in defaults.items():
        parsed.setdefault(key, val)
    total = sum(parsed.values())
    return {key: round(val / total, 4) for key, val in parsed.items()}


def schema_signature(schema: Any) -> dict[str, Any]:
    """Structural signature of a JSON Schema independent of descriptions/examples."""
    if not isinstance(schema, dict):
        return {"type": "", "properties": [], "required": [], "items": None}

    def _type_of(node: Any) -> str:
        if not isinstance(node, dict):
            return ""
        typ = node.get("type", "")
        if isinstance(typ, list):
            return "|".join(sorted(str(t) for t in typ))
        return str(typ)

    props_raw = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    props: dict[str, Any] = {}
    for key in sorted(props_raw):
        node = props_raw[key]
        props[key] = {
            "type": _type_of(node),
            "keys": sorted((node.get("properties") or {}).keys()) if isinstance(node, dict) and isinstance(node.get("properties"), dict) else [],
            "items_type": _type_of(node.get("items")) if isinstance(node, dict) and isinstance(node.get("items"), dict) else "",
        }
    required = sorted(str(x) for x in (schema.get("required") or [])) if isinstance(schema.get("required"), list) else []
    items_type = _type_of(schema.get("items")) if isinstance(schema.get("items"), dict) else ""
    return {"type": _type_of(schema), "properties": props, "required": required, "items": items_type}


def schema_similarity(a: Any, b: Any) -> float:
    sa, sb = schema_signature(a), schema_signature(b)
    if sa == sb:
        return 1.0
    type_score = 1.0 if sa["type"] == sb["type"] else 0.0
    req_score = jaccard(sa["required"], sb["required"])
    items_score = 1.0 if sa["items"] == sb["items"] else 0.0
    pa, pb = sa["properties"], sb["properties"]
    if not pa and not pb:
        prop_score = 1.0
    elif not pa or not pb:
        prop_score = 0.0
    else:
        # Match property names, giving partial credit for type-compatible fields with similar names.
        names = jaccard(pa.keys(), pb.keys())
        type_matches = 0
        for key in set(pa) & set(pb):
            if pa[key]["type"] == pb[key]["type"]:
                type_matches += 1
        type_score_props = type_matches / max(len(set(pa) | set(pb)), 1)
        prop_score = 0.7 * names + 0.3 * type_score_props
    return round(max(0.0, min(1.0, 0.45 * prop_score + 0.25 * req_score + 0.15 * items_score + 0.15 * type_score)), 4)


def behavior_signature(source_code: str | None) -> dict[str, Any]:
    """Extract a normalized AST/behavior token multiset for structural comparison."""
    if not source_code:
        return {"tokens": [], "imports": [], "calls": [], "operators": [], "has_run": False}
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return {"tokens": [], "imports": [], "calls": [], "operators": [], "has_run": False, "parse_error": True}
    tokens: list[str] = []
    imports: list[str] = []
    calls: list[str] = []
    operators: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name.split(".", 1)[0])
                tokens.append(f"import:{alias.name.split('.', 1)[0]}")
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".", 1)[0]
            imports.append(top)
            for alias in node.names:
                imports.append(f"{top}.{alias.name}")
                tokens.append(f"from:{top}:{alias.name}")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                calls.append(func.id)
                tokens.append(f"call:{func.id}")
            elif isinstance(func, ast.Attribute):
                calls.append(func.attr)
                tokens.append(f"callattr:{func.attr}")
        elif isinstance(node, ast.BinOp):
            op = type(node.op).__name__
            operators.append(op)
            tokens.append(f"op:{op}")
        elif isinstance(node, ast.Compare):
            for op in node.ops:
                name = type(op).__name__
                operators.append(name)
                tokens.append(f"cmp:{name}")
        elif isinstance(node, ast.BoolOp):
            name = type(node.op).__name__
            tokens.append(f"bool:{name}")
        elif isinstance(node, ast.Subscript):
            tokens.append("subscript")
        elif isinstance(node, ast.ListComp):
            tokens.append("listcomp")
        elif isinstance(node, ast.DictComp):
            tokens.append("dictcomp")
        elif isinstance(node, ast.SetComp):
            tokens.append("setcomp")
        elif isinstance(node, ast.GeneratorExp):
            tokens.append("genexp")
        elif isinstance(node, ast.If):
            tokens.append("if")
        elif isinstance(node, ast.For):
            tokens.append("for")
        elif isinstance(node, ast.While):
            tokens.append("while")
        elif isinstance(node, ast.Try):
            tokens.append("try")
    has_run = any(isinstance(node, ast.FunctionDef) and node.name == "run" for node in ast.walk(tree))
    return {
        "tokens": tokens,
        "imports": sorted(set(imports)),
        "calls": sorted(set(calls)),
        "operators": sorted(set(operators)),
        "has_run": has_run,
        "node_count": sum(1 for _ in ast.walk(tree)),
        "parse_error": False,
    }


def behavior_similarity(source_a: str | None, source_b: str | None) -> float:
    sa, sb = behavior_signature(source_a), behavior_signature(source_b)
    if sa.get("parse_error") or sb.get("parse_error"):
        return 0.0
    if not sa["tokens"] and not sb["tokens"]:
        return 0.0
    token_sim = 0.55 * cosine_counter(sa["tokens"], sb["tokens"]) + 0.45 * jaccard(sa["tokens"], sb["tokens"])
    import_sim = jaccard(sa["imports"], sb["imports"])
    call_sim = jaccard(sa["calls"], sb["calls"])
    return round(max(0.0, min(1.0, 0.65 * token_sim + 0.2 * import_sim + 0.15 * call_sim)), 4)


def probe_similarity(outputs_a: list[Any], outputs_b: list[Any]) -> float | None:
    if not outputs_a or not outputs_b:
        return None
    n = min(len(outputs_a), len(outputs_b))
    matches = sum(1 for i in range(n) if canonical_json(outputs_a[i]) == canonical_json(outputs_b[i]))
    return round(matches / n, 4)


def code_metrics(source_code: str | None) -> dict[str, Any]:
    """Lightweight static code quality and maintainability metrics."""
    if not source_code:
        return {
            "lines": 0,
            "code_lines": 0,
            "comment_lines": 0,
            "functions": 0,
            "docstrings": 0,
            "max_function_lines": 0,
            "branch_nodes": 0,
            "has_type_annotations": False,
            "code_quality_score": 0.4,
            "maintainability_score": 0.4,
        }
    lines = source_code.splitlines()
    code_lines = [ln for ln in lines if ln.strip() and not ln.strip().startswith("#")]
    comment_lines = [ln for ln in lines if ln.strip().startswith("#")]
    functions = 0
    docstrings = 0
    max_fn_lines = 0
    branch_nodes = 0
    annotated = False
    parse_ok = True
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        parse_ok = False
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions += 1
                if ast.get_docstring(node):
                    docstrings += 1
                end_lineno = getattr(node, "end_lineno", node.lineno)
                max_fn_lines = max(max_fn_lines, int(end_lineno - node.lineno + 1))
                if node.returns is not None or any(arg.annotation is not None for arg in node.args.args):
                    annotated = True
            elif isinstance(node, (ast.If, ast.For, ast.While, ast.Try, ast.BoolOp, ast.IfExp)):
                branch_nodes += 1
        if ast.get_docstring(tree) or (functions and docstrings >= functions):
            pass
    # Scores are intentionally simple, deterministic and bounded in [0, 1].
    quality = 1.0
    if not parse_ok:
        quality -= 0.6
    if functions == 0:
        quality -= 0.15
    if len(code_lines) > 120:
        quality -= 0.15
    if max_fn_lines > 80:
        quality -= 0.15
    if branch_nodes > 25:
        quality -= 0.1
    quality = round(max(0.0, min(1.0, quality)), 4)
    maintain = 0.45
    if functions:
        maintain += 0.2 * (docstrings / functions)
    maintain += 0.15 if annotated else 0.0
    if len(lines):
        maintain += 0.1 * min(1.0, (comment_lines.__len__() + docstrings) / max(1, len(code_lines) / 12))
    maintain -= 0.05 * max(0, (len(code_lines) - 150) / 150)
    maintain -= 0.05 * max(0, (max_fn_lines - 80) / 80)
    maintain = round(max(0.0, min(1.0, maintain)), 4)
    return {
        "lines": len(lines),
        "code_lines": len(code_lines),
        "comment_lines": len(comment_lines),
        "functions": functions,
        "docstrings": docstrings,
        "max_function_lines": max_fn_lines,
        "branch_nodes": branch_nodes,
        "has_type_annotations": annotated,
        "code_quality_score": quality,
        "maintainability_score": maintain,
    }


def sanitize_id_list(values: Any, limit: int = 100) -> list[str]:
    if not isinstance(values, list):
        return []
    return [str(v).strip()[:80] for v in values[:limit] if str(v).strip()]


def iso(dt: Any) -> str | None:
    return dt.isoformat() if dt else None
