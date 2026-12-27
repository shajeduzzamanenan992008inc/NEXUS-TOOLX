"""Measure real RAM, CPU and disk usage of the NEXUS TOOLX CLI and local MCP bridge.

Uses temporary directories and a temporary SQLite database; it never touches
the developer's real agent configuration or project database.

Run:  .venv/Scripts/python.exe scripts/measure_installer_resources.py
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def _tree_rss(handle: psutil.Process) -> int:
    """Total RSS across the process and its children (venv python.exe is a trampoline)."""
    total = 0
    processes = [handle]
    with suppress(psutil.Error):
        processes.extend(handle.children(recursive=True))
    for process in processes:
        with suppress(psutil.Error):
            total += process.memory_info().rss
    return total


def _run_peak(argv: list[str], env: dict[str, str]) -> dict[str, object]:
    start = time.perf_counter()
    proc = subprocess.Popen(  # noqa: S603 - fixed local command with sys.executable
        argv, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    handle = psutil.Process(proc.pid)
    peak = 0
    while proc.poll() is None:
        try:
            peak = max(peak, _tree_rss(handle))
        except psutil.Error:
            break
        time.sleep(0.01)
    out, err = proc.communicate()
    result: dict[str, object] = {
        "exit_code": proc.returncode,
        "peak_rss_mb": round(peak / (1024 * 1024), 1),
        "duration_s": round(time.perf_counter() - start, 2),
        "stdout_bytes": len(out),
    }
    if proc.returncode != 0:
        result["stderr_tail"] = err.decode("utf-8", errors="replace")[-200:]
    return result


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def measure() -> dict[str, object]:
    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="nexus-measure-", ignore_cleanup_errors=True) as tmp:
        base = Path(tmp)
        home = base / "home"
        (home / ".cursor").mkdir(parents=True)
        (home / ".cursor" / "mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
        state = base / "state"
        env = dict(os.environ)
        env.update(
            {
                "NEXUS_TOOLX_HOME": str(state),
                "HOME": str(home),
                "USERPROFILE": str(home),
                "APPDATA": str(home / "AppData" / "Roaming"),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "NEXUS_API_KEY": "",
                "DATABASE_URL": "sqlite:///" + (base / "measure.db").as_posix(),
                "SANDBOX_WORK_DIR": str(base / "sandbox"),
            }
        )
        base_cmd = [PYTHON, str(ROOT / "main.py")]
        results["status"] = _run_peak([*base_cmd, "status", "--json"], env)
        results["setup_dry_run"] = _run_peak(
            [*base_cmd, "setup", "--client", "cursor", "--dry-run", "--json"], env
        )
        results["setup_apply_skip_verify"] = _run_peak(
            [*base_cmd, "setup", "--yes", "--client", "cursor", "--skip-verify", "--json"], env
        )
        state_after_setup = _dir_bytes(state)
        results["doctor"] = _run_peak([*base_cmd, "doctor", "--json"], env)
        results["uninstall"] = _run_peak(
            [*base_cmd, "uninstall", "--yes", "--purge", "--json"], env
        )

        # One local bridge process, idle on stdio.
        proc = subprocess.Popen(  # noqa: S603 - fixed local command with sys.executable
            [*base_cmd, "bridge", "--transport", "stdio"],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        handle = psutil.Process(proc.pid)
        peak = 0
        started = time.time()
        while time.time() - started < 8 and proc.poll() is None:
            try:
                peak = max(peak, _tree_rss(handle))
            except psutil.Error:
                break
            time.sleep(0.05)
        startup_cpu = 0.0
        if proc.poll() is None:
            for process in [handle, *handle.children(recursive=True)]:
                try:
                    times = process.cpu_times()
                    startup_cpu += times.user + times.system
                except psutil.Error:
                    continue
        time.sleep(1.0)
        alive = proc.poll() is None
        idle_rss = round(_tree_rss(handle) / (1024 * 1024), 1) if alive else None
        child_count = len(handle.children(recursive=True)) if alive else 0
        if alive:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        results["bridge_stdio"] = {
            "peak_rss_mb": round(peak / (1024 * 1024), 1),
            "idle_rss_mb": idle_rss,
            "cpu_seconds_during_startup": round(startup_cpu, 2),
            "running_after_1s_idle": alive,
            "child_processes": child_count,
            "terminated_cleanly": proc.poll() is not None,
            "exit_code_after_terminate": proc.returncode,
        }
        results["disk"] = {
            "state_dir_after_setup_bytes": state_after_setup,
            "main_py_kb": round((ROOT / "main.py").stat().st_size / 1024, 1),
            "nexus_installer_py_kb": round(
                sum(item.stat().st_size for item in (ROOT / "nexus_installer").glob("*.py"))
                / 1024,
                1,
            ),
            "npm_launcher_kb": round(
                sum(item.stat().st_size for item in (ROOT / "npm" / "nexus-toolx").rglob("*") if item.is_file())
                / 1024,
                1,
            ),
        }

    vm = psutil.virtual_memory()
    results["machine"] = {
        "platform": sys.platform,
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "total_ram_mb": round(vm.total / (1024 * 1024)),
        "available_ram_mb": round(vm.available / (1024 * 1024)),
    }
    return results


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
