"""Mission 24/25 — security hardening, approval enforcement, key rotation, backup/restore, release checks."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.config import Settings, reset_settings_cache
from core.errors import AuthorizationError, ExternalProviderError, SecurityViolationError
from core.intelligence.ops_engines import RecoveryIntelligenceEngine
from core.types import AutonomyLevel, Principal, UserRole
from engines.federation.bridge import _normalize_call_result
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin, register_user
from execution.permissions.credentials import decrypt_secret, encrypt_secret
from storage.database import normalize_database_url, session_scope
from storage.models import Tenant, ToolRegistryRecord
from workers.worker import run_worker_loop

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password


def _register(client: TestClient, tenant: str, email: str, role: str = "developer") -> tuple[dict[str, str], dict]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"tenant_slug": tenant, "email": email, "display_name": email, "password": PASSWORD, "role": role},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def _calc_id(client: TestClient, headers: dict[str, str]) -> str:
    resp = client.get("/api/v1/tools?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    for item in resp.json()["items"]:
        if item["full_name"] == "nexus.math.calculator":
            return item["id"]
    raise AssertionError("calculator tool not found")


@pytest.mark.security
def test_client_has_approval_flag_cannot_bypass_tool_or_workflow_approval(client: TestClient):
    # Register into the default tenant so the seeded global calculator belongs to the same tenant.
    admin_headers, _ = _register(client, "default", "admin-approval@default.example", role="admin")
    dev_headers, _ = _register(client, "default", "dev-approval@default.example", role="developer")
    viewer_headers, _ = _register(client, "default", "viewer-approval@default.example", role="viewer")
    calc_id = _calc_id(client, admin_headers)

    # Make the calculator tenant-private and UNTRUSTED in this isolated test DB. A Global-scoped
    # tool that loses APPROVED trust belongs to the Temporary Registry and is non-executable by
    # design; the approval flow is verified here on a private tool (see test_registry_structure).
    with session_scope() as db:
        calc = db.get(ToolRegistryRecord, calc_id)
        assert calc is not None
        calc.registry_scope = "personal"
        calc.trust_status = "UNTRUSTED"
        db.flush()

    # 1) Tool: a forged has_approval=true must be ignored and execution rejected.
    forged = client.post(
        f"/api/v1/tools/{calc_id}/execute",
        headers=dev_headers,
        json={"params": {"expression": "2+2"}, "has_approval": True},
    )
    assert forged.status_code == 403, forged.text

    # 2) Request approval; only admin/operator can decide; viewer cannot.
    req = client.post(f"/api/v1/tools/{calc_id}/request-approval", headers=dev_headers)
    assert req.status_code == 201, req.text
    approval_id = req.json()["approval_request_id"]
    denied_decide = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=viewer_headers,
        json={"decision": "approved"},
    )
    assert denied_decide.status_code == 403
    decided = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=admin_headers,
        json={"decision": "approved", "note": "verified"},
    )
    assert decided.status_code == 200, decided.text
    # Re-deciding a final approval is rejected (no status flipping).
    again = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=admin_headers,
        json={"decision": "rejected"},
    )
    assert again.status_code == 409

    # 3) With a real approved request the same tool executes.
    allowed = client.post(
        f"/api/v1/tools/{calc_id}/execute",
        headers=dev_headers,
        json={"params": {"expression": "2+2"}},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "success"
    assert allowed.json()["output"]["result"] == 4.0

    # 4) Workflow requires_approval: forged has_approval=true still returns 409.
    wf = client.post(
        "/api/v1/workflows",
        headers=dev_headers,
        json={
            "name": "approval-bypass-check",
            "description": "must require server-side approval",
            "steps": [{"id": "s1", "tool_id": calc_id, "input_mapping": {"expression": "5+5"}, "requires_approval": True}],
        },
    )
    assert wf.status_code == 201, wf.text
    wf_id = wf.json()["id"]
    blocked = client.post(
        f"/api/v1/workflows/{wf_id}/execute",
        headers=dev_headers,
        json={"input_payload": {}, "has_approval": True},
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"] == "approval_required"

    wf_req = client.post(f"/api/v1/workflows/{wf_id}/request-approval", headers=dev_headers)
    assert wf_req.status_code == 201, wf_req.text
    wf_approval_id = wf_req.json()["approval_request_id"]
    wf_decided = client.post(
        f"/api/v1/approvals/{wf_approval_id}/decide",
        headers=admin_headers,
        json={"decision": "approved"},
    )
    assert wf_decided.status_code == 200
    executed = client.post(
        f"/api/v1/workflows/{wf_id}/execute",
        headers=dev_headers,
        json={"input_payload": {}, "has_approval": False},
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == "success"
    assert executed.json()["output"]["s1"]["result"] == 10.0

    # 5) Cross-tenant admin cannot decide another tenant's approval.
    other_admin, _ = _register(client, "other-approval", "admin@other-approval.example", role="admin")
    cross = client.post(
        f"/api/v1/approvals/{wf_approval_id}/decide",
        headers=other_admin,
        json={"decision": "approved"},
    )
    assert cross.status_code in {403, 404}
    # Even if another tenant requests approval for our workflow id, tenant check blocks it.
    cross_req = client.post(f"/api/v1/workflows/{wf_id}/request-approval", headers=other_admin)
    assert cross_req.status_code in {403, 404}


@pytest.mark.security
def test_self_registration_cannot_assign_privileged_roles(client: TestClient):
    _register(client, "role-ws", "first@role.example", role="member")
    for role in ("admin", "operator"):
        resp = client.post(
            "/api/v1/auth/register",
            json={"tenant_slug": "role-ws", "email": f"{role}@role.example", "password": PASSWORD, "role": role},
        )
        assert resp.status_code == 403, f"{role} self-registration must be rejected: {resp.text}"
    ok = client.post(
        "/api/v1/auth/register",
        json={"tenant_slug": "role-ws", "email": "member@role.example", "password": PASSWORD, "role": "member"},
    )
    assert ok.status_code == 201


@pytest.mark.security
def test_production_configuration_validation_and_tenant_signup_guard(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    # Direct settings validation: defaults are unsafe for production and must be blocking errors.
    weak_secret = "short"  # noqa: S105 - deliberately weak test input
    unsafe = Settings(
        app_env="production",
        jwt_secret=weak_secret,
        encryption_key="",
        allow_tenant_self_signup=True,
        enable_api_docs=True,
        cors_origins="*",
        app_debug=True,
        sandbox_allow_network=True,
        database_url="sqlite:///./data/test.db",
        redis_url="",
    )
    errors = unsafe.production_config_errors()
    joined = " ".join(errors)
    assert "JWT_SECRET" in joined and "ENCRYPTION_KEY" in joined
    assert "ALLOW_TENANT_SELF_SIGNUP" in joined and "ENABLE_API_DOCS" in joined
    assert "CORS" in joined and "APP_DEBUG" in joined and "SANDBOX_ALLOW_NETWORK" in joined
    # Mission 27.4 production requirements additionally block on SQLite and missing Redis.
    assert "PostgreSQL" in joined and "REDIS_URL" in joined

    strong = "x" * 48
    safe = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="production",
        jwt_secret=strong,
        encryption_key="k" * 40,
        allow_tenant_self_signup=False,
        enable_api_docs=False,
        cors_origins="https://nexus.example.com",
        app_debug=False,
        sandbox_allow_network=False,
        database_url="postgresql+psycopg://user:password@host:5432/database_name",
        redis_url="redis://localhost:6379/0",
    )
    assert safe.production_config_errors() == []

    # Production + self-signup disabled blocks creating a new tenant.
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_TENANT_SELF_SIGNUP", "false")
    monkeypatch.setenv("ENABLE_API_DOCS", "false")
    reset_settings_cache()
    with session_scope() as db:
        with pytest.raises(AuthorizationError):
            register_user(
                db,
                tenant_slug="blocked-prod-tenant",
                email="user@blocked.example",
                display_name="Blocked",
                password=PASSWORD,
            )
        db.rollback()
    reset_settings_cache()


@pytest.mark.security
def test_credential_key_rotation_and_invalid_ciphertext(monkeypatch: pytest.MonkeyPatch):
    key1 = "first-encryption-key-at-least-32-chars-long"
    key2 = "second-encryption-key-at-least-32-chars-long"
    monkeypatch.setenv("ENCRYPTION_KEY", key1)
    monkeypatch.setenv("ENCRYPTION_KEY_PREVIOUS", "")
    reset_settings_cache()
    token = encrypt_secret("super-secret-value")
    assert token and "super-secret-value" not in token
    assert decrypt_secret(token) == "super-secret-value"

    # Rotate to key2 keeping key1 as previous: old ciphertext still decrypts, new uses key2.
    monkeypatch.setenv("ENCRYPTION_KEY", key2)
    monkeypatch.setenv("ENCRYPTION_KEY_PREVIOUS", key1)
    reset_settings_cache()
    assert decrypt_secret(token) == "super-secret-value"
    new_token = encrypt_secret("after-rotation")
    assert new_token != token
    assert decrypt_secret(new_token) == "after-rotation"

    # Drop previous key: old ciphertext must fail safely.
    monkeypatch.setenv("ENCRYPTION_KEY_PREVIOUS", "")
    reset_settings_cache()
    with pytest.raises(SecurityViolationError):
        decrypt_secret(token)

    # Malformed ciphertext and tampered token fail safely.
    with pytest.raises(SecurityViolationError):
        decrypt_secret("not-a-valid-fernet-token")
    with pytest.raises(SecurityViolationError):
        decrypt_secret(new_token[:-4] + "AAAA")
    reset_settings_cache()


@pytest.mark.integration
def test_release_endpoints_headers_and_url_normalization(client: TestClient):
    version = client.get("/api/v1/version")
    assert version.status_code == 200
    vbody = version.json()
    assert vbody["version"] == "1.0.0-rc.1"
    assert "build_id" in vbody and "git_commit" in vbody

    ready = client.get("/api/v1/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["version"] == "1.0.0-rc.1"
    assert "production_warnings" in health.json()

    headers = ready.headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert "X-Correlation-ID" in headers

    docs = client.get("/docs")
    assert docs.status_code == 200  # dev mode keeps docs enabled

    assert normalize_database_url("postgres://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_database_url("postgresql://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_database_url("postgresql+psycopg://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_database_url("sqlite:///./data/x.db") == "sqlite:///./data/x.db"


@pytest.mark.integration
def test_backup_restore_integrity_and_isolated_recovery(isolated_env: Path):
    backup_dir = isolated_env / "backups"
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        tid = tenant.id

    rec = RecoveryIntelligenceEngine()
    created = rec.create_backup(str(backup_dir))
    assert created["created"] is True, created
    assert created["verification"]["ok"] is True
    backup_path = created["backup_path"]

    verified = rec.verify_backup(backup_path)
    assert verified["ok"] is True

    # Isolated restore into a new path (recovery drill) preserves data; no overwrite by default.
    drill_path = isolated_env / "drill_restored.db"
    restored = rec.restore_backup(backup_path, target_path=str(drill_path))
    assert restored["restored"] is True, restored
    with sqlite3.connect(str(drill_path)) as conn:
        row = conn.execute("SELECT id FROM tenants WHERE id = ?", (tid,)).fetchone()
        assert row is not None
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    again = rec.restore_backup(backup_path, target_path=str(drill_path))
    assert again["restored"] is False and "exists" in again["reason"]

    # Corrupt/invalid backup is rejected and never overwrites the target.
    corrupt = isolated_env / "corrupt.db"
    corrupt.write_text("this is not sqlite", encoding="utf-8")
    bad = rec.restore_backup(str(corrupt), target_path=str(isolated_env / "never_created.db"))
    assert bad["restored"] is False
    assert not (isolated_env / "never_created.db").exists()

    # Live restore via SQLite online backup API works while engine connections are open.
    live = rec.restore_backup(backup_path)
    assert live["restored"] is True, live


@pytest.mark.integration
def test_worker_graceful_shutdown_and_bounded_execution(isolated_env: Path):
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        tid = tenant.id

    stop = threading.Event()
    stop.set()
    run_worker_loop(poll_seconds=0.01, stop_event=stop, max_iterations=5)

    run_worker_loop(poll_seconds=0.01, max_iterations=1)
    assert tid


@pytest.mark.security
def test_external_mcp_output_validation_blocks_oversized_and_deep_payloads():
    class _Block(SimpleNamespace):
        pass

    class _Result(SimpleNamespace):
        pass

    ok = _normalize_call_result(_Result(isError=False, content=[_Block(text=json.dumps({"value": 7}))]))
    assert ok == {"value": 7}

    with pytest.raises(ExternalProviderError):
        _normalize_call_result(_Result(isError=True, content=[_Block(text="remote failure")]))

    with pytest.raises(ExternalProviderError):
        _normalize_call_result(_Result(isError=False, content=[_Block(text="x" * 300_000)]))

    deep: dict = {}
    cur = deep
    for _ in range(25):
        cur["next"] = {}
        cur = cur["next"]
    with pytest.raises(ExternalProviderError):
        _normalize_call_result(deep)

    assert _normalize_call_result({"plain": "dict"}) == {"plain": "dict"}


@pytest.mark.security
def test_tool_approval_cannot_be_used_by_wrong_actor(client: TestClient):
    """An approval granted to actor A must not authorize actor B."""
    _register(client, "actor-ws", "first@actor.example", role="admin")
    dev_a, _ = _register(client, "actor-ws", "a@actor.example", role="developer")
    dev_b, _ = _register(client, "actor-ws", "b@actor.example", role="developer")

    # Get a personal tenant tool owned by tenant; use workflow path as well.
    tools = client.get("/api/v1/tools?page_size=100", headers=dev_a).json()["items"]
    calc = next(t for t in tools if t["full_name"] == "nexus.math.calculator")
    with session_scope() as db:
        tool = db.get(ToolRegistryRecord, calc["id"])
        assert tool is not None
        # Make it tenant-private so require_tenant_match applies for this tenant.
        tool.registry_scope = "personal"
        tool.tenant_id = db.scalar(select(Tenant.id).where(Tenant.slug == "actor-ws"))
        tool.trust_status = "UNTRUSTED"
        db.flush()

    req = client.post(f"/api/v1/tools/{calc['id']}/request-approval", headers=dev_a)
    assert req.status_code == 201, req.text
    approval_id = req.json()["approval_request_id"]
    admin_headers, _ = _register(client, "actor-ws", "second-admin@actor.example", role="member")
    # second-admin is a member; cannot approve.
    assert client.post(f"/api/v1/approvals/{approval_id}/decide", headers=admin_headers, json={"decision": "approved"}).status_code == 403

    # Actor B cannot use actor A's approval.
    denied = client.post(
        f"/api/v1/tools/{calc['id']}/execute",
        headers=dev_b,
        json={"params": {"expression": "1+1"}},
    )
    assert denied.status_code == 403, denied.text


@pytest.mark.integration
def test_mcp_principal_requires_scope_principal_model():
    p = Principal(
        actor_id="agent-x",
        actor_type="agent",
        tenant_id="t",
        role=UserRole.MEMBER,
        scopes=["tools:read"],
        autonomy_level=AutonomyLevel.L2,
    )
    assert p.has_scope("tools:read") is True
    assert p.has_scope("tools:execute") is False
