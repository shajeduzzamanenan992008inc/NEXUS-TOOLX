"""Hardened container-backed sandbox backend (Docker / Podman).

This is a real isolation backend. It never falls back to host execution: when
the configured container runtime or sandbox image is unavailable, execution
raises ``SecurityViolationError`` and production remains blocked.

Isolation controls applied to every run:

* filesystem: container root is ``--read-only``; only a read-only bind mount of
  the generated tool directory is visible; a small ``noexec,nosuid`` tmpfs is
  available at ``/tmp``.
* network: ``--network none`` (no interfaces or egress).
* process: separate container with all Linux capabilities dropped,
  ``no-new-privileges``, a non-root user, and a PID limit.
* resources: cgroup memory/swap limit, CPU quota, RLIMIT_CPU, file descriptor
  limit, wall-clock timeout, and bounded output capture.
* secrets: the container receives only explicit minimal variables; host
  environment, API keys, database URLs, and JWT secrets are never inherited.
* cleanup: the container is force-removed and the host temp directory deleted.
* audit: every run appends a structured JSON line to the sandbox audit log.

Production readiness also requires a passing real isolation self-test recorded
by ``scripts/sandbox_isolation_selftest.py``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.config import get_settings
from core.errors import SandboxExecutionError, SecurityViolationError
from execution.sandbox.runner import SandboxResult, register_sandbox_backend
from execution.sandbox.static_analyzer import ALLOWED_IMPORTS, analyze_python_code

logger = logging.getLogger(__name__)

CONTAINER_HARDENED_BACKEND_NAME = "hardened_container_microvm"

_RUNTIME_CACHE: dict[str, Any] = {"key": "", "value": None, "checked_at": 0.0}
_RUNTIME_CACHE_TTL_SECONDS = 30.0
_AUDIT_LOCK = threading.Lock()


def _minimal_host_env() -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE"):
            if key in os.environ:
                env[key] = os.environ[key]
    return env


def detect_container_runtime(*, force: bool = False) -> dict[str, Any]:
    """Detect a working Docker or Podman runtime.

    Never uses a shell. Returns a structured result instead of raising so the
    caller can fail closed with an explicit reason.
    """
    settings = get_settings()
    configured = (getattr(settings, "sandbox_container_runtime", "") or "").strip()
    cache_key = configured or "auto"
    now = time.monotonic()
    if (
        not force
        and _RUNTIME_CACHE["key"] == cache_key
        and _RUNTIME_CACHE["value"] is not None
        and now - float(_RUNTIME_CACHE["checked_at"]) < _RUNTIME_CACHE_TTL_SECONDS
    ):
        return dict(_RUNTIME_CACHE["value"])

    candidates = [configured] if configured else ["docker", "podman"]
    result: dict[str, Any] = {
        "available": False,
        "runtime": None,
        "executable": None,
        "version": None,
        "reason": "container-runtime-not-found",
    }
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if not resolved:
            continue
        try:
            info = subprocess.run(  # noqa: S603 - fixed runtime probe, no shell, bounded timeout
                [resolved, "info"],
                capture_output=True,
                timeout=5,
                check=False,
                shell=False,
                env=_minimal_host_env(),
            )
        except (OSError, subprocess.TimeoutExpired):
            result["reason"] = "container-runtime-probe-failed"
            continue
        if info.returncode != 0:
            result["reason"] = "container-runtime-daemon-unavailable"
            continue
        version = ""
        try:
            ver = subprocess.run(  # noqa: S603 - fixed runtime probe, no shell, bounded timeout
                [resolved, "version"],
                capture_output=True,
                timeout=5,
                check=False,
                shell=False,
                env=_minimal_host_env(),
            )
            text = (ver.stdout or ver.stderr or b"").decode("utf-8", errors="replace").strip()
            version = text.splitlines()[0][:160] if text else ""
        except (OSError, subprocess.TimeoutExpired):
            version = ""
        result = {
            "available": True,
            "runtime": Path(resolved).name.lower().replace(".exe", ""),
            "executable": resolved,
            "version": version,
            "reason": "ok",
        }
        break

    _RUNTIME_CACHE["key"] = cache_key
    _RUNTIME_CACHE["value"] = dict(result)
    _RUNTIME_CACHE["checked_at"] = now
    return result


def _attestation_path() -> Path:
    settings = get_settings()
    raw = getattr(settings, "sandbox_isolation_attestation_file", "") or "./data/sandbox/isolation_attestation.json"
    return Path(raw)


def read_isolation_attestation() -> dict[str, Any] | None:
    path = _attestation_path()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _isolation_attested(runtime_info: dict[str, Any], image: str) -> bool:
    """True only when a real isolation self-test passed for this runtime+image."""
    record = read_isolation_attestation()
    if not record or not isinstance(record, dict):
        return False
    if not image or record.get("image") != image:
        return False
    if record.get("runtime") != runtime_info.get("runtime"):
        return False
    if record.get("executable") != runtime_info.get("executable"):
        return False
    checks = record.get("checks")
    if not isinstance(checks, dict) or not checks:
        return False
    required = (
        "filesystem_read_only",
        "host_file_not_visible",
        "network_blocked",
        "secrets_not_visible",
        "pids_limit_enforced",
        "memory_limit_enforced",
        "timeout_enforced",
        "output_limit_enforced",
    )
    if not all(checks.get(name) is True for name in required):
        return False
    return bool(record.get("passed") is True)


def hardened_backend_availability() -> dict[str, Any]:
    """Report runtime, image, and real isolation-attestation status."""
    settings = get_settings()
    runtime = detect_container_runtime()
    image = (getattr(settings, "sandbox_container_image", "") or "").strip()
    available = bool(runtime.get("available") and image)
    attested = bool(runtime.get("available") and image and _isolation_attested(runtime, image))
    reason = "ok"
    if not runtime.get("available"):
        reason = str(runtime.get("reason") or "container-runtime-unavailable")
    elif not image:
        reason = "sandbox-image-not-configured"
    elif not attested:
        reason = "isolation-selftest-not-passed"
    return {
        "available": available,
        "runtime": runtime.get("runtime"),
        "executable": runtime.get("executable"),
        "version": runtime.get("version"),
        "image": image or None,
        "image_configured": bool(image),
        "isolation_attested": attested,
        "reason": reason,
        "attestation_file": str(_attestation_path()),
    }


def _bootstrap_source() -> str:
    max_output = int(getattr(get_settings(), "sandbox_output_max_bytes", 256_000))
    return (
        "import builtins, json, sys\n"
        f"ALLOWED_IMPORTS = {set(ALLOWED_IMPORTS)!r}\n"
        "_real_import = builtins.__import__\n"
        "_real_compile = builtins.compile\n"
        "_real_exec = builtins.exec\n"
        "_real_open = builtins.open\n"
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
        f"    raw_in = sys.stdin.read({max_output})\n"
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


def write_sandbox_audit(event: dict[str, Any]) -> None:
    """Append a structured audit record for a hardened sandbox execution."""
    settings = get_settings()
    record = {"timestamp": datetime.now(UTC).isoformat(), **event}
    path = settings.sandbox_path / "sandbox_audit.jsonl"
    try:
        with _AUDIT_LOCK, path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:  # pragma: no cover - disk errors are logged
        logger.error("Failed to write sandbox audit log: %s", type(exc).__name__)
    logger.info("sandbox_hardened_audit", extra=record)


def _kill_container(runtime_exec: str, name: str) -> None:
    for action in ("kill", "rm"):
        args = [runtime_exec, action, name]
        if action == "rm":
            args.insert(2, "-f")
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(  # noqa: S603 - fixed runtime cleanup commands, no shell
                args,
                capture_output=True,
                timeout=5,
                check=False,
                shell=False,
                env=_minimal_host_env(),
            )


def _inspect_oom(runtime_exec: str, name: str) -> tuple[bool, int | None]:
    try:
        probe = subprocess.run(  # noqa: S603 - fixed runtime inspect command, no shell
            [runtime_exec, "inspect", "--format", "{{.State.OOMKilled}} {{.State.ExitCode}}", name],
            capture_output=True,
            timeout=5,
            check=False,
            shell=False,
            env=_minimal_host_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, None
    parts = (probe.stdout or b"").decode("utf-8", errors="replace").strip().split()
    if len(parts) != 2:
        return False, None
    return parts[0].lower() == "true", int(parts[1]) if parts[1].lstrip("-").isdigit() else None


def _read_limited(stream: Any, cap: int, exceeded: threading.Event, bucket: dict[str, Any]) -> None:
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = stream.read(4096)
            if not chunk:
                break
            if total < cap:
                take = chunk[: cap - total]
                chunks.append(take)
                total += len(take)
            if total >= cap and len(chunk) > 0:
                exceeded.set()
    except (OSError, ValueError):
        pass
    finally:
        bucket["data"] = b"".join(chunks)


def _execute_hardened_container(
    source_code: str,
    params: dict[str, Any],
    *,
    timeout_seconds: float | None = None,
    memory_limit_mb: int | None = None,
) -> SandboxResult:
    """Run generated Python inside a read-only, network-isolated container."""
    settings = get_settings()
    timeout = timeout_seconds if timeout_seconds is not None else settings.sandbox_timeout_seconds
    mem_limit = memory_limit_mb if memory_limit_mb is not None else settings.sandbox_memory_mb
    output_cap = int(getattr(settings, "sandbox_output_max_bytes", 256_000))
    pids_limit = int(getattr(settings, "sandbox_pids_limit", 64))
    cpu_limit = float(getattr(settings, "sandbox_cpu_limit", 1.0))
    cpu_seconds = max(1, int(getattr(settings, "sandbox_cpu_seconds", 10)))
    container_user = (getattr(settings, "sandbox_container_user", "65534:65534") or "65534:65534").strip()
    lease_mb = max(16, int(mem_limit))

    analysis = analyze_python_code(source_code, require_run_entrypoint=True)
    if not analysis.passed:
        raise SecurityViolationError(
            "Tool source failed static security analysis and was blocked from execution.",
            details={"static_analysis": analysis.to_dict()},
        )

    runtime = detect_container_runtime(force=True)
    image = (getattr(settings, "sandbox_container_image", "") or "").strip()
    if not runtime.get("available"):
        reason = str(runtime.get("reason") or "container-runtime-unavailable")
        write_sandbox_audit(
            {
                "backend": CONTAINER_HARDENED_BACKEND_NAME,
                "outcome": "blocked",
                "reason": reason,
                "source_sha256": hashlib.sha256(source_code.encode("utf-8")).hexdigest(),
            }
        )
        raise SecurityViolationError(
            f"Hardened container sandbox is unavailable ({reason}); refusing to execute untrusted code. "
            "No host fallback is permitted.",
            details={"backend": CONTAINER_HARDENED_BACKEND_NAME, "reason": reason},
        )
    if not image:
        write_sandbox_audit(
            {
                "backend": CONTAINER_HARDENED_BACKEND_NAME,
                "outcome": "blocked",
                "reason": "sandbox-image-not-configured",
                "source_sha256": hashlib.sha256(source_code.encode("utf-8")).hexdigest(),
            }
        )
        raise SecurityViolationError(
            "Hardened container sandbox image is not configured (SANDBOX_CONTAINER_IMAGE); "
            "refusing to execute untrusted code.",
            details={"backend": CONTAINER_HARDENED_BACKEND_NAME, "reason": "sandbox-image-not-configured"},
        )

    runtime_exec = str(runtime["executable"])
    container_name = f"nexus-sbx-{uuid.uuid4().hex[:20]}"
    work_dir = Path(tempfile.mkdtemp(prefix="nx_hsbx_", dir=str(settings.sandbox_path)))
    tool_file = work_dir / "tool.py"
    boot_file = work_dir / "_bootstrap.py"
    tool_file.write_text(source_code, encoding="utf-8")
    boot_file.write_text(_bootstrap_source(), encoding="utf-8")
    with contextlib.suppress(OSError):
        # The non-root sandbox user must traverse the read-only bind mount.
        os.chmod(work_dir, 0o755)  # noqa: S103 - container bind-mount traversal
        os.chmod(tool_file, 0o644)
        os.chmod(boot_file, 0o644)

    mount_spec = f"type=bind,source={work_dir.resolve()},target=/sandbox,readonly"
    cmd = [
        runtime_exec,
        "run",
        "--name",
        container_name,
        "--pull=never",
        "--read-only",
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--pids-limit",
        str(pids_limit),
        "--memory",
        f"{lease_mb}m",
        "--memory-swap",
        f"{lease_mb}m",
        "--cpus",
        str(cpu_limit),
        "--ulimit",
        f"cpu={cpu_seconds}:{cpu_seconds}",
        "--ulimit",
        "nofile=64:64",
        "--user",
        container_user,
        "--workdir",
        "/sandbox",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=16m",  # noqa: S108 - container-internal tmpfs
        "--mount",
        mount_spec,
        "-e",
        "PYTHONNOUSERSITE=1",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-e",
        "PYTHONIOENCODING=utf-8",
        "--entrypoint",
        "python",
        image,
        "-I",
        "/sandbox/_bootstrap.py",
        "/sandbox/tool.py",
    ]

    started = time.perf_counter()
    stdout_bucket: dict[str, Any] = {"data": b""}
    stderr_bucket: dict[str, Any] = {"data": b""}
    output_exceeded = threading.Event()
    timed_out = False
    memory_exceeded = False
    oom_killed = False
    exit_code: int | None = None
    parsed: dict[str, Any] = {}
    proc: subprocess.Popen[bytes] | None = None
    stdout_thread: threading.Thread | None = None
    stderr_thread: threading.Thread | None = None
    try:
        proc = subprocess.Popen(  # noqa: S603 - fixed argv built above, no shell
            cmd,
            cwd=str(work_dir),
            env=_minimal_host_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        stdin_payload = json.dumps(params, default=str).encode("utf-8")

        def _feed_stdin() -> None:
            try:
                proc.stdin.write(stdin_payload)
                proc.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass

        stdin_thread = threading.Thread(target=_feed_stdin, daemon=True)
        stdout_thread = threading.Thread(
            target=_read_limited,
            args=(proc.stdout, output_cap, output_exceeded, stdout_bucket),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=_read_limited,
            args=(proc.stderr, 4096, threading.Event(), stderr_bucket),
            daemon=True,
        )
        stdin_thread.start()
        stdout_thread.start()
        stderr_thread.start()

        deadline = time.monotonic() + max(0.2, float(timeout))
        while proc.poll() is None:
            if output_exceeded.is_set():
                _kill_container(runtime_exec, container_name)
                with contextlib.suppress(OSError):
                    proc.kill()
                break
            if time.monotonic() > deadline:
                timed_out = True
                _kill_container(runtime_exec, container_name)
                with contextlib.suppress(OSError):
                    proc.kill()
                break
            time.sleep(0.05)
        try:
            exit_code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                proc.kill()
            exit_code = proc.wait(timeout=5)
        stdout_thread.join(timeout=2)
        stderr_thread.join(timeout=2)
        stdin_thread.join(timeout=1)

        if not timed_out and not output_exceeded.is_set():
            oom, state_exit = _inspect_oom(runtime_exec, container_name)
            oom_killed = oom
            memory_exceeded = oom
            if exit_code in (None, 0) and state_exit is not None:
                exit_code = state_exit
            elif exit_code == 137 and oom_killed:
                memory_exceeded = True

        duration_ms = (time.perf_counter() - started) * 1000.0
        stdout_text = stdout_bucket["data"].decode("utf-8", errors="replace")
        stderr_text = stderr_bucket["data"].decode("utf-8", errors="replace")
        source_sha = hashlib.sha256(source_code.encode("utf-8")).hexdigest()
        audit_base = {
            "backend": CONTAINER_HARDENED_BACKEND_NAME,
            "runtime": runtime.get("runtime"),
            "runtime_version": runtime.get("version"),
            "image": image,
            "container": container_name,
            "source_sha256": source_sha,
            "duration_ms": round(duration_ms, 2),
            "memory_limit_mb": lease_mb,
            "pids_limit": pids_limit,
            "cpu_limit": cpu_limit,
        }

        if output_exceeded.is_set():
            write_sandbox_audit({**audit_base, "outcome": "output_exceeded", "exit_code": exit_code})
            return SandboxResult(
                ok=False,
                output=None,
                error=f"Sandbox output exceeded limit ({output_cap} bytes).",
                duration_ms=duration_ms,
                peak_memory_mb=0.0,
                sandbox_mode=CONTAINER_HARDENED_BACKEND_NAME,
                output_exceeded=True,
                static_report=analysis.to_dict(),
            )
        if timed_out:
            write_sandbox_audit({**audit_base, "outcome": "timeout", "exit_code": exit_code})
            return SandboxResult(
                ok=False,
                output=None,
                error=f"Execution timed out after {timeout:.1f}s.",
                duration_ms=duration_ms,
                peak_memory_mb=0.0,
                sandbox_mode=CONTAINER_HARDENED_BACKEND_NAME,
                timed_out=True,
                static_report=analysis.to_dict(),
            )
        if memory_exceeded or oom_killed:
            write_sandbox_audit({**audit_base, "outcome": "memory_exceeded", "exit_code": exit_code})
            return SandboxResult(
                ok=False,
                output=None,
                error=f"Execution exceeded memory limit ({mem_limit} MB).",
                duration_ms=duration_ms,
                peak_memory_mb=float(mem_limit),
                sandbox_mode=CONTAINER_HARDENED_BACKEND_NAME,
                memory_exceeded=True,
                static_report=analysis.to_dict(),
            )

        if not stdout_text.strip():
            write_sandbox_audit({**audit_base, "outcome": "failed", "exit_code": exit_code})
            raise SandboxExecutionError(
                "Hardened sandbox tool produced no output.",
                details={"stderr": stderr_text[:2000], "exit_code": exit_code},
            )
        try:
            parsed = json.loads(stdout_text)
        except json.JSONDecodeError:
            write_sandbox_audit({**audit_base, "outcome": "invalid_output", "exit_code": exit_code})
            raise SandboxExecutionError(
                "Sandbox tool returned invalid JSON output.",
                details={"stderr": stderr_text[:2000], "exit_code": exit_code},
            ) from None

        if parsed.get("ok") and int(exit_code or 0) == 0:
            write_sandbox_audit({**audit_base, "outcome": "success", "exit_code": exit_code})
            return SandboxResult(
                ok=True,
                output=parsed.get("result"),
                error=None,
                duration_ms=duration_ms,
                peak_memory_mb=0.0,
                sandbox_mode=CONTAINER_HARDENED_BACKEND_NAME,
                static_report=analysis.to_dict(),
            )
        write_sandbox_audit({**audit_base, "outcome": "failed", "exit_code": exit_code})
        return SandboxResult(
            ok=False,
            output=None,
            error=parsed.get("error") or stderr_text[:2000] or "Sandbox execution failed.",
            duration_ms=duration_ms,
            peak_memory_mb=0.0,
            sandbox_mode=CONTAINER_HARDENED_BACKEND_NAME,
            static_report=analysis.to_dict(),
        )
    finally:
        _kill_container(runtime_exec, container_name)
        shutil.rmtree(work_dir, ignore_errors=True)


def hardened_attestation() -> dict[str, Any]:
    availability = hardened_backend_availability()
    return {
        "class": CONTAINER_HARDENED_BACKEND_NAME,
        "hardened": True,
        "isolation": {
            "filesystem": "read-only root + read-only bind mount + noexec tmpfs workdir",
            "network": "--network none (no interfaces, no egress, no inbound)",
            "process": "dedicated container, cap-drop ALL, no-new-privileges, non-root user, pids-limit",
            "resources": "cgroup memory+swap limit, cpus quota, RLIMIT_CPU, RLIMIT_NOFILE, wall timeout",
            "secret": "explicit minimal env only; host env/secrets never inherited",
            "output": "bounded stdout/stderr capture with termination on overflow",
            "cleanup": "container force-removed and host temp dir deleted on every path",
            "audit": "structured JSONL sandbox audit log plus execution audit event",
        },
        "runtime": availability.get("runtime"),
        "image": availability.get("image"),
        "available": availability.get("available"),
        "isolation_attested": availability.get("isolation_attested"),
        "reason": availability.get("reason"),
        "requirements": {
            "docker_or_podman": "Docker Engine 20.10+ or Podman 4.0+ with daemon available",
            "image": "Build deploy/sandbox/Dockerfile and set SANDBOX_CONTAINER_IMAGE (pin by digest)",
            "selftest": "Run scripts/sandbox_isolation_selftest.py to record a passing attestation",
        },
        "note": (
            "Production execution stays blocked until the container runtime and sandbox image "
            "are available and the real isolation self-test passes."
        ),
    }


register_sandbox_backend(
    CONTAINER_HARDENED_BACKEND_NAME,
    _execute_hardened_container,
    hardened=True,
    isolation_class=CONTAINER_HARDENED_BACKEND_NAME,
    attestation=hardened_attestation(),
    availability=hardened_backend_availability,
)
