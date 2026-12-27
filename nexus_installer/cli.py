"""Command handlers for the installable NEXUS TOOLX CLI.

Every command performs real work. No command reports success without evidence.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import platform
import shutil
import socket
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.version import __version__
from nexus_installer import agents, bridge, cloud, paths

INSTALLER_COMMANDS: tuple[str, ...] = (
    "setup",
    "status",
    "connect",
    "disconnect",
    "doctor",
    "update",
    "uninstall",
    "bridge",
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _emit(report: dict[str, Any], as_json: bool, human: Callable[[], None] | None = None) -> None:
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    elif human is not None:
        human()


def _confirm(prompt: str) -> bool:
    try:
        answer = input(f"{prompt} [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in {"y", "yes"}


def _approval(
    args: argparse.Namespace, prompt: str, *, dry_run_message: str
) -> tuple[bool, str, int]:
    """Return (proceed, status, exit_code) for a potentially destructive change."""
    if getattr(args, "dry_run", False):
        print(dry_run_message)
        return False, "dry_run", 0
    if getattr(args, "yes", False):
        return True, "approved", 0
    if not sys.stdin.isatty():
        print("No changes were made. Approval is required; re-run with --yes for non-interactive use.")
        return False, "approval_required", 2
    if _confirm(prompt):
        return True, "approved", 0
    print("Cancelled. No changes were made.")
    return False, "cancelled", 0


def _load_state() -> dict[str, Any]:
    state = paths.read_json(paths.install_state_path()) or {}
    if not isinstance(state.get("clients"), dict):
        state["clients"] = {}
    if not isinstance(state.get("backups"), list):
        state["backups"] = []
    state["version"] = paths.STATE_VERSION
    return state


def _record_state(records: list[dict[str, Any]], command: str, removed: list[str] | None = None) -> None:
    state = _load_state()
    now = _now()
    state["updated_at"] = now
    state["last_command"] = command
    for record in records:
        state["clients"][record["client_id"]] = {
            "config_path": record["config_path"],
            "last_action": record["action"],
            "updated_at": now,
        }
        if record.get("backup_path"):
            state["backups"].append(
                {
                    "client_id": record["client_id"],
                    "original_path": record["config_path"],
                    "backup_path": record["backup_path"],
                    "existed": bool(record.get("existed")),
                    "created_at": now,
                }
            )
    for client_id in removed or []:
        state["clients"].pop(client_id, None)
    state["backups"] = state["backups"][-100:]
    paths.write_json(paths.install_state_path(), state)


def bridge_env_values() -> dict[str, str]:
    """Environment values passed to the bridge: absolute DB and sandbox paths, no secrets."""
    from core.config import get_settings

    settings = get_settings()
    env: dict[str, str] = {}
    db = settings.database_url or ""
    if db.startswith("sqlite:///"):
        raw = db[len("sqlite:///") :]
        if raw and raw != ":memory:":
            db_path = Path(raw)
            if not db_path.is_absolute():
                db_path = (Path.cwd() / db_path).resolve()
            env["DATABASE_URL"] = "sqlite:///" + db_path.as_posix()
        else:
            env["DATABASE_URL"] = db
    elif db:
        env["DATABASE_URL"] = db
    env["SANDBOX_WORK_DIR"] = str(Path(settings.sandbox_work_dir).resolve())
    return env


def _expected_entry(root: Path, env_values: dict[str, str], spec: agents.ClientSpec) -> dict[str, Any]:
    return agents.build_entry(
        spec,
        command=sys.executable,
        args=[str((root / "main.py").resolve()), "mcp", "--transport", "stdio"],
        env=env_values,
    )


def _plan_summary(plan: agents.ClientPlan) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "client_id": plan.detection.spec.client_id,
        "label": plan.detection.spec.label,
        "config_path": str(plan.detection.config_path),
        "action": plan.action,
        "reason": plan.reason,
    }
    if plan.action in {"create", "update"}:
        summary["proposed_entry"] = plan.entry
    if plan.action in {"create", "update", "remove"}:
        summary["backup_planned"] = plan.detection.config_path.exists()
    return summary


def _print_plan(plans: list[agents.ClientPlan]) -> None:
    print("Clients:")
    for plan in plans:
        label = plan.detection.spec.label
        print(f"  [{plan.action.upper()}] {label} ({plan.detection.config_path})")
        print(f"      {plan.reason}")
    for plan in plans:
        if plan.action in {"create", "update"} and plan.entry is not None:
            print(f"Proposed entry for {plan.detection.spec.label}:")
            print(json.dumps({agents.SERVER_NAME: plan.entry}, indent=2, ensure_ascii=False))
    if any(p.action in {"create", "update", "remove"} for p in plans) and any(
        p.detection.config_path.exists() for p in plans
    ):
        print(f"Existing configuration files are backed up to: {paths.backups_dir()}")


def _print_verification(verification: dict[str, Any] | None) -> None:
    if verification is None:
        return
    if verification.get("ok"):
        print(
            f"MCP bridge verification: PASS — {verification.get('server_name')} "
            f"{verification.get('server_version', '')} with {verification.get('tools_count', 0)} tools."
        )
    else:
        print(f"MCP bridge verification: FAIL — {verification.get('error', 'unknown error')}")


def _python_ok() -> bool:
    return sys.version_info >= (3, 12)


# ---------------------------------------------------------------------------
# setup
# ---------------------------------------------------------------------------


def cmd_setup(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    report: dict[str, Any] = {
        "command": "setup",
        "ok": True,
        "version": __version__,
        "root": str(paths.project_root()),
        "state_dir": str(paths.home_dir()),
    }
    root = paths.project_root()
    if not _python_ok():
        report.update(ok=False, status="failed", error="Python 3.12 or newer is required.")
        _emit(report, as_json, lambda: print("Error: Python 3.12 or newer is required.", file=sys.stderr))
        return 1

    env_values = bridge_env_values()
    only = set(args.client) if getattr(args, "client", None) else None
    detections = agents.detect_clients(only=only)
    plans = agents.plan_setup(
        detections, root=root, python_exe=sys.executable, bridge_env=env_values
    )
    changes = [p for p in plans if p.action in agents.ACTIONS_APPLIED]
    invalid = [p for p in plans if p.action == "invalid"]
    detected = [d for d in detections if d.installed]
    report["plans"] = [_plan_summary(p) for p in plans]
    report["detected_clients"] = [d.spec.client_id for d in detected]
    report["invalid_configs"] = [
        {"client_id": p.detection.spec.client_id, "error": p.reason} for p in invalid
    ]
    report["applied"] = []
    report["verification"] = None

    def _human() -> None:
        print(f"NEXUS TOOLX {__version__} — setup")
        print(f"Python {platform.python_version()} on {sys.platform} — PASS")
        print(f"Repository: {root}")
        print(f"State directory: {paths.home_dir()}")
        _print_plan(plans)
        if invalid:
            print("Invalid configurations were left untouched:")
            for plan in invalid:
                print(f"  - {plan.detection.spec.label}: {plan.reason}")
        if not detected:
            print("No supported AI client was detected. No agent configuration was changed.")

    if not changes:
        report["status"] = "up_to_date" if detected else "no_clients_detected"
        if not args.skip_verify:
            verification = bridge.verify_local_bridge(root, env=env_values)
            report["verification"] = verification
            report["ok"] = bool(verification.get("ok"))
        else:
            report["verification"] = {"skipped": True}

        def _human_no_changes() -> None:
            _human()
            if detected:
                print("Client configurations are already up to date.")
            _print_verification(report["verification"] if isinstance(report["verification"], dict) else None)

        _emit(report, as_json, _human_no_changes)
        return 0 if report["ok"] else 1

    proceed, status, exit_code = _approval(
        args,
        f"Apply these changes to {len(changes)} client configuration(s)?",
        dry_run_message="Dry run: no changes were made.",
    )
    if not proceed:
        report.update(status=status, ok=(status != "approval_required"))
        _emit(report, as_json, _human)
        return exit_code

    try:
        records = agents.apply_plans(changes, backup_root=paths.backups_dir())
    except agents.InstallError as exc:
        message = str(exc)
        report.update(ok=False, status="rolled_back", error=message)
        _emit(
            report,
            as_json,
            lambda: (_human(), print(f"Error: {message}")),
        )
        return 1

    verification: dict[str, Any] | None = None
    if not args.skip_verify:
        verification = bridge.verify_local_bridge(root, env=env_values)
        if not verification.get("ok"):
            restored = agents.rollback_records(records)
            report.update(
                ok=False,
                status="rolled_back",
                verification=verification,
                restored=restored,
                error="MCP bridge verification failed; configuration changes were rolled back.",
            )
            _emit(
                report,
                as_json,
                lambda: (
                    _human(),
                    _print_verification(verification),
                    print("Error: MCP bridge verification failed; configuration changes were rolled back."),
                ),
            )
            return 1

    _record_state(records, "setup")
    report.update(
        ok=True,
        status="installed",
        applied=records,
        verification=verification if verification is not None else {"skipped": True},
    )

    def _human_installed() -> None:
        _human()
        print("Applied changes:")
        for record in records:
            backup = record.get("backup_path") or "no previous file"
            print(f"  - {record['label']}: {record['action']} ({record['config_path']}); backup: {backup}")
        _print_verification(verification)
        if invalid:
            print("Some client configurations were invalid and were not modified.")
        print("Next: restart the configured AI client, then run 'nexus-toolx doctor'.")

    _emit(report, as_json, _human_installed)
    return 0


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------


def _cloud_state() -> dict[str, Any]:
    cfg = paths.read_json(paths.config_path()) or {}
    creds = paths.read_json(paths.credentials_path())
    info: dict[str, Any] = {
        "configured": bool(cfg.get("cloud_connected")),
        "api_url": cfg.get("api_url", ""),
        "mcp_url": cfg.get("mcp_url", ""),
        "status": "not_connected",
        "email": cfg.get("email", ""),
    }
    if not cfg.get("cloud_connected") or not creds or not creds.get("api_key"):
        return info
    try:
        client = cloud.CloudClient(cfg.get("api_url", ""), timeout=8.0, retries=1)
        me = client.me(creds["api_key"])
        info.update(
            status="connected",
            email=me.get("email") or info["email"],
            role=me.get("role"),
            scopes=me.get("scopes", []),
            tenant_id=me.get("tenant_id"),
        )
    except cloud.CloudError as exc:
        info.update(
            status="auth_failed" if exc.kind in {"auth", "not_found"} else "unreachable",
            error=str(exc),
        )
        return info
    if cfg.get("mcp_url"):
        info["mcp_gateway"] = cloud.verify_mcp_gateway(cfg["mcp_url"], creds["api_key"], timeout=5.0)
    return info


def _collect_status() -> dict[str, Any]:
    root = paths.project_root()
    env_values = bridge_env_values()
    detections = agents.detect_clients()
    client_items: list[dict[str, Any]] = []
    for detection in detections:
        spec = detection.spec
        item: dict[str, Any] = {
            "client_id": spec.client_id,
            "label": spec.label,
            "installed": detection.installed,
            "config_path": str(detection.config_path),
            "reason": detection.reason,
            "status": "not_detected",
        }
        if detection.installed:
            read = agents.read_config(detection.config_path)
            if read.error is not None or read.data is None:
                item.update(status="invalid", error=read.error)
            else:
                existing = agents.entry_for(spec, read.data)
                if existing is None:
                    item["status"] = "not_configured"
                elif existing == _expected_entry(root, env_values, spec):
                    item["status"] = "current"
                else:
                    item["status"] = "outdated"
        client_items.append(item)
    return {
        "command": "status",
        "ok": True,
        "version": __version__,
        "python": platform.python_version(),
        "platform": sys.platform,
        "root": str(root),
        "state_dir": str(paths.home_dir()),
        "install_state_present": paths.install_state_path().exists(),
        "clients": client_items,
        "cloud": _cloud_state(),
    }


def cmd_status(args: argparse.Namespace) -> int:
    report = _collect_status()

    def _human() -> None:
        print(f"NEXUS TOOLX status — version {__version__}")
        print(f"  Python:    {report['python']} ({report['platform']})")
        print(f"  Repository: {report['root']}")
        print(f"  State dir:  {report['state_dir']}")
        print("Clients:")
        for item in report["clients"]:
            print(f"  [{item['status'].upper()}] {item['label']} — {item['config_path']}")
        cloud_info = report["cloud"]
        if cloud_info["status"] == "connected":
            print(f"Cloud: connected to {cloud_info['api_url']} as {cloud_info['email']} (role: {cloud_info['role']})")
            gateway = cloud_info.get("mcp_gateway")
            if gateway is not None:
                if gateway.get("ok"):
                    print(
                        f"MCP gateway: {cloud_info['mcp_url']} — PASS "
                        f"({gateway.get('server_name')}, {gateway.get('tools_count')} tools)"
                    )
                else:
                    print(f"MCP gateway: {cloud_info['mcp_url']} — FAIL ({gateway.get('error')})")
        else:
            extra = f" — {cloud_info.get('error')}" if cloud_info.get("error") else ""
            print(f"Cloud: {cloud_info['status']}{extra}")

    _emit(report, bool(getattr(args, "json", False)), _human)
    return 0


# ---------------------------------------------------------------------------
# connect / disconnect
# ---------------------------------------------------------------------------


def cmd_connect(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    report: dict[str, Any] = {"command": "connect", "ok": False, "status": "failed"}
    url = (getattr(args, "url", "") or "").strip()
    if not url:
        if sys.stdin.isatty():
            url = input("NEXUS TOOLX server URL: ").strip()
        else:
            report.update(error="--url is required in non-interactive mode.", status="usage")
            _emit(report, as_json, lambda: print("Error: --url is required.", file=sys.stderr))
            return 2
    try:
        client = cloud.CloudClient(url, timeout=args.timeout)
    except cloud.CloudError as exc:
        message = str(exc)
        report.update(error=message, error_kind=exc.kind)
        _emit(report, as_json, lambda: print(f"Error: {message}", file=sys.stderr))
        return 1
    report["api_url"] = client.base_url

    api_key: str
    key_id: str | None
    key_prefix: str
    created = False
    tenant_slug = args.tenant or "default"
    email = args.email or ""
    if args.api_key:
        api_key = args.api_key.strip()
        try:
            me = client.me(api_key)
            keys = client.list_api_keys(api_key)
        except cloud.CloudError as exc:
            message = str(exc)
            report.update(error=message, error_kind=exc.kind)
            _emit(report, as_json, lambda: print(f"Error: {message}", file=sys.stderr))
            return 1
        prefix = api_key[:12]
        match = next(
            (k for k in keys if k.get("key_prefix") == prefix and not k.get("is_revoked")), None
        )
        key_id = match.get("id") if match else None
        key_prefix = prefix
        scopes = list(me.get("scopes") or [])
        email = email or me.get("email", "")
    else:
        if not email:
            if sys.stdin.isatty():
                email = input("Email: ").strip()
            else:
                report.update(error="--email is required in non-interactive mode.", status="usage")
                _emit(report, as_json, lambda: print("Error: --email is required.", file=sys.stderr))
                return 2
        password = args.password
        if not password:
            if sys.stdin.isatty():
                password = getpass.getpass("Password: ")
            else:
                report.update(error="--password is required in non-interactive mode.", status="usage")
                _emit(
                    report, as_json, lambda: print("Error: --password is required.", file=sys.stderr)
                )
                return 2
        scopes = [s.strip() for s in (args.scopes or "").split(",") if s.strip()]
        try:
            login = client.login(tenant_slug=tenant_slug, email=email, password=password)
            token = login.get("access_token") or ""
            if not token:
                raise cloud.CloudError("Login response did not include an access token.", kind="protocol")
            created_key = client.create_api_key(
                token, name=f"nexus-toolx-cli@{socket.gethostname()}", scopes=scopes
            )
            api_key = str(created_key.get("api_key") or "")
            if not api_key:
                raise cloud.CloudError("Server did not return an API key.", kind="protocol")
            key_id = created_key.get("id")
            key_prefix = str(created_key.get("key_prefix") or api_key[:12])
            me = client.me(api_key)
            created = True
            email = me.get("email") or email
        except cloud.CloudError as exc:
            message = str(exc)
            report.update(error=message, error_kind=exc.kind)
            _emit(report, as_json, lambda: print(f"Error: {message}", file=sys.stderr))
            return 1

    mcp_url = (args.mcp_url or "").strip()
    gateway: dict[str, Any] | None = None
    if mcp_url:
        gateway = cloud.verify_mcp_gateway(mcp_url, api_key, timeout=min(args.timeout, 10.0))

    old_cfg = paths.read_json(paths.config_path()) or {}
    old_creds = paths.read_json(paths.credentials_path()) or {}
    cfg_data = {
        "version": paths.STATE_VERSION,
        "cloud_connected": True,
        "api_url": client.base_url,
        "mcp_url": mcp_url,
        "tenant_slug": tenant_slug,
        "email": email,
        "connected_at": _now(),
    }
    try:
        paths.write_json(
            paths.credentials_path(),
            {
                "version": paths.STATE_VERSION,
                "api_key": api_key,
                "key_id": key_id,
                "key_prefix": key_prefix,
            },
            private=True,
        )
        paths.write_json(paths.config_path(), cfg_data)
    except OSError as exc:
        if created and key_id:
            with contextlib.suppress(cloud.CloudError):
                client.revoke_api_key(api_key, key_id)
        report.update(error=f"Cannot write local configuration: {exc}")
        _emit(report, as_json, lambda: print(f"Error: {report['error']}", file=sys.stderr))
        return 1

    revoked_previous = False
    previous_id = old_creds.get("key_id")
    if (
        old_creds.get("api_key")
        and previous_id
        and previous_id != key_id
        and old_cfg.get("api_url") == client.base_url
    ):
        try:
            cloud.CloudClient(old_cfg["api_url"], timeout=args.timeout, retries=0).revoke_api_key(
                old_creds["api_key"], previous_id
            )
            revoked_previous = True
        except cloud.CloudError:
            revoked_previous = False

    gateway_ok = gateway is None or bool(gateway.get("ok"))
    report.update(
        ok=gateway_ok,
        account_connected=True,
        status="connected" if gateway_ok else "gateway_unverified",
        email=email,
        tenant_slug=tenant_slug,
        scopes=scopes,
        key_id=key_id,
        key_prefix=key_prefix,
        created_api_key=created,
        gateway=gateway,
        revoked_previous_key=revoked_previous,
        credentials_path=str(paths.credentials_path()),
    )

    def _human() -> None:
        print(f"Connected to {client.base_url} as {email}.")
        print(f"  API key: {key_prefix}... (id: {key_id or 'unknown'}); stored in {paths.credentials_path()}")
        if gateway is not None:
            if gateway.get("ok"):
                print(
                    f"  MCP gateway: PASS ({gateway.get('server_name')}, {gateway.get('tools_count')} tools)"
                )
            else:
                print(f"  MCP gateway: FAIL ({gateway.get('error')})")
        if revoked_previous:
            print("  Previous CLI API key was revoked.")
        if not gateway_ok:
            print("Warning: the account is connected, but the MCP gateway did not answer.")

    _emit(report, as_json, _human)
    return 0 if gateway_ok else 1


def cmd_disconnect(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    cfg = paths.read_json(paths.config_path()) or {}
    creds = paths.read_json(paths.credentials_path())
    report: dict[str, Any] = {
        "command": "disconnect",
        "ok": True,
        "status": "not_connected",
        "revoked": False,
    }
    if not cfg.get("cloud_connected") and not creds:
        _emit(report, as_json, lambda: print("Not connected."))
        return 0

    revoked = False
    revoke_error: str | None = None
    if creds and creds.get("api_key"):
        if creds.get("key_id") and cfg.get("api_url"):
            try:
                client = cloud.CloudClient(cfg["api_url"], timeout=args.timeout, retries=1)
                client.revoke_api_key(creds["api_key"], creds["key_id"])
                revoked = True
            except cloud.CloudError as exc:
                revoke_error = str(exc)
        else:
            revoke_error = "Server-side key id is unknown, so revocation was not confirmed."

    if revoke_error and not args.force_local:
        report.update(ok=False, status="revocation_failed", error=revoke_error)
        _emit(
            report,
            as_json,
            lambda: (
                print(f"Error: {revoke_error}"),
                print("Local credentials were kept. Use --force-local to disconnect locally only."),
            ),
        )
        return 1

    if paths.credentials_path().exists():
        paths.credentials_path().unlink()
    cfg["cloud_connected"] = False
    cfg["mcp_url"] = ""
    cfg["disconnected_at"] = _now()
    paths.write_json(paths.config_path(), cfg)
    report.update(
        ok=True,
        status="disconnected" if revoked else "disconnected_local_only",
        revoked=revoked,
        local_credentials_removed=True,
        warning=revoke_error,
    )

    def _human() -> None:
        if revoked:
            print("Disconnected. The CLI API key was revoked on the server and local credentials were removed.")
        else:
            print("Disconnected locally. Local credentials were removed.")
            if revoke_error:
                print(f"Warning: {revoke_error}")

    _emit(report, as_json, _human)
    return 0


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


def _sqlite_path_from_url(url: str) -> Path | None:
    if not url.startswith("sqlite"):
        return None
    raw = url.split("///", 1)[-1]
    if not raw or raw == ":memory:" or raw.startswith(":memory:"):
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def _database_check() -> dict[str, str]:
    from core.config import get_settings

    settings = get_settings()
    url = settings.database_url or ""
    sqlite_path = _sqlite_path_from_url(url)
    if sqlite_path is not None:
        if sqlite_path.exists():
            return {
                "name": "database",
                "status": "PASS",
                "detail": f"SQLite file found: {sqlite_path} ({sqlite_path.stat().st_size} bytes)",
            }
        return {
            "name": "database",
            "status": "WARN",
            "detail": (
                f"SQLite file not found: {sqlite_path}. It is created by 'main.py init-db', "
                "the API server or the MCP bridge on first start."
            ),
        }
    try:
        from storage.database import check_db_health

        health = check_db_health()
        healthy = health.get("status") == "healthy"
        return {
            "name": "database",
            "status": "PASS" if healthy else "FAIL",
            "detail": f"{url.split('://', 1)[0]} database status: {health.get('status')}",
        }
    except Exception as exc:  # noqa: BLE001 - report configuration/driver failures honestly
        return {"name": "database", "status": "FAIL", "detail": f"Database check failed: {exc}"}


def _resource_check() -> dict[str, str]:
    try:
        import psutil

        memory = psutil.virtual_memory()
        rss_mb = round(psutil.Process().memory_info().rss / (1024 * 1024), 1)
        probe_dir = paths.home_dir().parent if paths.home_dir().parent.exists() else Path.cwd()
        disk = shutil.disk_usage(str(probe_dir))
        available_mb = memory.available // (1024 * 1024)
        free_mb = disk.free // (1024 * 1024)
        status = "PASS" if available_mb >= 300 and free_mb >= 100 else "WARN"
        return {
            "name": "resources",
            "status": status,
            "detail": (
                f"CLI process RSS {rss_mb} MB; available RAM {available_mb} MB; free disk {free_mb} MB"
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {"name": "resources", "status": "WARN", "detail": f"Resource probe unavailable: {exc}"}


def _collect_doctor() -> dict[str, Any]:
    root = paths.project_root()
    env_values = bridge_env_values()
    checks: list[dict[str, str]] = []

    checks.append(
        {
            "name": "python",
            "status": "PASS" if _python_ok() else "FAIL",
            "detail": f"Python {platform.python_version()} (requires 3.12 or newer)",
        }
    )
    files_ok = (root / "main.py").exists() and (root / "integrations" / "mcp_server.py").exists()
    checks.append(
        {
            "name": "project_files",
            "status": "PASS" if files_ok else "FAIL",
            "detail": f"main.py and integrations/mcp_server.py under {root}"
            if files_ok
            else f"Required project files are missing under {root}",
        }
    )
    writable = agents.probe_writable(paths.home_dir())
    checks.append(
        {
            "name": "state_dir",
            "status": "PASS" if writable else "FAIL",
            "detail": f"State directory {paths.home_dir()} is {'writable' if writable else 'not writable'}",
        }
    )
    checks.append(_database_check())

    detections = agents.detect_clients()
    detected_count = 0
    for detection in detections:
        spec = detection.spec
        if not detection.installed:
            continue
        detected_count += 1
        read = agents.read_config(detection.config_path)
        if read.error is not None or read.data is None:
            checks.append(
                {
                    "name": f"client:{spec.client_id}",
                    "status": "FAIL",
                    "detail": f"{spec.label}: invalid configuration at {detection.config_path}: {read.error}",
                }
            )
            continue
        existing = agents.entry_for(spec, read.data)
        if existing is None:
            checks.append(
                {
                    "name": f"client:{spec.client_id}",
                    "status": "WARN",
                    "detail": f"{spec.label}: detected but not configured. Run: nexus-toolx setup",
                }
            )
        elif existing == _expected_entry(root, env_values, spec):
            checks.append(
                {
                    "name": f"client:{spec.client_id}",
                    "status": "PASS",
                    "detail": f"{spec.label}: NEXUS TOOLX entry is current ({detection.config_path})",
                }
            )
        else:
            checks.append(
                {
                    "name": f"client:{spec.client_id}",
                    "status": "WARN",
                    "detail": f"{spec.label}: entry is outdated. Run: nexus-toolx update",
                }
            )
    checks.append(
        {
            "name": "clients",
            "status": "PASS" if detected_count else "WARN",
            "detail": f"{detected_count} supported AI client(s) detected out of {len(detections)} checked",
        }
    )

    verification = bridge.verify_local_bridge(root, env=env_values)
    if verification.get("ok"):
        checks.append(
            {
                "name": "mcp_bridge",
                "status": "PASS",
                "detail": (
                    f"MCP handshake OK — {verification.get('server_name')} "
                    f"{verification.get('server_version', '')}, {verification.get('tools_count', 0)} tools"
                ),
            }
        )
    else:
        checks.append(
            {
                "name": "mcp_bridge",
                "status": "FAIL",
                "detail": f"MCP bridge handshake failed: {verification.get('error')}",
            }
        )

    cloud_info = _cloud_state()
    if cloud_info["status"] == "not_connected":
        checks.append(
            {
                "name": "cloud",
                "status": "NOT TESTED",
                "detail": "Not connected. Run: nexus-toolx connect --url <server>",
            }
        )
    elif cloud_info["status"] == "connected":
        checks.append(
            {
                "name": "cloud",
                "status": "PASS",
                "detail": f"Authenticated at {cloud_info['api_url']} as {cloud_info['email']}",
            }
        )
        gateway = cloud_info.get("mcp_gateway")
        if gateway is not None:
            checks.append(
                {
                    "name": "mcp_gateway",
                    "status": "PASS" if gateway.get("ok") else "WARN",
                    "detail": (
                        f"{cloud_info['mcp_url']} answered with {gateway.get('tools_count')} tools"
                        if gateway.get("ok")
                        else f"{cloud_info['mcp_url']} did not answer: {gateway.get('error')}"
                    ),
                }
            )
    else:
        checks.append(
            {
                "name": "cloud",
                "status": "FAIL",
                "detail": f"{cloud_info['status']}: {cloud_info.get('error', '')}".strip(),
            }
        )

    checks.append(_resource_check())
    failed = [check["name"] for check in checks if check["status"] == "FAIL"]
    return {
        "command": "doctor",
        "ok": not failed,
        "version": __version__,
        "checks": checks,
        "failed_checks": failed,
        "overall": "FAIL" if failed else "PASS",
    }


def cmd_doctor(args: argparse.Namespace) -> int:
    report = _collect_doctor()

    def _human() -> None:
        print(f"NEXUS TOOLX doctor — {report['overall']} (version {__version__})")
        for check in report["checks"]:
            print(f"  [{check['status']}] {check['name']}: {check['detail']}")
        if report["failed_checks"]:
            print(f"Failed checks: {', '.join(report['failed_checks'])}")

    _emit(report, bool(getattr(args, "json", False)), _human)
    return 0 if report["ok"] else 1


# ---------------------------------------------------------------------------
# update
# ---------------------------------------------------------------------------


def cmd_update(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    root = paths.project_root()
    env_values = bridge_env_values()
    report: dict[str, Any] = {
        "command": "update",
        "ok": True,
        "version": __version__,
        "local_version": __version__,
        "server_version": None,
        "update_available": None,
    }
    cfg = paths.read_json(paths.config_path()) or {}
    creds = paths.read_json(paths.credentials_path())
    if cfg.get("cloud_connected") and cfg.get("api_url") and creds and creds.get("api_key"):
        try:
            version_info = cloud.CloudClient(cfg["api_url"], timeout=6.0, retries=0).version()
            report["server_version"] = version_info.get("version")
            report["update_available"] = (
                report["server_version"] != __version__ if report["server_version"] else None
            )
        except cloud.CloudError as exc:
            report["server_version_error"] = str(exc)

    only = set(args.client) if getattr(args, "client", None) else None
    detections = agents.detect_clients(only=only)
    plans = agents.plan_setup(
        detections, root=root, python_exe=sys.executable, bridge_env=env_values
    )
    changes = [p for p in plans if p.action in agents.ACTIONS_APPLIED]
    invalid = [p for p in plans if p.action == "invalid"]
    report["plans"] = [_plan_summary(p) for p in plans]
    report["invalid_configs"] = [
        {"client_id": p.detection.spec.client_id, "error": p.reason} for p in invalid
    ]
    report["applied"] = []
    report["verification"] = None

    if not changes:
        if not args.skip_verify:
            verification = bridge.verify_local_bridge(root, env=env_values)
            report["verification"] = verification
            report["ok"] = bool(verification.get("ok"))
        report["status"] = "up_to_date"

        def _human_current() -> None:
            print("Agent configurations are already current.")
            print("This command refreshes local agent configuration only; it does not upgrade Python packages.")
            if report.get("server_version"):
                print(f"Local version: {__version__}; server version: {report['server_version']}")
            _print_verification(report["verification"] if isinstance(report["verification"], dict) else None)

        _emit(report, as_json, _human_current)
        return 0 if report["ok"] else 1

    proceed, status, exit_code = _approval(
        args,
        f"Refresh {len(changes)} client configuration(s)?",
        dry_run_message="Dry run: no changes were made.",
    )
    if not proceed:
        report.update(status=status, ok=(status != "approval_required"))
        _emit(report, as_json, lambda: _print_plan(plans))
        return exit_code

    try:
        records = agents.apply_plans(changes, backup_root=paths.backups_dir())
    except agents.InstallError as exc:
        message = str(exc)
        report.update(ok=False, status="rolled_back", error=message)
        _emit(report, as_json, lambda: print(f"Error: {message}"))
        return 1

    verification: dict[str, Any] | None = None
    if not args.skip_verify:
        verification = bridge.verify_local_bridge(root, env=env_values)
        if not verification.get("ok"):
            restored = agents.rollback_records(records)
            report.update(
                ok=False,
                status="rolled_back",
                verification=verification,
                restored=restored,
                error="MCP bridge verification failed; configuration changes were rolled back.",
            )
            _emit(
                report,
                as_json,
                lambda: (_print_verification(verification), print(f"Error: {report['error']}")),
            )
            return 1

    _record_state(records, "update")
    report.update(
        ok=True,
        status="updated",
        applied=records,
        verification=verification if verification is not None else {"skipped": True},
    )

    def _human_updated() -> None:
        print("Updated client configuration:")
        for record in records:
            print(
                f"  - {record['label']}: {record['action']} ({record['config_path']}); "
                f"backup: {record.get('backup_path') or 'no previous file'}"
            )
        if invalid:
            print("Invalid configurations were left untouched.")
        if report.get("server_version"):
            print(f"Local version: {__version__}; server version: {report['server_version']}")
        print("This command refreshes local agent configuration only; it does not upgrade Python packages.")
        _print_verification(verification)

    _emit(report, as_json, _human_updated)
    return 0


# ---------------------------------------------------------------------------
# uninstall
# ---------------------------------------------------------------------------


def cmd_uninstall(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    report: dict[str, Any] = {
        "command": "uninstall",
        "ok": True,
        "status": "planned",
        "removed_clients": [],
        "cli_files_removed": [],
        "backups_dir": str(paths.backups_dir()),
        "backups_purged": False,
    }
    detections = agents.detect_clients()
    plans = agents.plan_remove(detections)
    changes = [p for p in plans if p.action in agents.ACTIONS_APPLIED]
    invalid = [p for p in plans if p.action == "invalid"]
    report["plans"] = [_plan_summary(p) for p in plans]
    report["invalid_configs"] = [
        {"client_id": p.detection.spec.client_id, "error": p.reason} for p in invalid
    ]
    cli_files = [
        str(path)
        for path in (paths.credentials_path(), paths.config_path(), paths.install_state_path())
        if path.exists()
    ]
    report["cli_files_planned_for_removal"] = cli_files

    def _human_plan() -> None:
        print("NEXUS TOOLX uninstall")
        print("Agent configuration changes:")
        for plan in plans:
            if plan.action in {"skip", "invalid"}:
                continue
            print(f"  [{plan.action.upper()}] {plan.detection.spec.label} ({plan.detection.config_path}) — {plan.reason}")
        if not changes:
            print("  No NEXUS TOOLX entries were found in agent configurations.")
        if cli_files:
            print("CLI state files to remove:")
            for item in cli_files:
                print(f"  - {item}")
        if args.purge:
            print(f"Backups will be deleted: {paths.backups_dir()}")
        else:
            print(f"Backups will be kept at: {paths.backups_dir()}")
        print("Repository files, databases and tools are not removed.")

    if not changes and not cli_files and not (args.purge and paths.backups_dir().exists()):
        report["status"] = "nothing_to_remove"
        _emit(report, as_json, lambda: (_human_plan(), print("Nothing to uninstall.")))
        return 0

    proceed, status, exit_code = _approval(
        args,
        "Remove NEXUS TOOLX entries and local CLI state?",
        dry_run_message="Dry run: no changes were made.",
    )
    if not proceed:
        report.update(status=status, ok=(status != "approval_required"))
        _emit(report, as_json, _human_plan)
        return exit_code

    if changes:
        try:
            records = agents.apply_plans(changes, backup_root=paths.backups_dir())
        except agents.InstallError as exc:
            message = str(exc)
            report.update(ok=False, status="rolled_back", error=message)
            _emit(report, as_json, lambda: (_human_plan(), print(f"Error: {message}")))
            return 1
        _record_state(records, "uninstall", removed=[r["client_id"] for r in records])
        report["removed_clients"] = records

    removed_files: list[str] = []
    for target in (paths.credentials_path(), paths.config_path(), paths.install_state_path()):
        if target.exists():
            target.unlink()
            removed_files.append(str(target))
    report["cli_files_removed"] = removed_files

    if args.purge and paths.backups_dir().exists():
        shutil.rmtree(paths.backups_dir())
        report["backups_purged"] = True

    report.update(ok=True, status="uninstalled")

    def _human_done() -> None:
        if report["removed_clients"]:
            print("Removed NEXUS TOOLX entries:")
            for record in report["removed_clients"]:
                print(f"  - {record['label']} ({record['config_path']}); backup: {record.get('backup_path') or 'none'}")
        if removed_files:
            print("Removed CLI state files:")
            for item in removed_files:
                print(f"  - {item}")
        if report["backups_purged"]:
            print(f"Backups deleted: {paths.backups_dir()}")
        elif paths.backups_dir().exists():
            print(f"Backups kept at: {paths.backups_dir()}")
        if invalid:
            print("Invalid configurations were left untouched.")
        print("Uninstall complete. Repository files and user tools were not changed.")

    _emit(report, as_json, _human_done)
    return 0


# ---------------------------------------------------------------------------
# bridge
# ---------------------------------------------------------------------------


def cmd_bridge(args: argparse.Namespace) -> int:
    return bridge.run_bridge(transport=args.transport, host=args.host, port=args.port)


# ---------------------------------------------------------------------------
# Argument parser registration and dispatch
# ---------------------------------------------------------------------------


def add_parsers(sub: argparse._SubParsersAction) -> None:
    setup_p = sub.add_parser(
        "setup", help="Detect AI clients and configure the NEXUS TOOLX MCP bridge"
    )
    setup_p.add_argument("--yes", "-y", action="store_true", help="Approve changes without prompting")
    setup_p.add_argument("--dry-run", action="store_true", help="Show proposed changes and exit")
    setup_p.add_argument("--json", action="store_true", help="Print a JSON report")
    setup_p.add_argument(
        "--client",
        action="append",
        choices=list(agents.CLIENT_IDS),
        help="Limit to one client (repeatable)",
    )
    setup_p.add_argument(
        "--skip-verify", action="store_true", help="Skip the MCP bridge handshake check"
    )
    setup_p.set_defaults(command="setup")

    status_p = sub.add_parser("status", help="Show local install and cloud connection status")
    status_p.add_argument("--json", action="store_true", help="Print a JSON report")
    status_p.set_defaults(command="status")

    connect_p = sub.add_parser("connect", help="Authenticate the CLI to a NEXUS TOOLX server")
    connect_p.add_argument("--url", help="Server base URL (https for remote hosts)")
    connect_p.add_argument("--tenant", default="default", help="Tenant slug (default: default)")
    connect_p.add_argument("--email", help="Account email")
    connect_p.add_argument(
        "--password", help="Account password (prefer the interactive prompt for real accounts)"
    )
    connect_p.add_argument("--api-key", help="Use an existing scoped API key instead of a password")
    connect_p.add_argument(
        "--scopes",
        default="tools:read,tools:execute",
        help="Comma-separated scopes for the new CLI API key",
    )
    connect_p.add_argument("--mcp-url", help="Optional MCP gateway URL to verify (for example http://127.0.0.1:8765/mcp)")
    connect_p.add_argument("--timeout", type=float, default=cloud.DEFAULT_TIMEOUT, help="HTTP timeout in seconds")
    connect_p.add_argument("--json", action="store_true", help="Print a JSON report")
    connect_p.set_defaults(command="connect")

    disconnect_p = sub.add_parser("disconnect", help="Revoke the CLI API key and remove local credentials")
    disconnect_p.add_argument("--force-local", action="store_true", help="Remove local credentials even if server revocation fails")
    disconnect_p.add_argument("--timeout", type=float, default=cloud.DEFAULT_TIMEOUT, help="HTTP timeout in seconds")
    disconnect_p.add_argument("--json", action="store_true", help="Print a JSON report")
    disconnect_p.set_defaults(command="disconnect")

    doctor_p = sub.add_parser("doctor", help="Run installation, bridge and connection checks")
    doctor_p.add_argument("--json", action="store_true", help="Print a JSON report")
    doctor_p.set_defaults(command="doctor")

    update_p = sub.add_parser("update", help="Refresh managed agent configurations and re-verify")
    update_p.add_argument("--yes", "-y", action="store_true", help="Approve changes without prompting")
    update_p.add_argument("--dry-run", action="store_true", help="Show proposed changes and exit")
    update_p.add_argument("--json", action="store_true", help="Print a JSON report")
    update_p.add_argument("--client", action="append", choices=list(agents.CLIENT_IDS), help="Limit to one client (repeatable)")
    update_p.add_argument("--skip-verify", action="store_true", help="Skip the MCP bridge handshake check")
    update_p.set_defaults(command="update")

    uninstall_p = sub.add_parser("uninstall", help="Remove NEXUS TOOLX entries and local CLI state")
    uninstall_p.add_argument("--yes", "-y", action="store_true", help="Approve changes without prompting")
    uninstall_p.add_argument("--dry-run", action="store_true", help="Show planned removals and exit")
    uninstall_p.add_argument("--json", action="store_true", help="Print a JSON report")
    uninstall_p.add_argument("--purge", action="store_true", help="Also delete configuration backups")
    uninstall_p.set_defaults(command="uninstall")

    bridge_p = sub.add_parser("bridge", help="Run the lightweight local MCP bridge")
    bridge_p.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    bridge_p.add_argument("--host", default="127.0.0.1", help="Loopback host for streamable-http")
    bridge_p.add_argument("--port", type=int, default=None, help="Port for streamable-http")
    bridge_p.set_defaults(command="bridge")


def dispatch(args: argparse.Namespace) -> int:
    handlers: dict[str, Callable[[argparse.Namespace], int]] = {
        "setup": cmd_setup,
        "status": cmd_status,
        "connect": cmd_connect,
        "disconnect": cmd_disconnect,
        "doctor": cmd_doctor,
        "update": cmd_update,
        "uninstall": cmd_uninstall,
        "bridge": cmd_bridge,
    }
    if args.command not in handlers:
        print(f"Error: unknown command '{args.command}'.", file=sys.stderr)
        return 2
    try:
        return handlers[args.command](args)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
