"""Tests for background worker processing, backup/restore recovery, and registry scale."""

from __future__ import annotations

import pytest

from core.intelligence.ops_engines import RecoveryIntelligenceEngine
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
from scripts.benchmark_registry import run_benchmark
from storage.database import session_scope
from workers.worker import enqueue_job, process_one_job


@pytest.mark.integration
def test_background_worker_and_backup_restore(isolated_env):
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        tid = tenant.id

    job_id = enqueue_job(tid, "noop_healthcheck", {"ping": "pong"})
    res = process_one_job()
    assert res is not None
    assert res["id"] == job_id
    assert res["status"] == "completed"
    assert res["result"]["echo"] == {"ping": "pong"}

    rec = RecoveryIntelligenceEngine()
    backup_dir = isolated_env / "backups"
    b = rec.create_backup(str(backup_dir))
    assert b["created"] is True
    assert b["size_bytes"] > 0

    r = rec.restore_backup(b["backup_path"])
    assert r["restored"] is True


@pytest.mark.load
def test_10k_tool_metadata_registry_benchmark():
    result = run_benchmark(count=10_500, cleanup=True)
    assert result["inserted_count"] == 10_500
    assert result["categories_covered"] == 25
    assert result["keyword_matches"] == 1
    assert result["pagination_returned"] == 50
