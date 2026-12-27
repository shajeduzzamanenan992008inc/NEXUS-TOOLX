"""AI client detection, configuration plans, backups, atomic updates and rollback.

Only clients that this module describes are ever modified. Each client has its
own documented configuration layout (for example VS Code uses ``servers`` while
most other clients use ``mcpServers``).
"""

from __future__ import annotations

import copy
import json
import os
import platform
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nexus_installer.paths import atomic_write_text

SERVER_NAME = "nexus-toolx"

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class ClientSpec:
    client_id: str
    label: str
    root_key: str
    entry_type: str | None
    binaries: tuple[str, ...]


CLIENT_SPECS: tuple[ClientSpec, ...] = (
    ClientSpec("claude-desktop", "Claude Desktop", "mcpServers", None, ()),
    ClientSpec("claude-code", "Claude Code", "mcpServers", "stdio", ("claude",)),
    ClientSpec("cursor", "Cursor", "mcpServers", "stdio", ("cursor", "cursor.cmd")),
    ClientSpec("vscode", "VS Code", "servers", "stdio", ("code", "code.cmd")),
    ClientSpec("windsurf", "Windsurf", "mcpServers", None, ("windsurf", "windsurf.cmd")),
    ClientSpec("gemini-cli", "Gemini CLI", "mcpServers", None, ("gemini",)),
)
SPECS_BY_ID: dict[str, ClientSpec] = {spec.client_id: spec for spec in CLIENT_SPECS}
CLIENT_IDS: tuple[str, ...] = tuple(spec.client_id for spec in CLIENT_SPECS)
ACTIONS_APPLIED = {"create", "update", "remove"}


class InstallError(Exception):
    """Raised when a configuration change cannot be applied or validated."""


@dataclass
class Detection:
    spec: ClientSpec
    installed: bool
    config_path: Path
    config_exists: bool
    reason: str


@dataclass
class ConfigRead:
    path: Path
    exists: bool
    data: dict[str, Any] | None
    error: str | None


@dataclass
class ClientPlan:
    detection: Detection
    action: str  # create | update | unchanged | remove | skip | invalid
    reason: str
    data: dict[str, Any] | None = None
    entry: dict[str, Any] | None = None
    expected_entry: dict[str, Any] | None = field(default=None)


def _env_path(env: dict[str, str], key: str, home: Path, fallback: str) -> Path:
    raw = env.get(key, "").strip()
    return Path(raw) if raw else home / fallback


