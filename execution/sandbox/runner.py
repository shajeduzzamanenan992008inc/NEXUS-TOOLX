"""Isolated subprocess sandbox runner for untrusted/generated Python tools.

Defense-in-depth controls applied by the built-in development backend:
1. Mandatory AST static analysis allowlist before spawning.
2. Minimal stripped environment (zero host secrets exposed).
3. Ephemeral isolated working directory cleaned up after exit.
4. Runtime memory limit monitoring and hard timeout termination via psutil.
5. Output truncation cap to prevent memory exhaustion.
6. Explicit reporting of isolation mode (`isolated_subprocess_ast_sandbox`).

Backends are pluggable via ``register_sandbox_backend``. Production refuses to
run on the development subprocess backend: a hardened backend (for example a
container/microVM runtime) must be explicitly registered and configured via
``SANDBOX_BACKEND``. Missing or non-hardened production backends fail closed;
the runner never silently downgrades to a weaker isolation mode.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from core.config import get_settings
from core.errors import SandboxExecutionError, SecurityViolationError
from execution.sandbox.static_analyzer import ALLOWED_IMPORTS, analyze_python_code

_MAX_OUTPUT_BYTES = 256_000

DEVELOPMENT_SANDBOX_BACKEND = "isolated_subprocess_ast_sandbox"


@dataclass
class SandboxResult:
    ok: bool
    output: dict[str, Any] | Any
    error: str | None
    duration_ms: float
    peak_memory_mb: float
    sandbox_mode: str = DEVELOPMENT_SANDBOX_BACKEND
    timed_out: bool = False
    memory_exceeded: bool = False
    output_exceeded: bool = False
    static_report: dict[str, Any] | None = None
    attestation: dict[str, Any] | None = None


@dataclass(frozen=True)
class SandboxBackend:
    """Registered sandbox execution backend and its declared isolation properties."""

    name: str
    runner: Callable[..., SandboxResult]
    hardened: bool
    isolation_class: str
    attestation: dict[str, Any]
    availability: Callable[[], dict[str, Any]] | None = None


_BACKENDS: dict[str, SandboxBackend] = {}
_builtin_backends_loaded = False


def register_sandbox_backend(
    name: str,
    runner: Callable[..., SandboxResult],
    *,
    hardened: bool,
    isolation_class: str,
    attestation: dict[str, Any] | None = None,
    availability: Callable[[], dict[str, Any]] | None = None,
) -> SandboxBackend:
    """Register an execution backend (used by hardened production deployments/tests)."""
    normalized = (name or "").strip().lower()
    if not normalized:
        raise ValueError("Sandbox backend name is required.")
    backend = SandboxBackend(
        name=normalized,
        runner=runner,
        hardened=bool(hardened),
        isolation_class=isolation_class,
        attestation=dict(attestation or {"class": isolation_class, "hardened": bool(hardened)}),
        availability=availability,
    )
    _BACKENDS[normalized] = backend
    return backend


def _load_builtin_backends() -> None:
    """Import built-in hardened backends lazily (registers them once)."""
    global _builtin_backends_loaded
    if _builtin_backends_loaded:
        return
    _builtin_backends_loaded = True
    # Optional hardened backend import failure must not break the dev backend.
    with contextlib.suppress(Exception):
        import execution.sandbox.hardened_backend  # noqa: F401


def _backend_availability(backend: SandboxBackend) -> dict[str, Any]:
    if backend.availability is None:
        return {"available": True, "isolation_attested": True, "reason": "ok"}
    try:
        result = backend.availability()
        return dict(result) if isinstance(result, dict) else {"available": False, "reason": "probe-error"}
    except Exception as exc:  # noqa: BLE001 - availability probing never crashes
        return {"available": False, "reason": f"probe-error:{type(exc).__name__}"}


def available_sandbox_backends() -> list[dict[str, Any]]:
    """Return capability/attestation metadata for all registered backends."""
    _load_builtin_backends()
    rows: list[dict[str, Any]] = []
    for backend in _BACKENDS.values():
        availability = _backend_availability(backend)
        rows.append(
            {
                "name": backend.name,
                "hardened": backend.hardened,
                "isolation_class": backend.isolation_class,
                "attestation": dict(backend.attestation),
                "available": bool(availability.get("available", False)),
                "availability": availability,
            }
        )
    return rows


def sandbox_capabilities() -> dict[str, Any]:
    """Describe the configured sandbox backend and production readiness."""
    _load_builtin_backends()
    settings = get_settings()
    configured = (settings.sandbox_backend or "").strip().lower()
    backend = _BACKENDS.get(configured)
    availability = _backend_availability(backend) if backend else {"available": False, "reason": "backend-not-registered"}
    available = bool(backend is not None and availability.get("available", False))
    hardened = bool(backend and backend.hardened)
    attested = bool(availability.get("isolation_attested", False)) if hardened else False
    return {
        "configured_backend": configured,
        "available": available,
        "hardened": hardened,
        "isolation_class": backend.isolation_class if backend else "unavailable",
        "attestation": dict(backend.attestation) if backend else None,
        "availability": availability,
        "isolation_attested": attested,
        "environment": settings.app_env,
        "production_ready": bool(backend and hardened and available and attested),
        "backends": available_sandbox_backends(),
    }


def _kill_process_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
        for child in parent.children(recursive=True):
            child.kill()
        parent.kill()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass


def _execute_isolated_subprocess(
    source_code: str,
    params: dict[str, Any],
    *,
    timeout_seconds: float | None = None,
    memory_limit_mb: int | None = None,
) -> SandboxResult:
    """Built-in development backend: AST analysis + isolated subprocess execution."""
    settings = get_settings()
    timeout = timeout_seconds if timeout_seconds is not None else settings.sandbox_timeout_seconds
    mem_limit = memory_limit_mb if memory_limit_mb is not None else settings.sandbox_memory_mb

    analysis = analyze_python_code(source_code, require_run_entrypoint=True)
    if not analysis.passed:
        raise SecurityViolationError(
            "Tool source failed static security analysis and was blocked from execution.",
            details={"static_analysis": analysis.to_dict()},
        )

    base_dir = settings.sandbox_path
    work_dir = Path(tempfile.mkdtemp(prefix="nx_sbx_", dir=str(base_dir)))
    tool_file = work_dir / "tool.py"
    boot_file = work_dir / "_bootstrap.py"
    tool_file.write_text(source_code, encoding="utf-8")

    # Capture real open/compile/exec BEFORE deleting builtins.
    bootstrap_code = (
        "import builtins, json, sys\n"
        f"ALLOWED_IMPORTS = {set(ALLOWED_IMPORTS)!r}\n"
        "_real_import = builtins.__import__\n"
        "_real_compile = builtins.compile\n"
        "_real_exec = builtins.exec\n"
        "_real_open = builtins.open\n"
        "# Preload allow-listed stdlib modules (and their internal helper modules)\n"
        "# before the import hook is installed so lazy internal imports such as\n"
        "# _io/_sre never trip the allowlist during tool execution.\n"
        "for _allowed_mod in sorted(ALLOWED_IMPORTS):\n"
        "    try:\n"
        "        _real_import(_allowed_mod)\n"
        "    except Exception:\n"
        "        pass\n"
        "def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):\n"
        "    top = name.split('.', 1)[0]\n"
        "    if level != 0 or top not in ALLOWED_IMPORTS:\n"
        "        raise ImportError(f'Sandbox blocked import: {name}')\n"
        "    return _real_import(name, globals, locals, fromlist, level)\n"
        "def _main():\n"
        f"    raw_in = sys.stdin.read({_MAX_OUTPUT_BYTES})\n"
        "    payload = json.loads(raw_in) if raw_in.strip() else {}\n"
        "    with _real_open(sys.argv[1], 'r', encoding='utf-8') as f:\n"
        "        src = f.read()\n"
        "    builtins.__import__ = _safe_import\n"
        "    for b in ('eval', 'exec', 'compile', 'open', 'input', 'breakpoint'):\n"
        "        if hasattr(builtins, b):\n"
        "            delattr(builtins, b)\n"
        "    ns = {'__name__': 'nexus_sandbox_tool'}\n"
        "    _real_exec(_real_compile(src, 'tool.py', 'exec'), ns)\n"
        "    fn = ns.get('run')\n"
        "    if not callable(fn):\n"
        "        raise ValueError('Tool must define callable run(params)')\n"
        "    result = fn(payload)\n"
        "    sys.stdout.write(json.dumps({'ok': True, 'result': result}, default=str))\n"
        "if __name__ == '__main__':\n"
        "    try:\n"
        "        _main()\n"
        "    except Exception as exc:\n"
        "        sys.stdout.write(json.dumps({'ok': False, 'error': f'{type(exc).__name__}: {exc}'}))\n"
        "        sys.exit(1)\n"
    )
    boot_file.write_text(bootstrap_code, encoding="utf-8")

    # Minimal clean environment — never pass host API keys, JWT secrets, or DB URLs!
    minimal_env: dict[str, str] = {
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    if os.name == "nt":
        for k in ("SYSTEMROOT", "WINDIR"):
            if k in os.environ:
                minimal_env[k] = os.environ[k]
    else:
        minimal_env["PATH"] = "/usr/local/bin:/usr/bin:/bin"

    start = time.perf_counter()
    peak_mb = 0.0
    mem_exceeded = False
    timed_out = False
    stop_event = threading.Event()

    try:
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-I", str(boot_file), str(tool_file)],
            cwd=str(work_dir),
            env=minimal_env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )

        def _monitor_memory() -> None:
            nonlocal peak_mb, mem_exceeded
            while not stop_event.is_set() and proc.poll() is None:
                try:
                    p = psutil.Process(proc.pid)
                    rss = p.memory_info().rss
                    for child in p.children(recursive=True):
                        rss += child.memory_info().rss
                    mb = rss / (1024 * 1024)
                    if mb > peak_mb:
                        peak_mb = mb
                    if mb > mem_limit:
                        mem_exceeded = True
                        _kill_process_tree(proc.pid)
                        break
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break
                time.sleep(0.05)

        monitor = threading.Thread(target=_monitor_memory, daemon=True)
        monitor.start()

        input_json = json.dumps(params, default=str)
        try:
            stdout_data, stderr_data = proc.communicate(input=input_json, timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_process_tree(proc.pid)
            stdout_data, stderr_data = proc.communicate()
        finally:
            stop_event.set()
            monitor.join(timeout=1.0)

        duration_ms = (time.perf_counter() - start) * 1000.0
        stdout_data = (stdout_data or "")[:_MAX_OUTPUT_BYTES]
        stderr_data = (stderr_data or "")[:4096]

        if timed_out:
            return SandboxResult(
                ok=False,
                output=None,
                error=f"Execution timed out after {timeout:.1f}s.",
                duration_ms=duration_ms,
                peak_memory_mb=round(peak_mb, 2),
                timed_out=True,
                static_report=analysis.to_dict(),
            )
        if mem_exceeded:
            return SandboxResult(
                ok=False,
                output=None,
                error=f"Execution exceeded memory limit ({mem_limit} MB).",
                duration_ms=duration_ms,
                peak_memory_mb=round(peak_mb, 2),
                memory_exceeded=True,
                static_report=analysis.to_dict(),
            )

        try:
            parsed = json.loads(stdout_data) if stdout_data.strip() else {}
        except json.JSONDecodeError:
            raise SandboxExecutionError(
                "Sandbox tool returned invalid JSON output.",
                details={"stderr": stderr_data},
            ) from None

        if parsed.get("ok"):
            return SandboxResult(
                ok=True,
                output=parsed.get("result"),
                error=None,
                duration_ms=duration_ms,
                peak_memory_mb=round(peak_mb, 2),
                static_report=analysis.to_dict(),
            )
        return SandboxResult(
            ok=False,
            output=None,
            error=parsed.get("error") or stderr_data or "Sandbox execution failed.",
            duration_ms=duration_ms,
            peak_memory_mb=round(peak_mb, 2),
            static_report=analysis.to_dict(),
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


register_sandbox_backend(
    DEVELOPMENT_SANDBOX_BACKEND,
    _execute_isolated_subprocess,
    hardened=False,
    isolation_class="process_ast_allowlist_development",
    attestation={
        "class": "process_ast_allowlist_development",
        "hardened": False,
        "note": "Development/single-tenant isolation only; not a hardened production boundary.",
    },
)


def resolve_sandbox_backend(settings: Any | None = None) -> SandboxBackend:
    """Resolve the configured backend, failing closed when unavailable or unsafe."""
    _load_builtin_backends()
    cfg = settings or get_settings()
    name = (cfg.sandbox_backend or "").strip().lower()
    backend = _BACKENDS.get(name)
    if backend is None:
        raise SecurityViolationError(
            f"Configured sandbox backend '{name}' is not available; refusing to execute untrusted code.",
            details={"sandbox_backend": name, "available": sorted(_BACKENDS)},
        )
    availability = _backend_availability(backend)
    if not availability.get("available", False):
        # Audit failure must not change fail-closed behavior.
        with contextlib.suppress(Exception):
            from execution.sandbox.hardened_backend import write_sandbox_audit

            write_sandbox_audit(
                {
                    "backend": name,
                    "outcome": "blocked",
                    "reason": availability.get("reason", "unavailable"),
                    "stage": "backend_resolution",
                }
            )
        raise SecurityViolationError(
            f"Sandbox backend '{name}' is unavailable on this host "
            f"({availability.get('reason', 'unavailable')}); refusing execution; no host fallback is permitted.",
            details={
                "sandbox_backend": name,
                "hardened": backend.hardened,
                "reason": availability.get("reason", "unavailable"),
                "availability": availability,
            },
        )
    if cfg.is_production and not backend.hardened:
        raise SecurityViolationError(
            f"Sandbox backend '{name}' is not a hardened production isolation boundary; "
            "refusing execution in production. Register and configure a hardened backend "
            "(for example a container/microVM runtime) via SANDBOX_BACKEND.",
            details={
                "sandbox_backend": name,
                "hardened": backend.hardened,
                "isolation_class": backend.isolation_class,
            },
        )
    if cfg.is_production and not availability.get("isolation_attested", False):
        raise SecurityViolationError(
            f"Sandbox backend '{name}' has not passed real isolation self-tests; "
            "refusing hardened production execution until the sandbox self-test attestation passes.",
            details={
                "sandbox_backend": name,
                "hardened": backend.hardened,
                "availability": availability,
            },
        )
    return backend


def execute_python_in_sandbox(
    source_code: str,
    params: dict[str, Any],
    *,
    timeout_seconds: float | None = None,
    memory_limit_mb: int | None = None,
) -> SandboxResult:
    """Validate and run Python tool source using the configured sandbox backend."""
    settings = get_settings()
    backend = resolve_sandbox_backend(settings)
    result = backend.runner(
        source_code,
        params,
        timeout_seconds=timeout_seconds,
        memory_limit_mb=memory_limit_mb,
    )
    result.sandbox_mode = backend.name
    result.attestation = dict(backend.attestation)
    return result
