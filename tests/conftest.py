"""Shared pytest fixtures isolating every test run onto a fresh SQLite database."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import reset_settings_cache
from storage.database import dispose_db, init_db


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    db_path = tmp_path / "test_nexus.db"
    sbx_dir = tmp_path / "sandbox"
    sbx_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-chars-long-nexus!")
    monkeypatch.setenv("ENCRYPTION_KEY", "test-encryption-key-for-fernet-isolation-1234")
    monkeypatch.setenv("SANDBOX_WORK_DIR", str(sbx_dir))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    reset_settings_cache()
    dispose_db()
    init_db()
    yield tmp_path
    dispose_db()
    reset_settings_cache()


@pytest.fixture
def client(isolated_env: Path) -> Generator[TestClient, None, None]:
    from api.app import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c
