"""AST-based static security analyzer for generated/imported Python tool code.

Static analysis reduces risk but does NOT guarantee complete safety; always pair
with isolated subprocess/container execution and least-privilege policies.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass, field

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        "math",
        "statistics",
        "json",
        "re",
        "datetime",
        "decimal",
        "fractions",
        "collections",
        "itertools",
        "functools",
        "string",
        "textwrap",
        "hashlib",
        "base64",
        "csv",
        "io",
        "typing",
        "dataclasses",
        "enum",
        "unicodedata",
        "difflib",
        "uuid",
        "heapq",
        "bisect",
    }
)

BLOCKED_IMPORTS: frozenset[str] = frozenset(
    {
        "os",
        "sys",
        "subprocess",
        "socket",
        "shutil",
        "ctypes",
        "multiprocessing",
        "threading",
        "asyncio",
        "urllib",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "ftplib",
        "smtplib",
        "telnetlib",
        "pickle",
        "marshal",
        "shelve",
        "importlib",
        "builtins",
        "__builtin__",
        "pathlib",
        "glob",
        "tempfile",
        "signal",
        "resource",
        "pty",
        "fcntl",
        "winreg",
        "msvcrt",
        "sqlite3",
        "psycopg",
        "sqlalchemy",
    }
)

BLOCKED_CALLS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "memoryview",
    }
)

BLOCKED_ATTR_PREFIXES = ("__class__", "__subclasses__", "__bases__", "__mro__", "__globals__", "__builtins__", "__code__", "__closure__", "__dict__", "__loader__", "__spec__")


@dataclass
class StaticAnalysisFinding:
    severity: str  # "critical" | "high" | "medium" | "low"
    rule: str
    line: int
    message: str


@dataclass
class StaticAnalysisResult:
    passed: bool
    code_hash: str
    findings: list[StaticAnalysisFinding] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    has_run_entrypoint: bool = False
    summary: str = ""

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "code_hash": self.code_hash,
            "has_run_entrypoint": self.has_run_entrypoint,
            "imports": self.imports,
            "summary": self.summary,
            "findings": [
                {"severity": f.severity, "rule": f.rule, "line": f.line, "message": f.message}
                for f in self.findings
            ],
        }


def analyze_python_code(source_code: str, *, require_run_entrypoint: bool = True) -> StaticAnalysisResult:
    """Parse and inspect Python tool source code for unsafe constructs."""
    code_hash = hashlib.sha256(source_code.encode("utf-8")).hexdigest()
    findings: list[StaticAnalysisFinding] = []
    imports: list[str] = []

    if len(source_code) > 200_000:
        findings.append(
            StaticAnalysisFinding("high", "code_size_limit", 1, "Source code exceeds 200KB limit.")
        )
        return StaticAnalysisResult(
            passed=False,
            code_hash=code_hash,
            findings=findings,
            summary="Source code rejected: exceeds maximum size.",
        )

    try:
        tree = ast.parse(source_code)
    except SyntaxError as exc:
        findings.append(
            StaticAnalysisFinding("critical", "syntax_error", exc.lineno or 1, f"Syntax error: {exc.msg}")
        )
        return StaticAnalysisResult(
            passed=False,
            code_hash=code_hash,
            findings=findings,
            summary=f"Syntax error on line {exc.lineno or 1}.",
        )

    has_run = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "run":
            has_run = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                imports.append(alias.name)
                if top in BLOCKED_IMPORTS:
                    findings.append(
                        StaticAnalysisFinding(
                            "critical", "blocked_import", node.lineno, f"Blocked import '{alias.name}'."
                        )
                    )
                elif top not in ALLOWED_IMPORTS:
                    findings.append(
                        StaticAnalysisFinding(
                            "high",
                            "unapproved_import",
                            node.lineno,
                            f"Import '{alias.name}' is not in the sandbox allowlist.",
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            top = module.split(".", 1)[0]
            if node.level > 0:
                findings.append(
                    StaticAnalysisFinding("high", "relative_import", node.lineno, "Relative imports are disallowed.")
                )
            elif top:
                imports.append(module)
                if top in BLOCKED_IMPORTS:
                    findings.append(
                        StaticAnalysisFinding(
                            "critical", "blocked_import", node.lineno, f"Blocked import from '{module}'."
                        )
                    )
                elif top not in ALLOWED_IMPORTS:
                    findings.append(
                        StaticAnalysisFinding(
                            "high",
                            "unapproved_import",
                            node.lineno,
                            f"Import from '{module}' is not in the sandbox allowlist.",
                        )
                    )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
                findings.append(
                    StaticAnalysisFinding(
                        "critical", "blocked_call", node.lineno, f"Blocked builtin call '{node.func.id}()'."
                    )
                )
        elif isinstance(node, ast.Attribute):
            if node.attr in BLOCKED_ATTR_PREFIXES or (node.attr.startswith("__") and node.attr.endswith("__")):
                findings.append(
                    StaticAnalysisFinding(
                        "critical", "dunder_escape", node.lineno, f"Blocked dunder attribute access '{node.attr}'."
                    )
                )
        elif isinstance(node, ast.While) and isinstance(node.test, ast.Constant) and bool(node.test.value):
            findings.append(
                StaticAnalysisFinding(
                    "medium", "unbounded_loop", node.lineno, "Unconditional 'while True' loop requires review."
                )
            )

    if require_run_entrypoint and not has_run:
        findings.append(
            StaticAnalysisFinding(
                "high", "missing_entrypoint", 1, "Tool module must define `def run(params: dict) -> dict`."
            )
        )

    has_blocking = any(f.severity in {"critical", "high"} for f in findings)
    return StaticAnalysisResult(
        passed=not has_blocking,
        code_hash=code_hash,
        findings=findings,
        imports=sorted(set(imports)),
        has_run_entrypoint=has_run,
        summary="Static analysis passed." if not has_blocking else f"Blocked with {len(findings)} finding(s).",
    )
