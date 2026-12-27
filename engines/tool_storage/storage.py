"""Local artifact storage for packages and backups.

Metadata stays in the database. Large ZIP packages are written outside database
records, under a configurable root (``TOOL_STORAGE_DIR``). The interface is small
so another backend can replace it without changing the registry.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from core.config import get_settings
from engines.tool_storage.common import safe_rel_path, sha256_bytes


class ArtifactStorage:
    def __init__(self, root: str | None = None) -> None:
        configured = root or get_settings().tool_storage_dir
        self.root = Path(configured).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, relative: str) -> Path:
        normalized = safe_rel_path(relative)
        parts = PurePosixPath(normalized).parts
        if (
            PurePosixPath(normalized).is_absolute()
            or not parts
            or any(part in {".", ".."} for part in parts)
        ):
            raise ValueError("Storage path must stay inside the storage root.")
        target = os.path.realpath(os.path.join(str(self.root), normalized))
        root = os.path.realpath(str(self.root))
        if not target.startswith(root + os.sep):
            raise ValueError("Storage path escapes the configured root.")
        return Path(target)

    def save_bytes(self, relative: str, data: bytes, *, overwrite: bool = False) -> dict[str, Any]:
        target = self._path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not overwrite:
            raise FileExistsError(f"Artifact already exists: {relative}")
        fd, temp_name = tempfile.mkstemp(prefix=".nexus-", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return {"path": relative, "sha256": sha256_bytes(data), "size_bytes": len(data)}

    def read_bytes(self, relative: str) -> bytes:
        return self._path(relative).read_bytes()

    def exists(self, relative: str) -> bool:
        return self._path(relative).is_file()

    def usage(self) -> dict[str, Any]:
        files = 0
        total = 0
        for path in self.root.rglob("*"):
            if path.is_file():
                files += 1
                total += path.stat().st_size
        return {"backend": "local", "root": str(self.root), "files": files, "bytes": total}