def _config_candidates(
    client_id: str, env: dict[str, str], home: Path, os_name: str
) -> list[Path]:
    if client_id == "claude-desktop":
        if os_name.startswith("win"):
            return [_env_path(env, "APPDATA", home, "AppData/Roaming") / "Claude" / "claude_desktop_config.json"]
        if os_name == "darwin":
            return [home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
        xdg = Path(env.get("XDG_CONFIG_HOME") or (home / ".config"))
        return [xdg / "Claude" / "claude_desktop_config.json"]
    if client_id == "claude-code":
        return [home / ".claude.json"]
    if client_id == "cursor":
        return [home / ".cursor" / "mcp.json"]
    if client_id == "vscode":
        if os_name.startswith("win"):
            return [_env_path(env, "APPDATA", home, "AppData/Roaming") / "Code" / "User" / "mcp.json"]
        if os_name == "darwin":
            return [home / "Library" / "Application Support" / "Code" / "User" / "mcp.json"]
        xdg = Path(env.get("XDG_CONFIG_HOME") or (home / ".config"))
        return [xdg / "Code" / "User" / "mcp.json"]
    if client_id == "windsurf":
        return [home / ".codeium" / "windsurf" / "mcp_config.json"]
    if client_id == "gemini-cli":
        return [home / ".gemini" / "settings.json"]
    return []


def detect_client(
    spec: ClientSpec,
    *,
    env: dict[str, str] | None = None,
    home: Path | None = None,
    os_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> Detection:
    env_map = dict(os.environ if env is None else env)
    home_path = (Path.home() if home is None else Path(home)).resolve()
    system = (sys_platform() if os_name is None else os_name).lower()
    path = _config_candidates(spec.client_id, env_map, home_path, system)[0]
    if path.exists():
        return Detection(spec, True, path, True, f"configuration file found at {path}")
    marker_dirs = [home_path / ".claude"] if spec.client_id == "claude-code" else [path.parent]
    for marker in marker_dirs:
        if marker.exists():
            return Detection(spec, True, path, False, f"application directory found at {marker}")
    for binary in spec.binaries:
        found = which(binary)
        if found:
            return Detection(spec, True, path, False, f"command '{binary}' found on PATH")
    return Detection(spec, False, path, False, "not detected")


def sys_platform() -> str:
    return platform.system().lower().replace("windows", "win32").replace("darwin", "darwin")


def detect_clients(
    *,
    only: set[str] | None = None,
    env: dict[str, str] | None = None,
    home: Path | None = None,
    os_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> list[Detection]:
    selected = [s for s in CLIENT_SPECS if only is None or s.client_id in only]
    return [
        detect_client(spec, env=env, home=home, os_name=os_name, which=which) for spec in selected
    ]


def build_entry(spec: ClientSpec, *, command: str, args: list[str], env: dict[str, str]) -> dict[str, Any]:
    entry: dict[str, Any] = {}
    if spec.entry_type:
        entry["type"] = spec.entry_type
    entry["command"] = command
    entry["args"] = list(args)
    entry["env"] = dict(env)
    return entry


def read_config(path: Path) -> ConfigRead:
    if not path.exists():
        return ConfigRead(path, False, {}, None)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return ConfigRead(path, True, None, f"cannot read file: {exc}")
    try:
        parsed = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as exc:
        return ConfigRead(path, True, None, f"invalid JSON: {exc.msg} (line {exc.lineno})")
    if not isinstance(parsed, dict):
        return ConfigRead(path, True, None, "configuration root must be a JSON object")
    return ConfigRead(path, True, parsed, None)


def _entry_for(data: dict[str, Any], root_key: str) -> Any:
    block = data.get(root_key)
    if isinstance(block, dict):
        return block.get(SERVER_NAME)
    return None


def entry_for(spec: ClientSpec, data: dict[str, Any]) -> Any:
    """Return the NEXUS TOOLX entry from an already-parsed configuration object."""
    return _entry_for(data, spec.root_key)


def _validate_root(data: dict[str, Any], root_key: str) -> str | None:
    if root_key in data and not isinstance(data[root_key], dict):
        return f"'{root_key}' must be a JSON object"
    return None


def plan_setup(
    detections: list[Detection],
    *,
    root: Path,
    python_exe: str,
    bridge_env: dict[str, str],
) -> list[ClientPlan]:
    args = [str((root / "main.py").resolve()), "mcp", "--transport", "stdio"]
    plans: list[ClientPlan] = []
    for detection in detections:
        spec = detection.spec
        if not detection.installed:
            plans.append(ClientPlan(detection, "skip", detection.reason))
            continue
        read = read_config(detection.config_path)
        if read.error is not None or read.data is None:
            plans.append(ClientPlan(detection, "invalid", read.error or "unreadable configuration"))
            continue
        root_error = _validate_root(read.data, spec.root_key)
        if root_error:
            plans.append(ClientPlan(detection, "invalid", root_error))
            continue
        entry = build_entry(spec, command=python_exe, args=args, env=bridge_env)
        existing = _entry_for(read.data, spec.root_key)
        if existing == entry:
            plans.append(
                ClientPlan(detection, "unchanged", "configuration is current", read.data, entry, entry)
            )
            continue
        new_data = copy.deepcopy(read.data)
        block = new_data.setdefault(spec.root_key, {})
        block[SERVER_NAME] = entry
        action = "update" if existing is not None else "create"
        reason = "replace existing entry" if existing is not None else "add entry"
        plans.append(ClientPlan(detection, action, reason, new_data, entry, entry))
    return plans


def plan_remove(detections: list[Detection]) -> list[ClientPlan]:
    plans: list[ClientPlan] = []
    for detection in detections:
        spec = detection.spec
        if not detection.installed:
            plans.append(ClientPlan(detection, "skip", detection.reason))
            continue
        read = read_config(detection.config_path)
        if read.error is not None or read.data is None:
            plans.append(ClientPlan(detection, "invalid", read.error or "unreadable configuration"))
            continue
        root_error = _validate_root(read.data, spec.root_key)
        if root_error:
            plans.append(ClientPlan(detection, "invalid", root_error))
            continue
        if _entry_for(read.data, spec.root_key) is None:
            plans.append(ClientPlan(detection, "unchanged", "no NEXUS TOOLX entry present", read.data))
            continue
        new_data = copy.deepcopy(read.data)
        new_data[spec.root_key].pop(SERVER_NAME, None)
        plans.append(
            ClientPlan(detection, "remove", "remove NEXUS TOOLX entry", new_data, None, None)
        )
    return plans


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def _backup_file(path: Path, backup_root: Path, client_id: str) -> Path:
    backup_root.mkdir(parents=True, exist_ok=True)
    target = backup_root / f"{_timestamp()}-{client_id}-{path.name}"
    shutil.copy2(path, target)
    return target


def _validate_plan(plan: ClientPlan) -> None:
    read = read_config(plan.detection.config_path)
    if read.error is not None or read.data is None:
        raise InstallError(
            f"Validation failed for {plan.detection.spec.label}: {read.error or 'unreadable file'}"
        )
    actual = _entry_for(read.data, plan.detection.spec.root_key)
    if plan.expected_entry is None:
        if actual is not None:
            raise InstallError(
                f"Validation failed for {plan.detection.spec.label}: entry is still present."
            )
    elif actual != plan.expected_entry:
        raise InstallError(
            f"Validation failed for {plan.detection.spec.label}: written entry does not match."
        )


def rollback_records(records: list[dict[str, Any]]) -> list[str]:
    """Restore files from backup records. Returns a list of restored paths."""
    restored: list[str] = []
    for record in reversed(records):
        path = Path(record["config_path"])
        if record.get("existed") and record.get("backup_path"):
            backup = Path(record["backup_path"])
            atomic_write_text(path, backup.read_text(encoding="utf-8"))
            restored.append(str(path))
        elif not record.get("existed") and path.exists():
            path.unlink()
            restored.append(str(path))
    return restored


def apply_plans(plans: list[ClientPlan], *, backup_root: Path) -> list[dict[str, Any]]:
    """Back up, write and validate every create/update/remove plan atomically.

    If any write or validation fails, all changes from this run are rolled back.
    """
    applied: list[dict[str, Any]] = []
    try:
        for plan in plans:
            if plan.action not in ACTIONS_APPLIED or plan.data is None:
                continue
            path = plan.detection.config_path
            existed = path.exists()
            backup_path: Path | None = None
            if existed:
                backup_path = _backup_file(path, backup_root, plan.detection.spec.client_id)
            atomic_write_text(
                path, json.dumps(plan.data, indent=2, ensure_ascii=False) + "\n"
            )
            applied.append(
                {
                    "client_id": plan.detection.spec.client_id,
                    "label": plan.detection.spec.label,
                    "config_path": str(path),
                    "action": plan.action,
                    "existed": existed,
                    "backup_path": str(backup_path) if backup_path else None,
                }
            )
            _validate_plan(plan)
        return applied
    except (InstallError, OSError, ValueError) as exc:
        restored = rollback_records(applied)
        detail = f" (rolled back: {', '.join(restored)})" if restored else ""
        if isinstance(exc, InstallError):
            raise InstallError(f"{exc}{detail}") from exc
        raise InstallError(f"Configuration update failed: {exc}{detail}") from exc


def probe_writable(path: Path) -> bool:
    """Best-effort check that a directory can be created and written."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return os.access(path, os.W_OK)
    except OSError:
        return False
