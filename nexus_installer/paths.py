"""Local state paths and atomic file helpers for the NEXUS TOOLX CLI."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

STATE_VERSION = 1
HOME_ENV = "NEXUS_TOOLX_HOME"


def project_root() -> Path:
    """Return the repository root that contains this package."""
    return Path(__file__).resolve().parents[1]


def home_dir() -> Path:
    """Return the CLI state directory (override with NEXUS_TOOLX_HOME)."""
    override = os.environ.get(HOME_ENV, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".nexus-toolx").resolve()


def config_path() -> Path:
    return home_dir() / "config.json"


def credentials_path() -> Path:
    return home_dir() / "credentials.json"


def install_state_path() -> Path:
    return home_dir() / "install.json"


def backups_dir() -> Path:
    return home_dir() / "backups"


def read_json(path: Path) -> dict[str, Any] | None:
    """Read a JSON object; return None when missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def atomic_write_text(path: Path, text: str, *, private: bool = False) -> None:
    """Write text atomically (temp file in the same directory + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            with suppress(OSError):
                os.chmod(tmp, path.stat().st_mode & 0o777)
        if private:
            with suppress(OSError):
                os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        with suppress(OSError):
            tmp.unlink()
        raise


def write_json(path: Path, data: dict[str, Any], *, private: bool = False) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", private=private)
