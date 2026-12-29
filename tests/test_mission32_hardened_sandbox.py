"""Mission 32 — hardened sandbox backend tests (B-1/B-4).

The backend is exercised with a mocked container runtime and process so the
exact isolation flags, fail-closed behavior, cleanup, and audit logging are
verified on hosts without Docker/Podman. Real runtime verification is covered
by ``scripts/sandbox_isolation_selftest.py`` and is reported separately.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from core.config import get_settings, reset_settings_cache
from core.errors import SecurityViolationError
from execution.sandbox import hardened_backend as hb
from execution.sandbox.runner import (
    DEVELOPMENT_SANDBOX_BACKEND,
    execute_python_in_sandbox,
    resolve_sandbox_backend,
    sandbox_capabilities,
)

RUNTIME_INFO = {
    "available": True,
    "runtime": "docker",
    "executable": "/usr/bin/docker",
    "version": "Docker version 27.0.0",
    "reason": "ok",
}


class _FakeProc:
    def __init__(self, stdout_bytes: bytes = b"", stderr_bytes: bytes = b"", exit_code: int = 0):
        self.stdin = _FakeStdin()
        self.stdout = io.BytesIO(stdout_bytes)
        self.stderr = io.BytesIO(stderr_bytes)
        self._exit_code = exit_code
        self.killed = False

    def poll(self) -> int | None:
        return self._exit_code

    def wait(self, timeout: float | None = None) -> int:
        return self._exit_code

    def kill(self) -> None:
        self.killed = True


class _FakeStdin:
    def __init__(self) -> None:
        self.data = b""
        self.closed = False

    def write(self, data: bytes) -> None:
        self.data += data

    def close(self) -> None:
        self.closed = True


def _configure_hardened(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **overrides) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SANDBOX_BACKEND", hb.CONTAINER_HARDENED_BACKEND_NAME)
    monkeypatch.setenv("SANDBOX_WORK_DIR", str(tmp_path / "sandbox"))
    monkeypatch.setenv("SANDBOX_ISOLATION_ATTESTATION_FILE", str(tmp_path / "attestation.json"))
    monkeypatch.setenv("SANDBOX_MEMORY_MB", "128")
    monkeypatch.setenv("SANDBOX_TIMEOUT_SECONDS", "3")
    monkeypatch.setenv("SANDBOX_PIDS_LIMIT", "32")
    monkeypatch.setenv("SANDBOX_CPU_LIMIT", "0.5")
    monkeypatch.setenv("SANDBOX_OUTPUT_MAX_BYTES", "4096")
    monkeypatch.setenv("SANDBOX_CONTAINER_IMAGE", "nexus-toolx-sandbox:test")
    for key, value in overrides.items():
        monkeypatch.setenv(key, value)
    reset_settings_cache()


@pytest.fixture(autouse=True)
def _reset_settings():
    yield
    reset_settings_cache()


def test_unavailable_runtime_blocks_execution_without_host_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    _configure_hardened(monkeypatch, tmp_path)
    monkeypatch.setattr(
        hb,
        "detect_container_runtime",
        lambda force=False: {
            "available": False,
            "runtime": None,
            "executable": None,
            "version": None,
            "reason": "container-runtime-not-found",
        },
    )
    settings = get_settings()
    with pytest.raises(SecurityViolationError) as resolve_exc:
        resolve_sandbox_backend(settings)
    assert "unavailable" in str(resolve_exc.value).lower()

    with pytest.raises(SecurityViolationError) as exec_exc:
        execute_python_in_sandbox("def run(p):\n    return {'ok': True}\n", {})
    assert "no host fallback" in str(exec_exc.value).lower()
    assert exec_exc.value.details["reason"] == "container-runtime-not-found"

    capabilities = sandbox_capabilities()
    assert capabilities["configured_backend"] == hb.CONTAINER_HARDENED_BACKEND_NAME
    assert capabilities["available"] is False
    assert capabilities["production_ready"] is False
    audit_file = tmp_path / "sandbox" / "sandbox_audit.jsonl"
    assert audit_file.exists()
    assert "blocked" in audit_file.read_text(encoding="utf-8")


def test_missing_image_blocks_execution(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _configure_hardened(monkeypatch, tmp_path, SANDBOX_CONTAINER_IMAGE="")
    monkeypatch.setattr(hb, "detect_container_runtime", lambda force=False: dict(RUNTIME_INFO))
    with pytest.raises(SecurityViolationError) as exc:
        hb._execute_hardened_container("def run(p):\n    return {}\n", {})
    assert "image is not configured" in str(exc.value).lower()


def test_container_command_applies_all_isolation_controls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    _configure_hardened(monkeypatch, tmp_path)
    monkeypatch.setattr(hb, "detect_container_runtime", lambda force=False: dict(RUNTIME_INFO))
    monkeypatch.setenv("HOST_SECRET_SHOULD_NOT_LEAK", "super-secret-value")
    reset_settings_cache()

    captured: dict[str, Any] = {"commands": [], "popen_env": None, "popen_cmd": None}
    proc_holder: dict[str, Any] = {}

    def fake_popen(cmd, **kwargs):
        captured["popen_cmd"] = list(cmd)
        captured["popen_env"] = dict(kwargs.get("env") or {})
        out = json.dumps({"ok": True, "result": {"value": 42}}).encode("utf-8")
        proc = _FakeProc(stdout_bytes=out, stderr_bytes=b"", exit_code=0)
        proc_holder["proc"] = proc
        return proc

    def fake_run(cmd, **kwargs):
        captured["commands"].append(list(cmd))
        stdout = b""
        if "version" in cmd:
            stdout = b"Docker version 27.0.0\n"
        elif "inspect" in cmd:
            stdout = b"false 0\n"
        return type("Completed", (), {"returncode": 0, "stdout": stdout, "stderr": b""})()

    monkeypatch.setattr(hb.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(hb.subprocess, "run", fake_run)

    source = "def run(params):\n    return {'value': params.get('x', 0)}\n"
    result = hb._execute_hardened_container(source, {"x": 42})
    assert result.ok is True
    assert result.output == {"value": 42}
    assert result.sandbox_mode == hb.CONTAINER_HARDENED_BACKEND_NAME

    cmd = captured["popen_cmd"]
    assert cmd[0] == "/usr/bin/docker"
    assert cmd[1] == "run"
    joined = " ".join(cmd)
    for flag in (
        "--pull=never",
        "--read-only",
        "--network none",
        "--cap-drop ALL",
        "--security-opt no-new-privileges:true",
        "--pids-limit 32",
        "--memory 128m",
        "--memory-swap 128m",
        "--cpus 0.5",
        "--user 65534:65534",
        "--ulimit cpu=10:10",
        "--ulimit nofile=64:64",
        "--tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m",
        "--mount type=bind,source=",
        "target=/sandbox,readonly",
        "--entrypoint python",
        "nexus-toolx-sandbox:test",
    ):
        assert flag in joined, flag
    # Host secrets are never passed to the container or the runtime CLI env.
    assert "HOST_SECRET_SHOULD_NOT_LEAK" not in captured["popen_env"]
    assert "super-secret-value" not in captured["popen_env"].values()
    assert "super-secret-value" not in joined
    # Work directory is mounted read-only and cleaned up after execution.
    work_dir_value = next(p for p in cmd if p.startswith("type=bind,source="))
    source_dir = work_dir_value.removeprefix("type=bind,source=").split(",target=")[0]
    assert not Path(source_dir).exists()
    # Container inspected for OOM and force-removed in cleanup.
    assert any("inspect" in command for command in captured["commands"])
    assert any(command[:3] == ["/usr/bin/docker", "rm", "-f"] for command in captured["commands"])
    # Audit evidence recorded without secret exposure.
    audit_path = tmp_path / "sandbox" / "sandbox_audit.jsonl"
    record = json.loads(audit_path.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert record["outcome"] == "success"
    assert record["backend"] == hb.CONTAINER_HARDENED_BACKEND_NAME
    assert record["runtime"] == "docker"
    assert record["image"] == "nexus-toolx-sandbox:test"
    assert "super-secret-value" not in json.dumps(record)


def test_timeout_kills_container_and_cleans_up(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _configure_hardened(monkeypatch, tmp_path, SANDBOX_TIMEOUT_SECONDS="0.25")
    monkeypatch.setattr(hb, "detect_container_runtime", lambda force=False: dict(RUNTIME_INFO))
    captured: dict[str, Any] = {"commands": []}

    class _SlowProc(_FakeProc):
        def __init__(self):
            super().__init__(stdout_bytes=b"", stderr_bytes=b"", exit_code=0)
            self._alive = True

        def poll(self):
            return None if self._alive else 0

        def wait(self, timeout=None):
            self._alive = False
            return 0

        def kill(self):
            self._alive = False

    def fake_popen(cmd, **kwargs):
        return _SlowProc()

    def fake_run(cmd, **kwargs):
        captured["commands"].append(list(cmd))
        return type("Completed", (), {"returncode": 0, "stdout": b"", "stderr": b""})()

    monkeypatch.setattr(hb.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(hb.subprocess, "run", fake_run)

    result = hb._execute_hardened_container("def run(p):\n    return {}\n", {})
    assert result.ok is False
    assert result.timed_out is True
    assert any(command[:2] == ["/usr/bin/docker", "kill"] for command in captured["commands"])
    assert any(command[:3] == ["/usr/bin/docker", "rm", "-f"] for command in captured["commands"])
    audit_record = json.loads(
        (tmp_path / "sandbox" / "sandbox_audit.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    )
    assert audit_record["outcome"] == "timeout"


def test_output_limit_terminates_container(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _configure_hardened(monkeypatch, tmp_path, SANDBOX_OUTPUT_MAX_BYTES="64")
    monkeypatch.setattr(hb, "detect_container_runtime", lambda force=False: dict(RUNTIME_INFO))
    captured: dict[str, Any] = {"commands": []}
    big_output = b"{" + b"A" * 1000 + b"}"

    class _FloodProc(_FakeProc):
        def __init__(self):
            super().__init__(stdout_bytes=big_output, stderr_bytes=b"", exit_code=0)
            self._polls = 0

        def poll(self):
            self._polls += 1
            return None if self._polls < 5 else 0

        def wait(self, timeout=None):
            return 0

    def fake_popen(cmd, **kwargs):
        return _FloodProc()

    def fake_run(cmd, **kwargs):
        captured["commands"].append(list(cmd))
        return type("Completed", (), {"returncode": 0, "stdout": b"", "stderr": b""})()

    monkeypatch.setattr(hb.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(hb.subprocess, "run", fake_run)
    result = hb._execute_hardened_container("def run(p):\n    return {}\n", {})
    assert result.ok is False
    assert result.output_exceeded is True
    assert "exceeded limit" in (result.error or "").lower()
    assert any(command[:2] == ["/usr/bin/docker", "kill"] for command in captured["commands"])


def test_memory_limit_oom_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _configure_hardened(monkeypatch, tmp_path)
    monkeypatch.setattr(hb, "detect_container_runtime", lambda force=False: dict(RUNTIME_INFO))

    def fake_popen(cmd, **kwargs):
        return _FakeProc(stdout_bytes=b"", stderr_bytes=b"", exit_code=137)

    def fake_run(cmd, **kwargs):
        stdout = b"true 137\n" if "inspect" in cmd else b""
        if "version" in cmd:
            stdout = b"Docker version 27.0.0\n"
        return type("Completed", (), {"returncode": 0, "stdout": stdout, "stderr": b""})()

    monkeypatch.setattr(hb.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(hb.subprocess, "run", fake_run)
    result = hb._execute_hardened_container("def run(p):\n    return {}\n", {})
    assert result.ok is False
    assert result.memory_exceeded is True
    assert "memory limit" in (result.error or "").lower()


def test_production_requires_real_isolation_attestation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    _configure_hardened(monkeypatch, tmp_path, APP_ENV="production")
    monkeypatch.setattr(hb, "detect_container_runtime", lambda force=False: dict(RUNTIME_INFO))
    import execution.sandbox.runner as runner

    monkeypatch.setattr(runner, "get_settings", get_settings)
    monkeypatch.setattr(hb, "get_settings", get_settings)

    # Runtime and image present, but no real self-test attestation yet.
    capabilities = sandbox_capabilities()
    assert capabilities["available"] is True
    assert capabilities["hardened"] is True
    assert capabilities["isolation_attested"] is False
    assert capabilities["production_ready"] is False
    with pytest.raises(SecurityViolationError) as exc:
        resolve_sandbox_backend(get_settings())
    assert "self-test" in str(exc.value).lower() or "isolation" in str(exc.value).lower()

    attestation_path = tmp_path / "attestation.json"
    attestation_path.write_text(
        json.dumps(
            {
                "passed": True,
                "runtime": "docker",
                "executable": "/usr/bin/docker",
                "version": "Docker version 27.0.0",
                "image": "nexus-toolx-sandbox:test",
                "checks": {
                    "filesystem_read_only": True,
                    "host_file_not_visible": True,
                    "network_blocked": True,
                    "secrets_not_visible": True,
                    "pids_limit_enforced": True,
                    "memory_limit_enforced": True,
                    "timeout_enforced": True,
                    "output_limit_enforced": True,
                },
            }
        ),
        encoding="utf-8",
    )
    capabilities = sandbox_capabilities()
    assert capabilities["isolation_attested"] is True
    assert capabilities["production_ready"] is True
    assert resolve_sandbox_backend(get_settings()).name == hb.CONTAINER_HARDENED_BACKEND_NAME


def test_selftest_without_runtime_fails_and_writes_no_attestation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    _configure_hardened(monkeypatch, tmp_path)
    monkeypatch.setattr(
        hb,
        "detect_container_runtime",
        lambda force=False: {
            "available": False,
            "runtime": None,
            "executable": None,
            "version": None,
            "reason": "container-runtime-not-found",
        },
    )
    from scripts import sandbox_isolation_selftest as selftest

    monkeypatch.setattr(selftest, "detect_container_runtime", lambda force=False: {
        "available": False, "runtime": None, "executable": None, "version": None,
        "reason": "container-runtime-not-found",
    })
    passed, record = selftest.run_selftest()
    assert passed is False
    assert record["reason"] == "container-runtime-not-found"
    assert not (tmp_path / "attestation.json").exists()


def test_development_backend_still_selected_by_default():
    reset_settings_cache()
    settings = get_settings()
    # Dev default remains the explicit, non-hardened backend; production fails closed.
    assert settings.sandbox_backend == DEVELOPMENT_SANDBOX_BACKEND
    capabilities = sandbox_capabilities()
    assert capabilities["production_ready"] is False
    assert capabilities["hardened"] is False
