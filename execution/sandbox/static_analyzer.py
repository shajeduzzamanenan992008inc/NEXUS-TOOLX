"""AST-based static security analyzer for generated/imported Python tool code.

Static analysis reduces risk but does NOT guarantee complete safety; always pair
with isolated subprocess/container execution and least-privilege policies.
"""

from __future__ import annotations

import ast
import hashlib
import re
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

# Names that are dangerous even when merely referenced (not only called), because
# they can be passed around, stored, or reached through globals/builtins.
BLOCKED_NAMES: frozenset[str] = frozenset(
    {
        "__builtins__",
        "__import__",
        "__loader__",
        "__spec__",
        "__package__",
        "eval",
        "exec",
        "compile",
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

# Method calls that indicate filesystem, process or network escape attempts.
DANGEROUS_METHOD_CALLS: frozenset[str] = frozenset(
    {
        "system",
        "popen",
        "fork",
        "spawn",
        "spawnl",
        "spawnle",
        "spawnlp",
        "spawnv",
        "spawnve",
        "spawnvp",
        "execv",
        "execve",
        "execl",
        "execle",
        "execlp",
        "rmtree",
        "unlink",
        "urlopen",
        "socket",
        "connect",
        "create_connection",
        "read_text",
        "write_text",
        "read_bytes",
        "write_bytes",
    }
)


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


def analyze_python_code(
    source_code: str,
    *,
    require_run_entrypoint: bool = True,
    max_code_bytes: int = 200_000,
) -> StaticAnalysisResult:
    """Parse and inspect Python tool source code for unsafe constructs."""
    code_hash = hashlib.sha256(source_code.encode("utf-8")).hexdigest()
    findings: list[StaticAnalysisFinding] = []
    imports: list[str] = []

    if len(source_code.encode("utf-8")) > max_code_bytes:
        findings.append(
            StaticAnalysisFinding(
                "high",
                "code_size_limit",
                1,
                f"Source code exceeds {max_code_bytes} byte limit.",
            )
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
            if any(alias.name == "*" for alias in node.names):
                findings.append(
                    StaticAnalysisFinding(
                        "high", "star_import", node.lineno, "Wildcard imports are disallowed."
                    )
                )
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
        elif isinstance(node, ast.Name):
            if node.id in BLOCKED_NAMES:
                findings.append(
                    StaticAnalysisFinding(
                        "critical",
                        "blocked_name",
                        node.lineno,
                        f"Blocked reference to '{node.id}'.",
                    )
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
                findings.append(
                    StaticAnalysisFinding(
                        "critical", "blocked_call", node.lineno, f"Blocked builtin call '{node.func.id}()'."
                    )
                )
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr in DANGEROUS_METHOD_CALLS or node.func.attr.startswith("spawn") or node.func.attr.startswith("exec"):
                    findings.append(
                        StaticAnalysisFinding(
                            "critical",
                            "dangerous_method_call",
                            node.lineno,
                            f"Blocked potentially dangerous method call '.{node.func.attr}()'.",
                        )
                    )
                elif node.func.attr == "format":
                    # str.format can traverse attributes from format strings, a classic
                    # sandbox escape (e.g. "{0.__class__}"). Reject dunder/attribute access.
                    literal_args = [
                        arg.value
                        for arg in node.args
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                    ]
                    if any("__" in text or re.search(r"\{\s*\d+\.", text) for text in literal_args):
                        findings.append(
                            StaticAnalysisFinding(
                                "critical",
                                "format_string_escape",
                                node.lineno,
                                "Blocked attribute-traversing str.format() call.",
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
