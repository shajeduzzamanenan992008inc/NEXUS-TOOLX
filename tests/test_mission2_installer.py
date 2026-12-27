"""Mission 2 — installer CLI, agent configuration, MCP bridge and cloud connection tests.

All tests use isolated temporary directories and isolated databases. They never
touch the developer's real agent configuration files.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import psutil
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

import main as main_cli
from nexus_installer import agents, bridge, cloud, paths

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_env: Path) -> SimpleNamespace:
    """Isolate CLI state dir and every agent configuration location."""
    home = tmp_path / "home"
    home.mkdir()
    state = tmp_path / "state"
    appdata = home / "AppData" / "Roaming"
    appdata.mkdir(parents=True)
    monkeypatch.setenv("NEXUS_TOOLX_HOME", str(state))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("NEXUS_API_KEY", "")
    return SimpleNamespace(home=home, state=state, appdata=appdata, tmp=tmp_path)


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str, str]:
    code = main_cli.cli(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _json_out(out: str) -> dict:
    return json.loads(out)


def _write(path: Path, data: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, indent=2)
    path.write_text(text, encoding="utf-8")
    return text


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def api_server(isolated_env: Path):
    """Run the real FastAPI app on a free loopback port in a background thread."""
    from api.app import create_app

    port = _free_port()
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started and time.time() < deadline:
        time.sleep(0.1)
    assert server.started, "API server did not start in time"
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def mcp_gateway(isolated_env: Path, tmp_path: Path):
    """Run the real streamable-http MCP gateway on loopback with its own temporary database."""
    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": "sqlite:///" + (tmp_path / "mcp_gateway.db").as_posix(),
            "SANDBOX_WORK_DIR": str(tmp_path / "gateway_sandbox"),
        }
    )
    env.pop("NEXUS_API_KEY", None)
    proc = subprocess.Popen(  # noqa: S603 - fixed local command with sys.executable
        [
            sys.executable,
            str(ROOT / "main.py"),
            "mcp",
            "--transport",
            "streamable-http",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 45
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError("MCP HTTP gateway exited early")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            raise AssertionError("MCP HTTP gateway did not listen in time")
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


@pytest.fixture
def stub_server():
    """Small programmable HTTP stub for retry/failure tests."""
    state: dict = {"requests": [], "responses": []}

    class Handler(BaseHTTPRequestHandler):
        def _handle(self) -> None:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length:
                self.rfile.read(length)
            state["requests"].append(self.path)
            if state["responses"]:
                status, body = state["responses"].pop(0)
            else:
                status, body = 500, {"message": "stub server failure"}
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = _handle
        do_POST = _handle
        do_DELETE = _handle

        def log_message(self, *args: object) -> None:  # noqa: D102 - silence test server
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", state
    finally:
        httpd.shutdown()
        httpd.server_close()


def _register(base_url: str, tenant: str, email: str, role: str = "admin") -> None:
    response = httpx.post(
        f"{base_url}/api/v1/auth/register",
        json={
            "tenant_slug": tenant,
            "email": email,
            "display_name": "CLI Admin",
            "password": PASSWORD,
            "role": role,
        },
        timeout=15.0,
    )
    assert response.status_code == 201, response.text


# ---------------------------------------------------------------------------
# CLI argument parsing
# ---------------------------------------------------------------------------


def test_cli_version_help_and_invalid_arguments(cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as version_exit:
        main_cli.cli(["--version"])
    assert version_exit.value.code == 0
    assert "nexus-toolx 1.0.0-rc.1" in capsys.readouterr().out

    with pytest.raises(SystemExit) as help_exit:
        main_cli.cli(["--help"])
    assert help_exit.value.code == 0
    help_out = capsys.readouterr().out
    for command in ("setup", "status", "connect", "disconnect", "doctor", "update", "uninstall", "bridge"):
        assert command in help_out

    with pytest.raises(SystemExit) as bad_exit:
        main_cli.cli(["not-a-command"])
    assert bad_exit.value.code == 2
    capsys.readouterr()


def test_platform_specific_config_paths_and_detection(tmp_path: Path):
    home = tmp_path / "home"
    env = {"APPDATA": str(tmp_path / "roaming"), "XDG_CONFIG_HOME": str(tmp_path / "xdg")}

    vscode_win = agents._config_candidates("vscode", env, home, "win32")[0]
    vscode_mac = agents._config_candidates("vscode", env, home, "darwin")[0]
    vscode_linux = agents._config_candidates("vscode", env, home, "linux")[0]
    assert vscode_win == tmp_path / "roaming" / "Code" / "User" / "mcp.json"
    assert vscode_mac == home / "Library" / "Application Support" / "Code" / "User" / "mcp.json"
    assert vscode_linux == tmp_path / "xdg" / "Code" / "User" / "mcp.json"

    claude_win = agents._config_candidates("claude-desktop", env, home, "win32")[0]
    assert claude_win == tmp_path / "roaming" / "Claude" / "claude_desktop_config.json"
    assert agents._config_candidates("cursor", env, home, "win32")[0] == home / ".cursor" / "mcp.json"

    home.mkdir()
    cursor = agents.SPECS_BY_ID["cursor"]
    not_installed = agents.detect_client(
        cursor, env=env, home=home, os_name="linux", which=lambda _name: None
    )
    assert not_installed.installed is False
    from_binary = agents.detect_client(
        cursor, env=env, home=home, os_name="linux", which=lambda _name: "/usr/bin/cursor"
    )
    assert from_binary.installed is True
    assert from_binary.config_exists is False

    claude_code = agents.SPECS_BY_ID["claude-code"]
    assert agents.detect_client(
        claude_code, env=env, home=home, os_name="linux", which=lambda _name: None
    ).installed is False
    (home / ".claude").mkdir()
    assert agents.detect_client(
        claude_code, env=env, home=home, os_name="linux", which=lambda _name: None
    ).installed is True


# ---------------------------------------------------------------------------
# Setup, detection, backup, approval, rollback
# ---------------------------------------------------------------------------


def test_setup_configures_detected_clients_with_backup_and_verification(
    cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]
):
    cursor_dir = cli_env.home / ".cursor"
    cursor_cfg = cursor_dir / "mcp.json"
    original_cursor = _write(
        cursor_cfg, {"mcpServers": {"other": {"command": "echo", "args": ["hi"]}}}
    )
    # VS Code stores its user data in a different place per platform.
    if sys.platform.startswith("win"):
        vscode_dir = cli_env.appdata / "Code" / "User"
    elif sys.platform == "darwin":
        vscode_dir = cli_env.home / "Library" / "Application Support" / "Code" / "User"
    else:
        vscode_dir = cli_env.home / ".config" / "Code" / "User"
    vscode_dir.mkdir(parents=True)
    claude_dir = cli_env.home / ".claude"
    claude_dir.mkdir()
    claude_cfg = cli_env.home / ".claude.json"
    original_claude = _write(claude_cfg, {"theme": "dark", "mcpServers": {}})

    code, out, err = _run(
        capsys,
        [
            "setup",
            "--yes",
            "--client",
            "cursor",
            "--client",
            "vscode",
            "--client",
            "claude-code",
            "--client",
            "gemini-cli",
            "--json",
        ],
    )
    assert code == 0, out + err
    report = _json_out(out)
    assert report["ok"] is True
    assert report["status"] == "installed"
    applied = {item["client_id"]: item for item in report["applied"]}
    assert set(applied) == {"cursor", "vscode", "claude-code"}
    plans = {item["client_id"]: item for item in report["plans"]}
    assert plans["gemini-cli"]["action"] == "skip"

    # Real MCP bridge handshake was performed as installation verification.
    verification = report["verification"]
    assert verification["ok"] is True, verification
    assert verification["server_name"] == "nexus-toolx"
    assert verification["tools_count"] == 9
    assert {"nexus_discover_tools", "nexus_execute_tool"} <= set(verification["tools"])

    cursor_data = json.loads(cursor_cfg.read_text(encoding="utf-8"))
    assert cursor_data["mcpServers"]["other"] == {"command": "echo", "args": ["hi"]}
    entry = cursor_data["mcpServers"]["nexus-toolx"]
    assert entry["type"] == "stdio"
    assert entry["command"] == sys.executable
    assert entry["args"] == [str((ROOT / "main.py").resolve()), "mcp", "--transport", "stdio"]
    assert entry["env"]["DATABASE_URL"].startswith("sqlite:///")
    db_url_path = entry["env"]["DATABASE_URL"][len("sqlite:///") :]
    assert Path(db_url_path).is_absolute()
    assert Path(entry["env"]["SANDBOX_WORK_DIR"]).is_absolute()
    assert "NEXUS_API_KEY" not in entry["env"]
    assert "JWT_SECRET" not in entry["env"]

    # Backup contains the exact original content.
    backup_path = Path(applied["cursor"]["backup_path"])
    assert backup_path.exists()
    assert backup_path.read_text(encoding="utf-8") == original_cursor

    # VS Code uses its own "servers" layout, with no mcpServers block added.
    vscode_data = json.loads((vscode_dir / "mcp.json").read_text(encoding="utf-8"))
    assert "mcpServers" not in vscode_data
    vscode_entry = vscode_data["servers"]["nexus-toolx"]
    assert vscode_entry["type"] == "stdio"
    assert vscode_entry["command"] == sys.executable

    # Claude Code keeps unrelated keys and backs up the original file.
    claude_data = json.loads(claude_cfg.read_text(encoding="utf-8"))
    assert claude_data["theme"] == "dark"
    assert claude_data["mcpServers"]["nexus-toolx"]["type"] == "stdio"
    assert Path(applied["claude-code"]["backup_path"]).read_text(encoding="utf-8") == original_claude

    # Undetected clients are not created.
    assert not (cli_env.home / ".gemini" / "settings.json").exists()

    state = json.loads((cli_env.state / "install.json").read_text(encoding="utf-8"))
    assert set(state["clients"]) == {"cursor", "vscode", "claude-code"}
    assert len(state["backups"]) == 2  # vscode had no previous file


def test_reinstall_is_idempotent_and_update_refreshes_stale_entry(
    cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]
):
    cursor_cfg = cli_env.home / ".cursor" / "mcp.json"
    _write(cursor_cfg, {"mcpServers": {}})
    code, out, _ = _run(capsys, ["setup", "--yes", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0
    assert _json_out(out)["status"] == "installed"

    code, out, _ = _run(capsys, ["setup", "--yes", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0
    second = _json_out(out)
    assert second["status"] == "up_to_date"
    assert second["applied"] == []

    data = json.loads(cursor_cfg.read_text(encoding="utf-8"))
    data["mcpServers"]["nexus-toolx"]["command"] = "old-python"
    _write(cursor_cfg, data)

    code, out, _ = _run(capsys, ["update", "--yes", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0
    update_report = _json_out(out)
    assert update_report["status"] == "updated"
    assert update_report["applied"][0]["action"] == "update"
    assert Path(update_report["applied"][0]["backup_path"]).exists()
    refreshed = json.loads(cursor_cfg.read_text(encoding="utf-8"))
    assert refreshed["mcpServers"]["nexus-toolx"]["command"] == sys.executable

    code, out, _ = _run(capsys, ["update", "--yes", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0
    assert _json_out(out)["status"] == "up_to_date"


def test_setup_requires_approval_and_handles_rejection(
    cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    cursor_cfg = cli_env.home / ".cursor" / "mcp.json"
    original = _write(cursor_cfg, {"mcpServers": {"keep": {"command": "x"}}})

    # Non-interactive without --yes: fail closed, nothing changed.
    code, out, _ = _run(capsys, ["setup", "--client", "cursor", "--skip-verify"])
    assert code == 2
    assert "Approval is required" in out
    assert cursor_cfg.read_text(encoding="utf-8") == original

    # Dry run: shows plan, changes nothing.
    code, out, _ = _run(capsys, ["setup", "--client", "cursor", "--skip-verify", "--dry-run"])
    assert code == 0
    assert "Dry run" in out
    assert cursor_cfg.read_text(encoding="utf-8") == original

    # Interactive rejection: nothing changed.
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _prompt="": "n")
    code, out, _ = _run(capsys, ["setup", "--client", "cursor", "--skip-verify"])
    assert code == 0
    assert "Cancelled" in out
    assert cursor_cfg.read_text(encoding="utf-8") == original

    # Interactive approval: change applied and verified skipped.
    monkeypatch.setattr("builtins.input", lambda _prompt="": "yes")
    code, out, _ = _run(capsys, ["setup", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0
    assert _json_out(out)["status"] == "installed"
    applied_data = json.loads(cursor_cfg.read_text(encoding="utf-8"))
    assert applied_data["mcpServers"]["keep"] == {"command": "x"}
    assert "nexus-toolx" in applied_data["mcpServers"]


def test_invalid_config_is_skipped_untouched_and_reported(
    cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]
):
    cursor_cfg = cli_env.home / ".cursor" / "mcp.json"
    broken = _write(cursor_cfg, "{ this is not valid json")
    (cli_env.home / ".claude").mkdir()
    claude_cfg = cli_env.home / ".claude.json"
    _write(claude_cfg, {})

    code, out, _ = _run(
        capsys,
        [
            "setup",
            "--yes",
            "--client",
            "cursor",
            "--client",
            "claude-code",
            "--skip-verify",
            "--json",
        ],
    )
    assert code == 0
    report = _json_out(out)
    assert [item["client_id"] for item in report["invalid_configs"]] == ["cursor"]
    assert cursor_cfg.read_text(encoding="utf-8") == broken
    claude_data = json.loads(claude_cfg.read_text(encoding="utf-8"))
    assert "nexus-toolx" in claude_data["mcpServers"]


def test_rollback_restores_all_configs_when_validation_fails(
    cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    cursor_cfg = cli_env.home / ".cursor" / "mcp.json"
    original_cursor = _write(cursor_cfg, {"mcpServers": {"keep": {"command": "x"}}})
    (cli_env.home / ".claude").mkdir()
    claude_cfg = cli_env.home / ".claude.json"
    original_claude = _write(claude_cfg, {"theme": "light"})

    original_validate = agents._validate_plan

    def flaky_validate(plan: agents.ClientPlan) -> None:
        if plan.detection.spec.client_id == "claude-code":
            raise agents.InstallError("simulated validation failure")
        original_validate(plan)

    monkeypatch.setattr(agents, "_validate_plan", flaky_validate)
    code, out, _ = _run(
        capsys,
        [
            "setup",
            "--yes",
            "--client",
            "cursor",
            "--client",
            "claude-code",
            "--skip-verify",
            "--json",
        ],
    )
    assert code == 1
    report = _json_out(out)
    assert report["status"] == "rolled_back"
    assert "rolled back" in report["error"]
    assert cursor_cfg.read_text(encoding="utf-8") == original_cursor
    assert claude_cfg.read_text(encoding="utf-8") == original_claude
    assert not (cli_env.state / "install.json").exists()


# ---------------------------------------------------------------------------
# Uninstall / update safety
# ---------------------------------------------------------------------------


def test_uninstall_removes_only_nexus_entries_and_keeps_backups(
    cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]
):
    cursor_cfg = cli_env.home / ".cursor" / "mcp.json"
    _write(cursor_cfg, {"mcpServers": {"other": {"command": "echo"}}})
    (cli_env.home / ".claude").mkdir()
    claude_cfg = cli_env.home / ".claude.json"
    _write(claude_cfg, {"theme": "dark"})
    user_file = cli_env.home / "my-notes.txt"
    user_file.write_text("do not delete me", encoding="utf-8")

    code, _, _ = _run(capsys, ["update", "--yes", "--client", "cursor", "--client", "claude-code", "--skip-verify", "--json"])
    assert code == 0
    code, out, _ = _run(capsys, ["uninstall", "--yes", "--json"])
    assert code == 0
    report = _json_out(out)
    assert report["status"] == "uninstalled"
    assert {item["client_id"] for item in report["removed_clients"]} == {"cursor", "claude-code"}
    assert report["backups_purged"] is False

    cursor_data = json.loads(cursor_cfg.read_text(encoding="utf-8"))
    assert "nexus-toolx" not in cursor_data["mcpServers"]
    assert cursor_data["mcpServers"]["other"] == {"command": "echo"}
    claude_data = json.loads(claude_cfg.read_text(encoding="utf-8"))
    assert "nexus-toolx" not in claude_data["mcpServers"]
    assert claude_data["theme"] == "dark"
    assert user_file.read_text(encoding="utf-8") == "do not delete me"
    assert not paths.credentials_path().exists()
    assert not paths.config_path().exists()
    assert not paths.install_state_path().exists()
    assert policies_backup_count(paths.backups_dir()) >= 2


def policies_backup_count(directory: Path) -> int:
    if not directory.exists():
        return 0
    return len([item for item in directory.iterdir() if item.is_file()])


def test_uninstall_purge_removes_backups(cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]):
    _write(cli_env.home / ".cursor" / "mcp.json", {"mcpServers": {}})
    code, _, _ = _run(capsys, ["setup", "--yes", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0
    assert paths.backups_dir().exists()
    code, out, _ = _run(capsys, ["uninstall", "--yes", "--purge", "--json"])
    assert code == 0
    report = _json_out(out)
    assert report["backups_purged"] is True
    assert not paths.backups_dir().exists()
    assert (cli_env.home / ".cursor" / "mcp.json").exists()


# ---------------------------------------------------------------------------
# MCP bridge lifecycle
# ---------------------------------------------------------------------------


def test_bridge_http_guards(capsys: pytest.CaptureFixture[str]):
    assert bridge.run_bridge(transport="streamable-http", host="0.0.0.0") == 2  # noqa: S104
    assert "loopback only" in capsys.readouterr().err
    assert bridge.run_bridge(transport="streamable-http", host="192.168.1.10") == 2
    capsys.readouterr()
    assert bridge.run_bridge(transport="streamable-http", host="127.0.0.1") == 2
    assert "NEXUS_API_KEY is required" in capsys.readouterr().err
    assert bridge.run_bridge(transport="bogus") == 2
    assert "unsupported bridge transport" in capsys.readouterr().err


@pytest.mark.mcp
def test_bridge_sdk_lifecycle_discovery_invocation_and_errors(
    cli_env: SimpleNamespace, isolated_env: Path
):
    env = os.environ.copy()
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "main.py"), "bridge", "--transport", "stdio"],
        env=env,
        cwd=str(ROOT),
    )

    async def _run_session() -> None:
        async with stdio_client(params) as (read, write):  # noqa: SIM117
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert init.server_info.name == "nexus-toolx"
                ping = await session.send_ping()
                assert ping is not None
                tools = await session.list_tools()
                names = {tool.name for tool in tools.tools}
                assert {"nexus_discover_tools", "nexus_execute_tool"} <= names

                discovered = await session.call_tool("nexus_discover_tools", {"query": "calculator"})
                text = "".join(getattr(block, "text", "") for block in discovered.content)
                payload = json.loads(text)
                tool_id = next(
                    item["id"] for item in payload["items"] if item["full_name"] == "nexus.math.calculator"
                )
                executed = await session.call_tool(
                    "nexus_execute_tool",
                    {"tool_id": tool_id, "params_json": json.dumps({"expression": "2+3*4"})},
                )
                exec_text = "".join(getattr(block, "text", "") for block in executed.content)
                exec_payload = json.loads(exec_text)
                assert exec_payload["status"] == "success"
                assert exec_payload["output"]["result"] == 14.0

                missing = await session.call_tool("nexus_tool_that_does_not_exist", {})
                missing_text = "".join(getattr(block, "text", "") for block in missing.content)
                assert bool(getattr(missing, "is_error", False)) or "unknown tool" in missing_text.lower()

    import asyncio

    asyncio.run(_run_session())

    # Graceful shutdown: no bridge process is left behind.
    deadline = time.time() + 5
    lingering: list[str] = []
    while time.time() < deadline:
        lingering = []
        for child in psutil.Process().children(recursive=True):
            with contextlib.suppress(psutil.Error):
                cmdline = " ".join(child.cmdline())
                if "main.py" in cmdline and "bridge" in cmdline:
                    lingering.append(cmdline)
        if not lingering:
            break
        time.sleep(0.2)
    assert not lingering, f"bridge process still running: {lingering}"


# ---------------------------------------------------------------------------
# Cloud connect / status / disconnect against the real API
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_connect_status_disconnect_real_api(
    api_server: str,
    mcp_gateway: str,
    cli_env: SimpleNamespace,
    capsys: pytest.CaptureFixture[str],
):
    slug = "cli-tenant"
    email = "cli-admin@example.com"
    _register(api_server, slug, email)

    # Wrong password fails cleanly, leaks nothing and writes no credentials.
    code, out, err = _run(
        capsys,
        [
            "connect",
            "--url",
            api_server,
            "--tenant",
            slug,
            "--email",
            email,
            "--password",
            "WrongPassword123!",
            "--json",
        ],
    )
    assert code == 1
    failure = _json_out(out)
    assert failure["ok"] is False
    assert failure["error_kind"] == "auth"
    assert "WrongPassword123!" not in out + err
    assert not paths.credentials_path().exists()

    # Successful password login creates a scoped API key and verifies the MCP gateway.
    code, out, err = _run(
        capsys,
        [
            "connect",
            "--url",
            api_server,
            "--tenant",
            slug,
            "--email",
            email,
            "--password",
            PASSWORD,
            "--mcp-url",
            mcp_gateway,
            "--json",
        ],
    )
    assert code == 0, out + err
    connected = _json_out(out)
    assert connected["ok"] is True
    assert connected["account_connected"] is True
    assert connected["status"] == "connected"
    assert connected["gateway"]["ok"] is True, connected["gateway"]
    assert connected["gateway"]["ping"] is True
    assert connected["gateway"]["tools_count"] == 9
    assert connected["created_api_key"] is True
    assert connected["key_prefix"].startswith("nx_")
    assert connected["scopes"] == ["tools:read", "tools:execute"]
    assert connected["key_id"]
    creds = json.loads(paths.credentials_path().read_text(encoding="utf-8"))
    assert creds["api_key"].startswith("nx_")
    assert creds["api_key"] not in out + err
    assert PASSWORD not in out + err
    config = json.loads(paths.config_path().read_text(encoding="utf-8"))
    assert config["cloud_connected"] is True
    assert config["api_url"] == api_server
    assert PASSWORD not in paths.credentials_path().read_text(encoding="utf-8")
    assert PASSWORD not in paths.config_path().read_text(encoding="utf-8")

    # The saved key authorizes real registry discovery.
    client = cloud.CloudClient(api_server)
    tools = client.search_tools(creds["api_key"], query="calculator", page_size=20)
    calculator_id = next(
        item["id"] for item in tools["items"] if item.get("full_name") == "nexus.math.calculator"
    )
    invoked = client.invoke_tool(creds["api_key"], calculator_id, {"expression": "2+2"})
    assert invoked["status"] == "success", invoked
    assert invoked["output"]["result"] == 4.0

    # Status verifies the key against the live server.
    code, out, _ = _run(capsys, ["status", "--json"])
    assert code == 0
    status = _json_out(out)
    assert status["cloud"]["status"] == "connected"
    assert status["cloud"]["email"] == email
    assert status["cloud"]["role"] == "admin"
    assert status["cloud"]["mcp_gateway"]["ok"] is True
    assert status["cloud"]["api_url"] == api_server
    assert creds["api_key"] not in out

    # Disconnect revokes the key on the server and removes local credentials.
    code, out, _ = _run(capsys, ["disconnect", "--json"])
    assert code == 0
    disconnected = _json_out(out)
    assert disconnected["ok"] is True
    assert disconnected["revoked"] is True
    assert disconnected["status"] == "disconnected"
    assert not paths.credentials_path().exists()
    with pytest.raises(cloud.CloudError) as rejected:
        client.me(creds["api_key"])
    assert rejected.value.kind == "auth"

    code, out, _ = _run(capsys, ["status", "--json"])
    assert code == 0
    assert _json_out(out)["cloud"]["status"] == "not_connected"

    # Disconnect when not connected is a harmless no-op.
    code, out, _ = _run(capsys, ["disconnect", "--json"])
    assert code == 0
    assert _json_out(out)["status"] == "not_connected"


@pytest.mark.integration
def test_connect_with_existing_api_key_and_revocation(
    api_server: str, cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]
):
    slug = "cli-key-tenant"
    email = "cli-key-admin@example.com"
    _register(api_server, slug, email)
    login = httpx.post(
        f"{api_server}/api/v1/auth/login",
        json={"tenant_slug": slug, "email": email, "password": PASSWORD},
        timeout=15.0,
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    created = httpx.post(
        f"{api_server}/api/v1/auth/api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "external-cli-key", "scopes": ["tools:read", "tools:execute"]},
        timeout=15.0,
    )
    assert created.status_code == 201, created.text
    api_key = created.json()["api_key"]
    key_id = created.json()["id"]

    code, out, err = _run(
        capsys,
        ["connect", "--url", api_server, "--api-key", api_key, "--json"],
    )
    assert code == 0, out + err
    report = _json_out(out)
    assert report["created_api_key"] is False
    assert report["key_id"] == key_id
    assert api_key not in out + err

    code, out, _ = _run(capsys, ["disconnect", "--json"])
    assert code == 0
    assert _json_out(out)["revoked"] is True
    check = httpx.get(
        f"{api_server}/api/v1/auth/me",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=15.0,
    )
    assert check.status_code == 401

    # A bad API key is rejected and writes no credentials.
    code, out, _ = _run(
        capsys, ["connect", "--url", api_server, "--api-key", "nx_not-a-real-key", "--json"]
    )
    assert code == 1
    assert _json_out(out)["error_kind"] == "auth"
    assert not paths.credentials_path().exists()


# ---------------------------------------------------------------------------
# API key revocation endpoint authorization
# ---------------------------------------------------------------------------


def test_api_key_revocation_endpoint_enforces_ownership(client):
    admin = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": "rev-tenant",
            "email": "admin@rev.example.com",
            "display_name": "Admin",
            "password": PASSWORD,
            "role": "admin",
        },
    )
    assert admin.status_code == 201, admin.text
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}

    member = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": "rev-tenant",
            "email": "member@rev.example.com",
            "display_name": "Member",
            "password": PASSWORD,
            "role": "member",
        },
    )
    assert member.status_code == 201, member.text
    member_headers = {"Authorization": f"Bearer {member.json()['access_token']}"}

    other = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": "other-tenant",
            "email": "admin@other.example.com",
            "display_name": "Other",
            "password": PASSWORD,
            "role": "admin",
        },
    )
    assert other.status_code == 201, other.text
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    key = client.post(
        "/api/v1/auth/api-keys",
        headers=admin_headers,
        json={"name": "admin-key", "scopes": ["tools:read"]},
    )
    assert key.status_code == 201, key.text
    key_id = key.json()["id"]
    raw_key = key.json()["api_key"]

    # A member cannot revoke another user's key; another tenant cannot either.
    assert client.delete(f"/api/v1/auth/api-keys/{key_id}", headers=member_headers).status_code == 403
    assert client.delete(f"/api/v1/auth/api-keys/{key_id}", headers=other_headers).status_code == 403
    assert client.delete("/api/v1/auth/api-keys/missing-id", headers=admin_headers).status_code == 404

    revoked = client.delete(f"/api/v1/auth/api-keys/{key_id}", headers=admin_headers)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["is_revoked"] is True
    # Idempotent second call.
    again = client.delete(f"/api/v1/auth/api-keys/{key_id}", headers=admin_headers)
    assert again.status_code == 200
    assert again.json()["is_revoked"] is True

    me = client.get("/api/v1/auth/me", headers={"X-API-Key": raw_key})
    assert me.status_code == 401

    # A user may revoke their own key.
    own = client.post(
        "/api/v1/auth/api-keys",
        headers=member_headers,
        json={"name": "member-key"},
    )
    assert own.status_code == 201, own.text
    own_id = own.json()["id"]
    assert client.delete(f"/api/v1/auth/api-keys/{own_id}", headers=member_headers).status_code == 200


# ---------------------------------------------------------------------------
# Cloud failures, retries, URL security
# ---------------------------------------------------------------------------


def test_cloud_retry_backoff_and_bounded_failures(stub_server):
    base_url, state = stub_server
    token_value = "tok-123"  # noqa: S105 - test fixture value
    state["responses"] = [
        (503, {"message": "temporary outage"}),
        (200, {"access_token": token_value, "principal": {}}),
    ]
    client = cloud.CloudClient(base_url, retries=2, backoff=0.01, sleep=lambda _s: None)
    result = client.login(tenant_slug="t", email="a@b.example.com", password=PASSWORD)
    assert result["access_token"] == token_value
    assert len(state["requests"]) == 2

    # Permanent server failure stops after bounded attempts (1 + retries).
    state["requests"].clear()
    state["responses"] = []
    with pytest.raises(cloud.CloudError) as server_error:
        client.login(tenant_slug="t", email="a@b.example.com", password=PASSWORD)
    assert server_error.value.kind == "server"
    assert server_error.value.status == 500
    assert len(state["requests"]) == 3
    assert PASSWORD not in str(server_error.value)

    # Unreachable port fails with a network error.
    closed_port = _free_port()
    unreachable = cloud.CloudClient(f"http://127.0.0.1:{closed_port}", retries=1, backoff=0.01, sleep=lambda _s: None)
    with pytest.raises(cloud.CloudError) as network_error:
        unreachable.health()
    assert network_error.value.kind == "network"
    assert "Cannot reach" in str(network_error.value)


def test_connect_failure_is_clean_and_bounded(
    stub_server, cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]
):
    base_url, state = stub_server
    state["responses"] = []
    code, out, err = _run(
        capsys,
        [
            "connect",
            "--url",
            base_url,
            "--tenant",
            "t",
            "--email",
            "user@example.com",
            "--password",
            PASSWORD,
            "--timeout",
            "2",
            "--json",
        ],
    )
    assert code == 1
    report = _json_out(out)
    assert report["ok"] is False
    assert "Traceback" not in err
    assert PASSWORD not in out + err
    # Login plus create-key is not reached; retries are bounded for login.
    assert len(state["requests"]) == 3
    assert not paths.credentials_path().exists()

    # Unreachable URL.
    code, out, _ = _run(
        capsys,
        [
            "connect",
            "--url",
            f"http://127.0.0.1:{_free_port()}",
            "--email",
            "user@example.com",
            "--password",
            PASSWORD,
            "--timeout",
            "1",
            "--json",
        ],
    )
    assert code == 1
    assert _json_out(out)["error_kind"] == "network"


def test_cloud_url_security_and_gateway_validation():
    assert cloud.normalize_base_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert cloud.normalize_base_url("http://localhost:8000/api/v1/") == "http://localhost:8000"
    assert cloud.normalize_base_url("https://cloud.example.test") == "https://cloud.example.test"
    assert (
        cloud.normalize_base_url("https://cloud.example.test/nexus/api/v1")
        == "https://cloud.example.test/nexus"
    )
    for bad in (
        "http://cloud.example.test",
        "ftp://127.0.0.1",
        "https://user:pass@cloud.example.test",
        "https://cloud.example.test?x=1",
        "not-a-url",
    ):
        with pytest.raises(cloud.CloudError) as invalid:
            cloud.normalize_base_url(bad)
        assert invalid.value.kind == "invalid_url"

    gateway = cloud.verify_mcp_gateway("http://remote.example.test/mcp")
    assert gateway["ok"] is False
    assert "localhost" in gateway["error"]


# ---------------------------------------------------------------------------
# Doctor honesty and low-resource behavior
# ---------------------------------------------------------------------------


def test_doctor_reports_honest_statuses(cli_env: SimpleNamespace, capsys: pytest.CaptureFixture[str]):
    _write(cli_env.home / ".cursor" / "mcp.json", {"mcpServers": {}})
    code, _, _ = _run(capsys, ["setup", "--yes", "--client", "cursor", "--skip-verify", "--json"])
    assert code == 0

    code, out, _ = _run(capsys, ["doctor", "--json"])
    assert code == 0, out
    report = _json_out(out)
    checks = {check["name"]: check for check in report["checks"]}
    assert report["overall"] == "PASS"
    assert report["failed_checks"] == []
    assert checks["python"]["status"] == "PASS"
    assert checks["state_dir"]["status"] == "PASS"
    assert checks["database"]["status"] in {"PASS", "WARN"}
    assert checks["client:cursor"]["status"] == "PASS"
    assert checks["mcp_bridge"]["status"] == "PASS"
    assert checks["cloud"]["status"] == "NOT TESTED"
    assert checks["resources"]["status"] in {"PASS", "WARN"}
    assert "RSS" in checks["resources"]["detail"]

    # Invalid client configuration is a FAIL, not a silent success.
    windsurf = cli_env.home / ".codeium" / "windsurf"
    windsurf.mkdir(parents=True)
    (windsurf / "mcp_config.json").write_text("{broken", encoding="utf-8")
    code, out, _ = _run(capsys, ["doctor", "--json"])
    assert code == 1
    failed = _json_out(out)
    assert "client:windsurf" in failed["failed_checks"]
    assert failed["overall"] == "FAIL"


def test_cli_process_memory_is_bounded(cli_env: SimpleNamespace, isolated_env: Path):
    env = os.environ.copy()
    proc = subprocess.Popen(  # noqa: S603 - fixed local command with sys.executable
        [sys.executable, str(ROOT / "main.py"), "status", "--json"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    handle = psutil.Process(proc.pid)
    peak_rss = 0
    deadline = time.time() + 60
    while proc.poll() is None and time.time() < deadline:
        with contextlib.suppress(psutil.Error):
            peak_rss = max(peak_rss, handle.memory_info().rss)
        time.sleep(0.02)
    out, err = proc.communicate(timeout=30)
    assert proc.returncode == 0, err.decode("utf-8", errors="replace")
    assert json.loads(out.decode("utf-8"))["command"] == "status"
    peak_rss_mb = peak_rss / (1024 * 1024)
    assert peak_rss > 0
    assert peak_rss_mb < 350, f"status command peak RSS {peak_rss_mb:.1f} MB exceeded the 350 MB bound"
