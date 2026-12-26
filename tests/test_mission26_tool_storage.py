"""Mission 26 — permanent tool storage, portable import/export, collections,
versions, backups, permissions, secrets and mocked GitHub synchronization."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.types import Principal, UserRole
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
from storage.database import session_scope
from storage.models import AuditEvent, McpConnection, ToolRegistryRecord

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password
VALID_SOURCE = 'def run(params: dict) -> dict:\n    return {"echo": params.get("value")}\n'


def _register(client: TestClient, tenant: str, email: str, role: str = "admin") -> tuple[dict[str, str], dict]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"tenant_slug": tenant, "email": email, "display_name": email, "password": PASSWORD, "role": role},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def _manifest(name: str = "echo_tool", version: str = "1.0.0", source: str | None = VALID_SOURCE, **extra) -> dict:
    manifest = {
        "namespace": "mission26",
        "name": name,
        "description": f"Mission 26 test tool {name}.",
        "category": "custom_ai_tools",
        "version": version,
        "source_type": "imported",
        "license_spdx": "MIT",
        "input_schema": {"type": "object", "properties": {"value": {"type": "string"}}},
        "output_schema": {"type": "object"},
        "tags": ["mission26"],
    }
    if source is not None:
        manifest["source_code"] = source
    manifest.update(extra)
    return manifest


def _import(client: TestClient, headers: dict[str, str], manifest: dict, *, apply: bool = True, resolutions: dict | None = None) -> dict:
    resp = client.post(
        "/api/v1/tool-center/import/json",
        headers=headers,
        json={"manifest": manifest, "apply": apply, "resolutions": resolutions or {}},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _export(client: TestClient, headers: dict[str, str], **body) -> httpx.Response:
    return client.post("/api/v1/tool-center/export", headers=headers, json={"format": "zip", **body})


def test_tool_import_persists_across_application_restart(isolated_env: Path):
    from api.app import create_app

    with TestClient(create_app()) as first:
        headers, _ = _register(first, "default", "restart-admin@default.example", "admin")
        imported = _import(first, headers, _manifest("persistent_echo"))
        assert imported["summary"]["counts"]["imported"] == 1
        tool_id = imported["items"][0]["tool_id"]
    with TestClient(create_app()) as second:
        login = second.post(
            "/api/v1/auth/login",
            json={"tenant_slug": "default", "email": "restart-admin@default.example", "password": PASSWORD},
        )
        assert login.status_code == 200, login.text
        headers2 = {"Authorization": f"Bearer {login.json()['access_token']}"}
        detail = second.get(f"/api/v1/tool-center/tools/{tool_id}", headers=headers2)
        assert detail.status_code == 200, detail.text
        data = detail.json()
        assert data["canonical_id"] == "mission26.persistent_echo"
        assert data["source"] == "imported"
        assert data["execution_status"] == "not_verified"
        assert data["trust_status"] == "UNTRUSTED"
        assert data["version"] == "1.0.0"


def test_zip_import_multiple_tools_and_reject_traversal_and_bad_manifest(client: TestClient):
    headers, _ = _register(client, "zip-tenant", "zip-admin@example.com", "admin")
    archive = _zip_bytes(
        {
            "repo-main/tools/manifests/a.json": json.dumps(_manifest("zip_a")).encode(),
            "repo-main/tools/manifests/b.json": json.dumps(_manifest("zip_b", version="2.0.0")).encode(),
        }
    )
    resp = client.post(
        "/api/v1/tool-center/import/zip",
        headers=headers,
        files={"file": ("tools.zip", archive, "application/zip")},
        data={"apply": "true"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["summary"]["counts"]["imported"] == 2
    listed = client.get("/api/v1/tool-center/tools?page_size=100", headers=headers).json()
    assert {"mission26.zip_a", "mission26.zip_b"} <= {item["canonical_id"] for item in listed["items"]}

    evil = _zip_bytes({"../evil.json": json.dumps(_manifest("evil")).encode()})
    bad = client.post(
        "/api/v1/tool-center/import/zip",
        headers=headers,
        files={"file": ("evil.zip", evil, "application/zip")},
        data={"apply": "true"},
    )
    assert bad.status_code >= 400, bad.text
    assert "traversal" in bad.text.lower() or "unsafe" in bad.text.lower()

    invalid = _manifest("bad_schema")
    invalid["input_schema"] = {"type": "not-a-real-type"}
    rejected = _import(client, headers, invalid)
    assert rejected["summary"]["counts"]["rejected"] == 1
    assert rejected["items"][0]["status"] == "rejected"


def test_duplicate_detection_and_new_version_preserves_history(client: TestClient):
    headers, _ = _register(client, "version-tenant", "versions-admin@example.com", "admin")
    first = _import(client, headers, _manifest("versioned", version="1.0.0"))
    tool_id = first["items"][0]["tool_id"]
    duplicate = _import(client, headers, _manifest("versioned", version="1.0.0"))
    assert duplicate["summary"]["counts"].get("duplicate") == 1
    assert duplicate["items"][0]["status"] == "duplicate"

    second = _import(client, headers, _manifest("versioned", version="2.0.0", source=VALID_SOURCE.replace("echo", "echo2")))
    assert second["summary"]["counts"].get("imported_version") == 1
    versions = client.get(f"/api/v1/tool-center/tools/{tool_id}/versions", headers=headers).json()
    assert versions["current_version"] == "2.0.0"
    assert {row["version"] for row in versions["versions"]} == {"1.0.0", "2.0.0"}
    old = next(row for row in versions["versions"] if row["version"] == "1.0.0")
    assert old["has_source"] is True and old["is_active"] is False
    detail = client.get(f"/api/v1/tool-center/tools/{tool_id}", headers=headers).json()
    assert detail["version_count"] == 2
    assert detail["execution_status"] == "not_verified"


def test_conflict_requires_explicit_resolution(client: TestClient):
    headers, _ = _register(client, "conflict-tenant", "conflict-admin@example.com", "admin")
    first = _import(client, headers, _manifest("conflicted", version="1.0.0"))
    tool_id = first["items"][0]["tool_id"]
    changed = _manifest("conflicted", version="1.0.0", source=VALID_SOURCE.replace("echo", "different"))
    before = client.get(f"/api/v1/tool-center/tools/{tool_id}", headers=headers).json()["integrity_hash"]
    preview = _import(client, headers, changed, apply=False)
    assert preview["items"][0]["status"] == "conflict"
    conflict = preview["items"][0]["conflict"]
    assert conflict["available_actions"]
    assert conflict["recommended_action"] == "replace_after_approval"
    unresolved = _import(client, headers, changed, apply=True)
    assert unresolved["items"][0]["status"] == "conflict_unresolved"
    after = client.get(f"/api/v1/tool-center/tools/{tool_id}", headers=headers).json()["integrity_hash"]
    assert before == after

    replaced = _import(
        client,
        headers,
        changed,
        apply=True,
        resolutions={"mission26.conflicted": {"action": "replace_after_approval"}},
    )
    assert replaced["items"][0]["status"] == "replaced"
    detail = client.get(f"/api/v1/tool-center/tools/{tool_id}", headers=headers).json()
    assert detail["integrity_hash"] != before
    assert detail["trust_status"] == "UNTRUSTED"  # replacement requires a new approval
    assert detail["version_count"] == 1


def test_export_single_and_roundtrip_package_integrity(client: TestClient):
    headers, _ = _register(client, "export-tenant", "export-admin@example.com", "admin")
    imported = _import(client, headers, _manifest("exportable"))
    tool_id = imported["items"][0]["tool_id"]
    exported = _export(client, headers, tool_ids=[tool_id])
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("application/zip")
    assert exported.headers["X-Nexus-Tool-Count"] == "1"
    sha = exported.headers["X-Nexus-Integrity-Sha256"]
    assert sha == __import__("hashlib").sha256(exported.content).hexdigest()
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        package = json.loads(archive.read("package.json"))
        assert package["format"] == "nexus-tool-package"
        assert package["tool_count"] == 1
        assert package["integrity"]["package_sha256"]

    other, _ = _register(client, "export-copy", "copy-admin@example.com", "admin")
    imported_copy = client.post(
        "/api/v1/tool-center/import/zip",
        headers=other,
        files={"file": ("export.zip", exported.content, "application/zip")},
        data={"apply": "true"},
    )
    assert imported_copy.status_code == 200, imported_copy.text
    assert imported_copy.json()["integrity_verified"] is True
    assert imported_copy.json()["summary"]["counts"]["imported"] == 1

    # JSON export is also portable and contains integrity metadata.
    json_export = client.post(
        "/api/v1/tool-center/export",
        headers=headers,
        json={"tool_ids": [tool_id], "format": "json"},
    )
    assert json_export.status_code == 200
    parsed = json.loads(json_export.content)
    assert parsed["format"] == "nexus-tool-package"
    assert parsed["tools"][0]["source_code"]


def test_tampered_package_is_rejected(client: TestClient):
    headers, _ = _register(client, "tamper-tenant", "tamper-admin@example.com", "admin")
    imported = _import(client, headers, _manifest("tamper_target"))
    exported = _export(client, headers, tool_ids=[imported["items"][0]["tool_id"]])
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    package = json.loads(files["package.json"])
    package["tool_count"] = 999
    files["package.json"] = json.dumps(package, sort_keys=True, separators=(",", ":")).encode()
    tampered = _zip_bytes(files)
    resp = client.post(
        "/api/v1/tool-center/import/zip",
        headers=headers,
        files={"file": ("tampered.zip", tampered, "application/zip")},
        data={"apply": "true"},
    )
    assert resp.status_code >= 400
    assert "integrity" in resp.text.lower()


def test_bulk_export_of_100_tools(client: TestClient):
    headers, _ = _register(client, "bulk-tenant", "bulk-admin@example.com", "admin")
    manifests = [_manifest(f"bulk_{index:03d}", source=None) for index in range(100)]
    imported = _import(client, headers, {"tools": manifests}, apply=True)
    # A plain bundle has no package integrity metadata; each manifest is still validated.
    assert imported["summary"]["counts"]["imported"] == 100
    exported = _export(client, headers, all_eligible=True)
    assert exported.status_code == 200, exported.text
    assert int(exported.headers["X-Nexus-Tool-Count"]) >= 100
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        package = json.loads(archive.read("package.json"))
        assert package["tool_count"] == 100


def test_version_rollback_preserves_newer_version(client: TestClient):
    headers, _ = _register(client, "rollback-tenant", "rollback-admin@example.com", "admin")
    first = _import(client, headers, _manifest("rollback_tool", version="1.0.0"))
    tool_id = first["items"][0]["tool_id"]
    _import(client, headers, _manifest("rollback_tool", version="2.0.0"))
    restored = client.post(
        f"/api/v1/tool-center/tools/{tool_id}/versions/1.0.0/restore",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    data = restored.json()
    assert data["version"] == "1.0.0"
    assert data["version_count"] == 2
    assert data["execution_status"] == "not_verified"
    assert any(row["version"] == "2.0.0" for row in data["versions"])
    comparison = client.get(
        f"/api/v1/tool-center/tools/{tool_id}/versions/compare?from_version=1.0.0&to_version=2.0.0",
        headers=headers,
    )
    assert comparison.status_code == 200
    assert comparison.json()["differences"]["integrity_changed"] is True


def test_collections_export_and_remove_does_not_delete_tool(client: TestClient):
    headers, _ = _register(client, "collection-tenant", "collection-admin@example.com", "admin")
    first = _import(client, headers, _manifest("in_collection"))
    second = _import(client, headers, _manifest("outside_collection"))
    first_id = first["items"][0]["tool_id"]
    second_id = second["items"][0]["tool_id"]
    created = client.post(
        "/api/v1/tool-center/collections",
        headers=headers,
        json={"name": "Mission 26 Selection", "description": "Selected tools"},
    )
    assert created.status_code == 201, created.text
    collection_id = created.json()["id"]
    added = client.post(
        f"/api/v1/tool-center/collections/{collection_id}/tools",
        headers=headers,
        json={"tool_ids": [first_id]},
    )
    assert added.status_code == 200
    assert added.json()["added"] == 1
    exported = _export(client, headers, collection_id=collection_id)
    assert exported.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        package = json.loads(archive.read("package.json"))
        assert package["tool_count"] == 1
        assert package["collection"]["name"] == "Mission 26 Selection"
    removed = client.delete(
        f"/api/v1/tool-center/collections/{collection_id}/tools/{first_id}", headers=headers
    )
    assert removed.status_code == 200
    assert removed.json()["tool_preserved"] is True
    assert client.get(f"/api/v1/tool-center/tools/{first_id}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/tool-center/tools/{second_id}", headers=headers).status_code == 200


def test_backup_restore_preview_and_confirmation(client: TestClient, isolated_env: Path):
    headers, _ = _register(client, "backup-tenant", "backup-admin@example.com", "admin")
    imported = _import(client, headers, _manifest("backup_target"))
    tool_id = imported["items"][0]["tool_id"]
    backup = client.post(
        "/api/v1/tool-center/backups",
        headers=headers,
        json={"backup_type": "registry", "name": "mission26 backup"},
    )
    assert backup.status_code == 201, backup.text
    backup_id = backup.json()["id"]
    with session_scope() as db:
        row = db.get(ToolRegistryRecord, tool_id)
        db.delete(row)
    preview = client.post(f"/api/v1/tool-center/backups/{backup_id}/restore/preview", headers=headers)
    assert preview.status_code == 200, preview.text
    assert preview.json()["summary"]["counts"].get("new") == 1
    refused = client.post(
        f"/api/v1/tool-center/backups/{backup_id}/restore",
        headers=headers,
        json={"confirm": "", "resolutions": {}},
    )
    assert refused.status_code == 422
    restored = client.post(
        f"/api/v1/tool-center/backups/{backup_id}/restore",
        headers=headers,
        json={"confirm": "RESTORE", "resolutions": {}},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["summary"]["counts"].get("restored_new") == 1
    assert client.get("/api/v1/tool-center/tools?page_size=100", headers=headers).status_code == 200


def test_tenant_isolation_and_permissions(client: TestClient):
    admin_a, _ = _register(client, "tenant-a", "admin-a@example.com", "admin")
    admin_b, _ = _register(client, "tenant-b", "admin-b@example.com", "admin")
    viewer, _ = _register(client, "tenant-a", "viewer-a@example.com", "viewer")
    developer, _ = _register(client, "tenant-a", "dev-a@example.com", "developer")
    imported = _import(client, admin_a, _manifest("private_tool"))
    tool_id = imported["items"][0]["tool_id"]

    assert client.get(f"/api/v1/tool-center/tools/{tool_id}", headers=admin_b).status_code in {403, 404}
    cross_export = _export(client, admin_b, tool_ids=[tool_id])
    assert cross_export.status_code in {403, 404}
    assert client.post("/api/v1/tool-center/import/json", headers=viewer, json={"manifest": _manifest("viewer_import"), "apply": True}).status_code == 403
    assert _export(client, viewer, tool_ids=[tool_id]).status_code == 403
    assert client.post(f"/api/v1/tool-center/tools/{tool_id}/approve", headers=developer, json={"note": "no"}).status_code == 403
    assert client.request("DELETE", f"/api/v1/tool-center/tools/{tool_id}", headers=viewer, json={"confirm": "DELETE"}).status_code == 403
    assert client.post(
        "/api/v1/tool-center/github/connections",
        headers=developer,
        json={"name": "dev-gh", "repository": "acme/tools"},
    ).status_code == 403
    denied_delete = client.request("DELETE", f"/api/v1/tool-center/tools/{tool_id}", headers=admin_a, json={"confirm": "WRONG"})
    assert denied_delete.status_code == 422
    deleted = client.request("DELETE", f"/api/v1/tool-center/tools/{tool_id}", headers=admin_a, json={"confirm": "DELETE"})
    assert deleted.status_code == 200
    assert deleted.json()["versions_preserved"] is True


def test_imported_code_cannot_execute_until_approved(client: TestClient):
    headers, _ = _register(client, "approval-tenant", "approval-admin@example.com", "admin")
    imported = _import(client, headers, _manifest("needs_approval"))
    tool_id = imported["items"][0]["tool_id"]
    detail = client.get(f"/api/v1/tool-center/tools/{tool_id}", headers=headers).json()
    assert detail["execution_status"] == "not_verified"
    executed = client.post(f"/api/v1/tools/{tool_id}/execute", headers=headers, json={"params": {"value": "x"}})
    assert executed.status_code == 403
    approved = client.post(f"/api/v1/tool-center/tools/{tool_id}/approve", headers=headers, json={"note": "reviewed"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["execution_status"] == "enabled"
    assert approved.json()["trust_status"] == "APPROVED"
    enabled = client.post(f"/api/v1/tool-center/tools/{tool_id}/enable-execution", headers=headers)
    assert enabled.status_code == 200
    assert enabled.json()["execution_status"] == "enabled"


def test_secret_exclusion_from_exports(client: TestClient):
    headers, _ = _register(client, "secret-tenant", "secret-admin@example.com", "admin")
    secret = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
    with session_scope() as db:
        from core.types import TrustStatus
        from registry.service import ToolRegistryService
        from storage.models import Tenant

        tenant = db.scalar(select(Tenant).where(Tenant.slug == "secret-tenant"))
        assert tenant is not None
        principal = Principal(actor_id="secret-test", actor_type="system", tenant_id=tenant.id, role=UserRole.ADMIN, scopes=["*"])
        tool = ToolRegistryService().register_tool(
            db,
            principal=principal,
            namespace="mission26",
            name="secret_tool",
            description="Tool with a secret source.",
            category="custom_ai_tools",
            source_code=f'def run(params: dict) -> dict:\n    token = "{secret}"\n    return {{"ok": True}}\n',
            trust_status=TrustStatus.UNTRUSTED,
        )
        tool_id = tool.id
    exported_json = client.post(
        "/api/v1/tool-center/export",
        headers=headers,
        json={"tool_ids": [tool_id], "format": "json"},
    )
    assert exported_json.status_code == 200, exported_json.text
    assert secret not in exported_json.text
    package = json.loads(exported_json.content)
    assert package["tools"][0]["source_code"] is None
    assert package["tools"][0]["source_excluded_reason"] == "secret_detected"
    exported_zip = _export(client, headers, tool_ids=[tool_id])
    with zipfile.ZipFile(io.BytesIO(exported_zip.content)) as archive:
        combined = b"".join(archive.read(name) for name in archive.namelist())
    assert secret.encode() not in combined


def test_audit_and_operation_history(client: TestClient):
    headers, _ = _register(client, "history-tenant", "history-admin@example.com", "admin")
    imported = _import(client, headers, _manifest("history_tool"))
    tool_id = imported["items"][0]["tool_id"]
    _export(client, headers, tool_ids=[tool_id])
    operations = client.get("/api/v1/tool-center/operations", headers=headers).json()["items"]
    assert any(op["operation_type"] == "import" and op["status"] == "completed" for op in operations)
    assert any(op["operation_type"] == "export" and op["status"] == "completed" for op in operations)
    audit = client.get("/api/v1/audit?limit=100", headers=headers)
    assert audit.status_code == 200
    actions = {event["action"] for event in audit.json()["items"]}
    assert "tool.import" in actions
    assert "tool.export" in actions
    with session_scope() as db:
        count = len(list(db.scalars(select(AuditEvent).where(AuditEvent.action == "tool.import"))))
        assert count >= 1


def test_mcp_upgrade_marks_missing_and_does_not_delete(isolated_env: Path):
    from engines.federation.engine import McpFederationEngine

    class FakeSession:
        server_info = SimpleNamespace(model_dump=lambda: {"name": "fake"})
        server_capabilities = SimpleNamespace(model_dump=lambda: {"tools": {}})

        def __init__(self, names: list[str]) -> None:
            self.names = names

        async def list_tools(self, params=None):
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name=name,
                        description=f"Fake MCP tool {name}",
                        inputSchema={"type": "object", "properties": {"x": {"type": "string"}}},
                    )
                    for name in self.names
                ],
                next_cursor=None,
            )

        async def list_resources(self):
            return SimpleNamespace(resources=[])

        async def list_prompts(self):
            return SimpleNamespace(prompts=[])

    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        principal = Principal(actor_id="mcp-test", actor_type="system", tenant_id=tenant.id, role=UserRole.ADMIN, scopes=["*"])
        conn = McpConnection(
            tenant_id=tenant.id,
            name="mission26-fake",
            transport="stdio",
            endpoint="fake",
            health_status="registered",
        )
        db.add(conn)
        db.flush()
        engine = McpFederationEngine()
        asyncio.run(engine._sync_capabilities(FakeSession(["alpha", "beta"]), db, principal=principal, conn=conn))
        rows = list(
            db.scalars(select(ToolRegistryRecord).where(ToolRegistryRecord.namespace == "mcp.mission26-fake"))
        )
        assert {row.name for row in rows} == {"alpha", "beta"}
        beta = next(row for row in rows if row.name == "beta")
        beta_id = beta.id
        result = asyncio.run(engine._sync_capabilities(FakeSession(["alpha"]), db, principal=principal, conn=conn))
        assert "beta" in result["missing_tools"]
        db.refresh(beta)
        assert beta.lifecycle_status == "missing"
        assert db.get(ToolRegistryRecord, beta_id) is not None
        asyncio.run(engine._sync_capabilities(FakeSession(["alpha", "beta"]), db, principal=principal, conn=conn))
        db.refresh(beta)
        assert beta.lifecycle_status == "active"


# ---------------------------- mocked GitHub tests ----------------------------

def _repo_archive(manifests: list[dict]) -> bytes:
    files = {
        f"repo-main/tools/manifests/{manifest['name']}.json": json.dumps(manifest).encode()
        for manifest in manifests
    }
    return _zip_bytes(files)


def _github_handler(state: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        state.setdefault("requests", []).append({"method": method, "path": path, "body": request.content.decode("utf-8", "ignore")})
        if method == "GET" and path == "/repos/acme/tools":
            return httpx.Response(
                200,
                json={
                    "full_name": "acme/tools",
                    "default_branch": "main",
                    "private": False,
                    "html_url": "https://github.com/acme/tools",
                    "permissions": {"push": True, "pull": True},
                },
            )
        if method == "GET" and path.endswith("/branches"):
            return httpx.Response(200, json=[{"name": "main"}, {"name": "feature"}])
        if method == "GET" and path.endswith("/releases"):
            return httpx.Response(200, json=[{"tag_name": "v1.0.0", "name": "v1", "zipball_url": "x"}])
        if method == "GET" and "/zipball/" in path:
            return httpx.Response(200, content=state["archive"])
        if method == "GET" and "/git/ref/heads/" in path:
            return httpx.Response(200, json={"object": {"sha": state["head_sha"]}})
        if method == "GET" and "/git/commits/" in path:
            return httpx.Response(200, json={"sha": state["head_sha"], "tree": {"sha": "base-tree"}})
        if method == "POST" and path.endswith("/git/blobs"):
            body = json.loads(request.content)
            state.setdefault("blobs", []).append(base64.b64decode(body["content"]))
            return httpx.Response(201, json={"sha": __import__("hashlib").sha256(request.content).hexdigest()})
        if method == "POST" and path.endswith("/git/trees"):
            state["tree_body"] = json.loads(request.content)
            return httpx.Response(201, json={"sha": "new-tree"})
        if method == "POST" and path.endswith("/git/commits"):
            state["commit_body"] = json.loads(request.content)
            return httpx.Response(201, json={"sha": "new-commit"})
        if method == "POST" and path.endswith("/git/refs"):
            state["created_ref"] = json.loads(request.content)
            return httpx.Response(201, json={"ref": state["created_ref"]["ref"]})
        if method == "PATCH" and "/git/refs/heads/" in path:
            if state.get("fail_ref"):
                state["fail_ref"] = False
                return httpx.Response(409, json={"message": "non-fast-forward"})
            state["ref_patch"] = json.loads(request.content)
            state["head_sha"] = "new-commit"
            return httpx.Response(200, json={"object": {"sha": "new-commit"}})
        if method == "POST" and path.endswith("/pulls"):
            return httpx.Response(201, json={"number": 7, "html_url": "https://github.com/acme/tools/pull/7", "state": "open"})
        return httpx.Response(404, json={"message": f"unhandled {method} {path}"})

    return handler


def _setup_github(client: TestClient, headers: dict[str, str], archive: bytes | None = None, fail_ref: bool = False) -> tuple[str, dict]:
    import api.tool_center as tool_center

    state = {"head_sha": "head-1", "archive": archive or _repo_archive([_manifest("github_tool")]), "fail_ref": fail_ref}
    tool_center.tool_engine._github_transport = httpx.MockTransport(_github_handler(state))
    created = client.post(
        "/api/v1/tool-center/github/connections",
        headers=headers,
        json={"name": "acme-tools", "repository": "acme/tools", "branch": "main", "storage_dir": "tools"},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"], state


def test_github_repository_import_and_compare_mocked(client: TestClient):
    headers, _ = _register(client, "github-import-tenant", "gh-import@example.com", "admin")
    connection_id, _state = _setup_github(client, headers, archive=_repo_archive([_manifest("github_tool")]))
    preview = client.post(
        f"/api/v1/tool-center/github/connections/{connection_id}/import",
        headers=headers,
        json={"ref": "main", "apply": False},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["summary"]["counts"].get("new") == 1
    applied = client.post(
        f"/api/v1/tool-center/github/connections/{connection_id}/import",
        headers=headers,
        json={"ref": "main", "apply": True},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["summary"]["counts"].get("imported") == 1
    tool = client.get("/api/v1/tool-center/tools?page_size=100", headers=headers).json()["items"]
    assert any(item["canonical_id"] == "mission26.github_tool" for item in tool)
    compare = client.post(
        f"/api/v1/tool-center/github/connections/{connection_id}/compare",
        headers=headers,
        json={"ref": "main"},
    )
    assert compare.status_code == 200, compare.text
    assert compare.json()["counts"]["same"] >= 1


def test_github_push_uses_no_force_and_limit_paths_mocked(client: TestClient):
    headers, _ = _register(client, "github-push-tenant", "gh-push@example.com", "admin")
    imported = _import(client, headers, _manifest("push_tool"))
    connection_id, state = _setup_github(client, headers)
    pushed = client.post(
        f"/api/v1/tool-center/github/connections/{connection_id}/push",
        headers=headers,
        json={"tool_ids": [imported["items"][0]["tool_id"]], "include_source": True},
    )
    assert pushed.status_code == 200, pushed.text
    result = pushed.json()
    assert result["force"] is False
    assert result["commit_sha"] == "new-commit"
    assert state["ref_patch"]["force"] is False
    paths = [entry["path"] for entry in state["tree_body"]["tree"]]
    assert paths and all(path.startswith("tools/") for path in paths)
    assert any(path == "tools/registry.json" for path in paths)
    assert state["tree_body"]["base_tree"] == "base-tree"
    assert state["commit_body"]["parents"] == ["head-1"]
    joined = b"".join(state["blobs"]).decode("utf-8", "ignore")
    assert "mission26.push_tool" in joined


def test_github_interrupted_push_can_retry_without_force(client: TestClient):
    headers, _ = _register(client, "github-retry-tenant", "gh-retry@example.com", "admin")
    imported = _import(client, headers, _manifest("retry_tool"))
    connection_id, _state = _setup_github(client, headers, fail_ref=True)
    first = client.post(
        f"/api/v1/tool-center/github/connections/{connection_id}/push",
        headers=headers,
        json={"tool_ids": [imported["items"][0]["tool_id"]]},
    )
    assert first.status_code >= 400
    operations = client.get("/api/v1/tool-center/operations", headers=headers).json()["items"]
    failed = [op for op in operations if op["operation_type"] == "github_push" and op["status"] == "failed"]
    assert failed
    retry = client.post(
        f"/api/v1/tool-center/github/connections/{connection_id}/push",
        headers=headers,
        json={"tool_ids": [imported["items"][0]["tool_id"]]},
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["force"] is False
    operations = client.get("/api/v1/tool-center/operations", headers=headers).json()["items"]
    assert any(op["operation_type"] == "github_push" and op["status"] == "completed" for op in operations)


def test_storage_manager_execution_monitor_and_collection_system_filters(client: TestClient):
    headers, _ = _register(client, "storage-tenant", "storage-admin@example.com", "admin")
    imported = _import(client, headers, _manifest("storage_tool"))
    summary = client.get("/api/v1/tool-center/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["tools"] >= 1
    assert "artifact_storage" in summary.json()["storage"]
    executions = client.get("/api/v1/tool-center/executions", headers=headers)
    assert executions.status_code == 200
    assert executions.json()["items"] == []
    collections = client.get("/api/v1/tool-center/collections", headers=headers).json()["items"]
    names = {item["name"] for item in collections}
    assert {"All Tools", "MCP Tools", "Native Tools", "Archived Tools", "Verified Tools"} <= names
    assert any(item["is_system"] and item["tool_count"] >= 1 for item in collections)
    tool_still = client.get(f"/api/v1/tool-center/tools/{imported['items'][0]['tool_id']}", headers=headers)
    assert tool_still.status_code == 200
