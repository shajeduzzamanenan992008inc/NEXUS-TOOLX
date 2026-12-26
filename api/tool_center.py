"""Authenticated Tool Center API: permanent library, import/export, versions,
collections, backups, GitHub sync, operations, security review and storage."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy.orm import Session

from api.deps import get_current_principal
from api.schemas import (
    BackupCreateRequest,
    BackupRestoreRequest,
    CollectionCreateRequest,
    CollectionRenameRequest,
    CollectionToolsRequest,
    ConfirmRequest,
    GitHubBranchRequest,
    GitHubCompareRequest,
    GitHubConnectionCreateRequest,
    GitHubPullRequest,
    GitHubPushRequest,
    ToolActionRequest,
    ToolCenterExportRequest,
    ToolCenterImportRequest,
)
from core.config import get_settings
from core.errors import SecurityViolationError, ValidationFailureError
from core.types import Principal
from engines.tool_storage.engine import UniversalToolStorageEngine
from storage.database import get_db

router = APIRouter(prefix="/tool-center", tags=["tool-center"])

# One shared engine keeps mock GitHub transports injectable in isolated tests.
tool_engine = UniversalToolStorageEngine()


def get_tool_engine() -> UniversalToolStorageEngine:
    return tool_engine


@router.get("/summary")
def tool_center_summary(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.summary(db, principal)


@router.get("/tools")
def tool_center_tools(
    q: str = "",
    source: str | None = None,
    lifecycle: str | None = None,
    trust_status: str | None = None,
    collection_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.list_tools(
        db,
        principal,
        q=q,
        source=source,
        lifecycle=lifecycle,
        trust_status=trust_status,
        collection_id=collection_id,
        page=page,
        page_size=page_size,
    )


@router.get("/tools/{tool_id}")
def tool_center_tool_detail(tool_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    tool = tool_engine._tool(db, principal, tool_id)
    return tool_engine.serialize_tool(db, tool, detail=True)


@router.get("/tools/{tool_id}/security")
def tool_center_security(tool_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.security_review(db, principal, tool_id)


@router.get("/tools/{tool_id}/versions")
def tool_center_versions(tool_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.list_versions(db, principal, tool_id)


@router.get("/tools/{tool_id}/versions/compare")
def tool_center_compare_versions(
    tool_id: str,
    from_version: str = Query(...),
    to_version: str = Query(...),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.compare_versions(db, principal, tool_id, from_version, to_version)


@router.post("/tools/{tool_id}/versions/{version}/restore")
def tool_center_restore_version(
    tool_id: str,
    version: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.restore_version(db, principal, tool_id, version)


@router.post("/tools/{tool_id}/approve")
def tool_center_approve(
    tool_id: str,
    body: ToolActionRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.approve_tool(db, principal, tool_id, note=body.note)


@router.post("/tools/{tool_id}/enable-execution")
def tool_center_enable_execution(tool_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.enable_execution(db, principal, tool_id)


@router.post("/tools/{tool_id}/deprecate")
def tool_center_deprecate(
    tool_id: str,
    body: ToolActionRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.deprecate_tool(db, principal, tool_id, reason=body.reason)


@router.post("/tools/{tool_id}/archive")
def tool_center_archive(
    tool_id: str,
    body: ToolActionRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.archive_tool(db, principal, tool_id, reason=body.reason)


@router.delete("/tools/{tool_id}")
def tool_center_delete(
    tool_id: str,
    body: ConfirmRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.delete_tool(db, principal, tool_id, confirm=body.confirm)


@router.post("/import/json")
def tool_center_import_json(
    body: ToolCenterImportRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if len(json.dumps(body.manifest, default=str)) > get_settings().tool_max_upload_bytes:
        raise ValidationFailureError("JSON import exceeds the configured maximum size.")
    return tool_engine.import_payload(
        db,
        principal,
        manifest=body.manifest,
        filename="manifest.json",
        source="json",
        apply=body.apply,
        resolutions=body.resolutions,
        collection_id=body.collection_id,
    )


@router.post("/import/zip")
async def tool_center_import_zip(
    file: UploadFile = File(...),
    apply: bool = Form(False),
    resolutions: str = Form("{}"),
    collection_id: str = Form(""),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limit = get_settings().tool_max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise SecurityViolationError("Uploaded archive exceeds the configured maximum size.")
    try:
        resolution_map = json.loads(resolutions or "{}")
    except json.JSONDecodeError as exc:
        raise ValidationFailureError("resolutions must be valid JSON.") from exc
    if not isinstance(resolution_map, dict):
        raise ValidationFailureError("resolutions must be a JSON object keyed by canonical tool ID.")
    return tool_engine.import_payload(
        db,
        principal,
        data=data,
        filename=file.filename or "tools.zip",
        source="zip",
        apply=apply,
        resolutions=resolution_map,
        collection_id=collection_id or None,
    )


@router.post("/import/mcp/{connection_id}")
async def tool_center_import_mcp(
    connection_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return await tool_engine.import_from_mcp(db, principal, connection_id)


@router.post("/export")
def tool_center_export(
    body: ToolCenterExportRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    result = tool_engine.export_tools(
        db,
        principal,
        tool_ids=body.tool_ids,
        collection_id=body.collection_id,
        all_eligible=body.all_eligible,
        version=body.version,
        export_format=body.format,
        include_source=body.include_source,
    )
    media_type = "application/zip" if result["format"] == "zip" else "application/json"
    return Response(
        content=result["data"],
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result["filename"]}"',
            "X-Nexus-Integrity-Sha256": result["sha256"],
            "X-Nexus-Tool-Count": str(result["tool_count"]),
            "X-Nexus-Operation-Id": result["operation_id"],
            "Access-Control-Expose-Headers": "X-Nexus-Integrity-Sha256, X-Nexus-Tool-Count, X-Nexus-Operation-Id, Content-Disposition",
        },
    )


@router.get("/collections")
def tool_center_collections(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": tool_engine.list_collections(db, principal)}


@router.post("/collections", status_code=201)
def tool_center_create_collection(
    body: CollectionCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.create_collection(db, principal, name=body.name, description=body.description)


@router.patch("/collections/{collection_id}")
def tool_center_rename_collection(
    collection_id: str,
    body: CollectionRenameRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.rename_collection(
        db, principal, collection_id, name=body.name, description=body.description
    )


@router.delete("/collections/{collection_id}")
def tool_center_delete_collection(
    collection_id: str,
    body: ConfirmRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tool_engine.delete_collection(db, principal, collection_id, confirm=body.confirm)
    return {"id": collection_id, "deleted": True, "tools_preserved": True}


@router.post("/collections/{collection_id}/tools")
def tool_center_add_collection_tools(
    collection_id: str,
    body: CollectionToolsRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.add_to_collection(db, principal, collection_id, body.tool_ids)


@router.delete("/collections/{collection_id}/tools/{tool_id}")
def tool_center_remove_collection_tool(
    collection_id: str,
    tool_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.remove_from_collection(db, principal, collection_id, tool_id)


@router.get("/backups")
def tool_center_backups(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": tool_engine.list_backups(db, principal)}


@router.post("/backups", status_code=201)
def tool_center_create_backup(
    body: BackupCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.create_backup(
        db,
        principal,
        backup_type=body.backup_type,
        collection_id=body.collection_id,
        tool_id=body.tool_id,
        version=body.version,
        name=body.name,
    )


@router.post("/backups/{backup_id}/restore/preview")
def tool_center_restore_preview(backup_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.restore_backup(db, principal, backup_id, preview=True)


@router.post("/backups/{backup_id}/restore")
def tool_center_restore_backup(
    backup_id: str,
    body: BackupRestoreRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.restore_backup(
        db,
        principal,
        backup_id,
        preview=False,
        resolutions=body.resolutions,
        confirm=body.confirm,
    )


@router.get("/github/connections")
def tool_center_github_connections(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": tool_engine.list_github_connections(db, principal)}


@router.post("/github/connections", status_code=201)
def tool_center_create_github_connection(
    body: GitHubConnectionCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.create_github_connection(
        db,
        principal,
        name=body.name,
        repository=body.repository,
        branch=body.branch,
        storage_dir=body.storage_dir,
        token=body.token,
    )


@router.post("/github/connections/{connection_id}/validate")
def tool_center_validate_github(connection_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.validate_github_connection(db, principal, connection_id)


@router.get("/github/connections/{connection_id}/branches")
def tool_center_github_branches(connection_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": tool_engine.list_github_branches(db, principal, connection_id)}


@router.get("/github/connections/{connection_id}/releases")
def tool_center_github_releases(connection_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": tool_engine.list_github_releases(db, principal, connection_id)}


@router.post("/github/connections/{connection_id}/branches")
def tool_center_github_create_branch(
    connection_id: str,
    body: GitHubBranchRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.create_github_branch(
        db, principal, connection_id, name=body.name, from_branch=body.from_branch
    )


@router.post("/github/connections/{connection_id}/compare")
def tool_center_github_compare(
    connection_id: str,
    body: GitHubCompareRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.compare_with_github(
        db,
        principal,
        connection_id,
        ref=body.ref,
        tool_ids=body.tool_ids,
        collection_id=body.collection_id,
    )


@router.post("/github/connections/{connection_id}/push")
def tool_center_github_push(
    connection_id: str,
    body: GitHubPushRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.push_to_github(
        db,
        principal,
        connection_id,
        tool_ids=body.tool_ids,
        collection_id=body.collection_id,
        all_eligible=body.all_eligible,
        include_source=body.include_source,
        branch=body.branch,
        new_branch=body.new_branch,
        create_pr=body.create_pr,
        commit_message=body.commit_message,
    )


@router.post("/github/connections/{connection_id}/pull")
def tool_center_github_pull(
    connection_id: str,
    body: GitHubPullRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.pull_from_github(
        db,
        principal,
        connection_id,
        ref=body.ref,
        apply=body.apply,
        resolutions=body.resolutions,
        collection_id=body.collection_id,
    )


@router.post("/github/connections/{connection_id}/import")
def tool_center_github_import(
    connection_id: str,
    body: GitHubPullRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.pull_from_github(
        db,
        principal,
        connection_id,
        ref=body.ref,
        apply=body.apply,
        resolutions=body.resolutions,
        collection_id=body.collection_id,
    )


@router.get("/operations")
def tool_center_operations(
    limit: int = Query(100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"items": tool_engine.list_operations(db, principal, limit=limit)}


@router.get("/operations/{operation_id}")
def tool_center_operation(operation_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.get_operation(db, principal, operation_id)


@router.post("/operations/{operation_id}/cancel")
def tool_center_cancel_operation(operation_id: str, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.cancel_operation(db, principal, operation_id)


@router.post("/operations/recover-stale")
def tool_center_recover_operations(
    older_than_minutes: int = Query(30, ge=1, le=10080),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return tool_engine.recover_stale_operations(db, principal, older_than_minutes=older_than_minutes)


@router.get("/storage")
def tool_center_storage(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_engine.storage_usage(db, principal)


@router.get("/executions")
def tool_center_executions(
    limit: int = Query(100, ge=1, le=500),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"items": tool_engine.list_executions(db, principal, limit=limit)}
