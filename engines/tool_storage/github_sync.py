"""GitHub connection management, comparison, pull/import, branch and push flows.

Mocked GitHub tests use the injected transport. Real network calls are only made
when a connection is validated or synchronized; no result is fabricated.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError, SecurityViolationError, ValidationFailureError
from core.types import Principal, utc_now
from engines.tool_storage.common import (
    canonical_json_bytes,
    contains_secret,
    manifest_hash,
    safe_rel_path,
    sha256_bytes,
    tool_slug,
    validate_manifest,
)
from engines.tool_storage.github import REPO_RE, GitHubClient
from execution.permissions.audit import record_audit
from execution.permissions.credentials import decrypt_secret, encrypt_secret
from execution.permissions.rbac import require_scope, require_tenant_match
from storage.models import GitHubConnection, ToolRegistryRecord, ToolVersion

BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,160}$")


class GitHubSyncMixin:
    def _github_connection(self, db: Session, principal: Principal, connection_id: str) -> GitHubConnection:
        connection = db.get(GitHubConnection, connection_id)
        if connection is None:
            raise NotFoundError(f"GitHub connection '{connection_id}' not found.")
        require_tenant_match(principal, connection.tenant_id)
        if not connection.is_enabled:
            raise SecurityViolationError("GitHub connection is disabled.")
        return connection

    def _github_client(self, connection: GitHubConnection) -> GitHubClient:
        token = decrypt_secret(connection.credential_ref or "") if connection.credential_ref else ""
        if not token:
            token = get_settings().github_token
        return GitHubClient(
            token=token,
            api_base_url=get_settings().github_api_base_url,
            transport=self._github_transport,
        )

    @staticmethod
    def serialize_connection(connection: GitHubConnection) -> dict[str, Any]:
        return {
            "id": connection.id,
            "name": connection.name,
            "repository": connection.repository,
            "branch": connection.branch,
            "storage_dir": connection.storage_dir,
            "has_token": bool(connection.credential_ref),
            "is_enabled": connection.is_enabled,
            "last_sync_at": connection.last_sync_at.isoformat() if connection.last_sync_at else None,
            "metadata": connection.metadata_json or {},
        }

    def create_github_connection(
        self,
        db: Session,
        principal: Principal,
        *,
        name: str,
        repository: str,
        branch: str = "main",
        storage_dir: str = "tools",
        token: str = "",
    ) -> dict[str, Any]:
        require_scope(principal, "github:connect")
        name = name.strip()
        repository = repository.strip()
        if len(name) < 2:
            raise ValidationFailureError("Connection name must have at least 2 characters.")
        if not REPO_RE.fullmatch(repository):
            raise ValidationFailureError("repository must use the owner/repository format.")
        if not BRANCH_RE.fullmatch(branch) or ".." in branch:
            raise ValidationFailureError("branch name is invalid.")
        try:
            storage_dir = safe_rel_path(storage_dir or "tools").rstrip("/")
        except ValueError as exc:
            raise ValidationFailureError(f"Invalid storage_dir: {exc}") from exc
        if not storage_dir:
            raise ValidationFailureError("storage_dir must not be empty.")
        exists = db.scalar(
            select(GitHubConnection).where(
                GitHubConnection.tenant_id == principal.tenant_id, GitHubConnection.name == name
            )
        )
        if exists is not None:
            raise ConflictError(f"GitHub connection '{name}' already exists.")
        client = GitHubClient(
            token=token or get_settings().github_token,
            api_base_url=get_settings().github_api_base_url,
            transport=self._github_transport,
        )
        try:
            repo = client.validate_repository(repository)
        finally:
            client.close()
        branch = branch or repo.get("default_branch") or "main"
        connection = GitHubConnection(
            tenant_id=principal.tenant_id,
            name=name[:160],
            repository=repo.get("repository", repository),
            branch=branch,
            storage_dir=storage_dir,
            credential_ref=encrypt_secret(token) if token else None,
            is_enabled=True,
            metadata_json={
                "default_branch": repo.get("default_branch"),
                "private": repo.get("private"),
                "html_url": repo.get("html_url"),
                "can_push": repo.get("can_push"),
                "validated_at": utc_now().isoformat(),
            },
        )
        db.add(connection)
        db.flush()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="github.connect",
            resource_type="github_connection",
            resource_id=connection.id,
            details={
                "repository": connection.repository,
                "branch": connection.branch,
                "storage_dir": connection.storage_dir,
                "token_provided": bool(token),
            },
        )
        return self.serialize_connection(connection)

    def list_github_connections(self, db: Session, principal: Principal) -> list[dict[str, Any]]:
        require_scope(principal, "github:read")
        rows = db.scalars(
            select(GitHubConnection)
            .where(GitHubConnection.tenant_id == principal.tenant_id)
            .order_by(GitHubConnection.name)
        )
        return [self.serialize_connection(row) for row in rows]

    def validate_github_connection(self, db: Session, principal: Principal, connection_id: str) -> dict[str, Any]:
        require_scope(principal, "github:read")
        connection = self._github_connection(db, principal, connection_id)
        client = self._github_client(connection)
        try:
            repo = client.validate_repository(connection.repository)
        finally:
            client.close()
        connection.metadata_json = {
            **(connection.metadata_json or {}),
            "default_branch": repo.get("default_branch"),
            "private": repo.get("private"),
            "html_url": repo.get("html_url"),
            "can_push": repo.get("can_push"),
            "validated_at": utc_now().isoformat(),
        }
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="github.validate",
            resource_type="github_connection",
            resource_id=connection.id,
            details={"can_push": repo.get("can_push")},
        )
        db.flush()
        return repo

    def list_github_branches(self, db: Session, principal: Principal, connection_id: str) -> list[str]:
        require_scope(principal, "github:read")
        connection = self._github_connection(db, principal, connection_id)
        client = self._github_client(connection)
        try:
            return client.list_branches(connection.repository)
        finally:
            client.close()

    def list_github_releases(self, db: Session, principal: Principal, connection_id: str) -> list[dict[str, Any]]:
        require_scope(principal, "github:read")
        connection = self._github_connection(db, principal, connection_id)
        client = self._github_client(connection)
        try:
            return client.list_releases(connection.repository)
        finally:
            client.close()

    def create_github_branch(self, db: Session, principal: Principal, connection_id: str, *, name: str, from_branch: str = "") -> dict[str, Any]:
        require_scope(principal, "github:push")
        connection = self._github_connection(db, principal, connection_id)
        if not BRANCH_RE.fullmatch(name) or ".." in name:
            raise ValidationFailureError("New branch name is invalid.")
        base = from_branch or connection.branch
        client = self._github_client(connection)
        try:
            if name in client.list_branches(connection.repository):
                raise ConflictError(f"GitHub branch '{name}' already exists.")
            ref = client.get_ref(connection.repository, base) if base else None
            if ref is None:
                raise ValidationFailureError("Base branch is required.")
            head_sha = str((ref.get("object") or {}).get("sha") or "")
            client.create_ref(connection.repository, name, head_sha)
        finally:
            client.close()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="github.branch_create",
            resource_type="github_connection",
            resource_id=connection.id,
            details={"branch": name, "from_branch": base},
        )
        return {"repository": connection.repository, "branch": name, "from_branch": base}

    def _repo_files(
        self,
        db: Session,
        principal: Principal,
        tools: list[ToolRegistryRecord],
        *,
        storage_dir: str,
        include_source: bool,
    ) -> dict[str, bytes]:
        prefix = storage_dir.rstrip("/")
        files: dict[str, bytes] = {}
        registry_entries: list[dict[str, Any]] = []
        for tool in tools:
            current = self._active_version(db, tool)
            if current is None:
                continue
            manifest, _asset, excluded = self._manifest_for_version(
                tool, current, include_source=include_source, source_path=None
            )
            manifest["source_excluded_reason"] = excluded
            slug = tool_slug(tool.canonical_id or f"{tool.namespace}.{tool.name}")
            manifest_path = f"{prefix}/manifests/{slug}.json"
            schema_path = f"{prefix}/schemas/{slug}.json"
            manifest_bytes = canonical_json_bytes(manifest)
            files[manifest_path] = manifest_bytes
            files[schema_path] = canonical_json_bytes(
                {
                    "canonical_id": manifest["canonical_id"],
                    "version": manifest["version"],
                    "input_schema": manifest["input_schema"],
                    "output_schema": manifest["output_schema"],
                }
            )
            registry_entries.append(
                {
                    "canonical_id": manifest["canonical_id"],
                    "namespace": manifest["namespace"],
                    "name": manifest["name"],
                    "version": manifest["version"],
                    "source_type": manifest["source_type"],
                    "source_repository": manifest["source_repository"],
                    "license_spdx": manifest["license_spdx"],
                    "trust_status": tool.trust_status,
                    "lifecycle_status": tool.lifecycle_status,
                    "manifest_path": manifest_path,
                    "sha256": sha256_bytes(manifest_bytes),
                    "source_included": bool(manifest.get("source_included")),
                    "source_excluded_reason": excluded,
                }
            )
        collections = []
        for collection in self.list_collections(db, principal):
            if collection["is_system"]:
                continue
            collections.append(
                {
                    "name": collection["name"],
                    "description": collection["description"],
                    "tools": sorted(
                        tool.canonical_id or f"{tool.namespace}.{tool.name}"
                        for tool in self._collection_tools(db, self._collection(db, principal, collection["id"]))
                    ),
                }
            )
        for collection in collections:
            slug = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in collection["name"]).strip("-") or "collection"
            files[f"{prefix}/collections/{slug}.json"] = canonical_json_bytes(collection)
        registry = {
            "format": "nexus-tool-registry",
            "format_version": "1.0",
            "generated_by": "NEXUS TOOLX",
            "tools": sorted(registry_entries, key=lambda item: item["canonical_id"]),
            "collections": sorted(collections, key=lambda item: item["name"]),
        }
        registry_bytes = canonical_json_bytes(registry)
        files[f"{prefix}/registry.json"] = registry_bytes
        files[f"{prefix}/reports/tool-sync/latest.json"] = canonical_json_bytes(
            {
                "format": "nexus-tool-sync-report",
                "tool_count": len(registry_entries),
                "registry_sha256": sha256_bytes(registry_bytes),
                "generated_from": max(
                    (tool.updated_at.isoformat() for tool in tools if tool.updated_at), default=None
                ),
                "no_force_push": True,
                "storage_dir": prefix,
            }
        )
        for path, content in files.items():
            safe_rel_path(path)
            if not path.startswith(prefix + "/"):
                raise SecurityViolationError("Refusing to write outside the configured GitHub storage directory.")
            if contains_secret(content.decode("utf-8", errors="ignore")):
                raise SecurityViolationError(f"Secret detected in generated repository file {path}; push aborted.")
        return files

    def compare_with_github(
        self,
        db: Session,
        principal: Principal,
        connection_id: str,
        *,
        ref: str = "",
        tool_ids: list[str] | None = None,
        collection_id: str | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "github:read")
        connection = self._github_connection(db, principal, connection_id)
        client = self._github_client(connection)
        try:
            archive = client.download_archive(
                connection.repository, ref or connection.branch, max_bytes=get_settings().tool_max_uncompressed_bytes
            )
        finally:
            client.close()
        remote = self._parse_package(archive, filename="github-archive.zip")
        remote_map: dict[str, dict[str, Any]] = {}
        remote_conflicts: list[str] = []
        for raw in remote["tools"]:
            validation = validate_manifest(raw)
            if not validation["ok"]:
                continue
            manifest = validation["manifest"]
            if not manifest.get("source_repository"):
                manifest["source_repository"] = connection.repository
            canonical = manifest["canonical_id"]
            if canonical in remote_map:
                remote_conflicts.append(canonical)
            remote_map[canonical] = manifest
        local_tools, _collection = self._select_tools(
            db,
            principal,
            tool_ids=tool_ids,
            collection_id=collection_id,
            all_eligible=not bool(tool_ids or collection_id),
            include_revoked=True,
        )
        local_map: dict[str, tuple[ToolRegistryRecord, ToolVersion]] = {}
        for tool in local_tools:
            current = self._active_version(db, tool)
            if current is not None:
                local_map[tool.canonical_id or f"{tool.namespace}.{tool.name}"] = (tool, current)
        changes: list[dict[str, Any]] = []
        counts = {"same": 0, "changed": 0, "local_only": 0, "remote_only": 0, "conflict": 0}
        for canonical in sorted(set(local_map) | set(remote_map)):
            local = local_map.get(canonical)
            incoming = remote_map.get(canonical)
            if local and not incoming:
                status = "local_only"
            elif incoming and not local:
                status = "remote_only"
            else:
                assert local is not None and incoming is not None
                local_hash = self._fingerprint(local[0], local[1])
                remote_hash = manifest_hash(incoming)
                status = "same" if local_hash == remote_hash else "changed"
                if local[1].version == incoming["version"] and status == "changed":
                    status = "conflict"
            counts[status] += 1
            changes.append(
                {
                    "canonical_id": canonical,
                    "status": status,
                    "local_version": local[1].version if local else None,
                    "remote_version": incoming["version"] if incoming else None,
                    "recommended_action": (
                        "pull_remote" if status == "remote_only" else "review_and_pull" if status in {"changed", "conflict"} else "push_local" if status == "local_only" else "none"
                    ),
                }
            )
        op = self._start_operation(
            db,
            principal,
            "github_compare",
            "github",
            f"Compare local tools with {connection.repository}@{ref or connection.branch}.",
            total=len(changes),
            details={"connection_id": connection.id, "repository": connection.repository, "ref": ref or connection.branch},
        )
        result = {"counts": counts, "changes": changes, "remote_duplicate_canonical_ids": remote_conflicts}
        self._finish(db, op, status="completed", result=result)
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="github.compare",
            resource_type="github_connection",
            resource_id=connection.id,
            details={"counts": counts, "operation_id": op.id},
        )
        return {**result, "operation_id": op.id, "repository": connection.repository, "ref": ref or connection.branch}

    def pull_from_github(
        self,
        db: Session,
        principal: Principal,
        connection_id: str,
        *,
        ref: str = "",
        apply: bool = False,
        resolutions: dict[str, Any] | None = None,
        collection_id: str | None = None,
    ) -> dict[str, Any]:
        require_scope(principal, "github:pull")
        connection = self._github_connection(db, principal, connection_id)
        client = self._github_client(connection)
        try:
            archive = client.download_archive(
                connection.repository, ref or connection.branch, max_bytes=get_settings().tool_max_uncompressed_bytes
            )
        finally:
            client.close()
        result = self.import_payload(
            db,
            principal,
            data=archive,
            filename=f"github-{connection.repository.replace('/', '-')}-{ref or connection.branch}.zip",
            source="github",
            apply=apply,
            resolutions=resolutions or {},
            collection_id=collection_id,
            source_repository=connection.repository,
            operation_type="github_pull" if apply else "github_pull_preview",
        )
        connection.last_sync_at = utc_now()
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="github.pull",
            resource_type="github_connection",
            resource_id=connection.id,
            details={
                "repository": connection.repository,
                "ref": ref or connection.branch,
                "apply": apply,
                "summary": result.get("summary"),
                "operation_id": result.get("operation_id"),
            },
        )
        return {**result, "repository": connection.repository, "ref": ref or connection.branch}

    def push_to_github(
        self,
        db: Session,
        principal: Principal,
        connection_id: str,
        *,
        tool_ids: list[str] | None = None,
        collection_id: str | None = None,
        all_eligible: bool = False,
        include_source: bool = True,
        branch: str = "",
        new_branch: str = "",
        create_pr: bool = False,
        commit_message: str = "",
    ) -> dict[str, Any]:
        require_scope(principal, "github:push")
        require_scope(principal, "tools:export")
        connection = self._github_connection(db, principal, connection_id)
        tools, _collection = self._select_tools(
            db,
            principal,
            tool_ids=tool_ids,
            collection_id=collection_id,
            all_eligible=all_eligible or not bool(tool_ids or collection_id),
        )
        if not tools:
            raise ValidationFailureError("No tools selected for GitHub push.")
        files = self._repo_files(
            db,
            principal,
            tools,
            storage_dir=connection.storage_dir,
            include_source=include_source,
        )
        base_branch = branch or connection.branch
        target_branch = new_branch or base_branch
        if not BRANCH_RE.fullmatch(target_branch) or ".." in target_branch:
            raise ValidationFailureError("Target branch name is invalid.")
        op = self._start_operation(
            db,
            principal,
            "github_push",
            "github",
            f"Push {len(tools)} tool(s) to {connection.repository} ({target_branch}).",
            total=len(files),
            details={
                "connection_id": connection.id,
                "repository": connection.repository,
                "branch": target_branch,
                "base_branch": base_branch,
                "files": sorted(files),
                "create_pr": create_pr,
                "force": False,
            },
        )
        client = self._github_client(connection)
        try:
            repo = client.validate_repository(connection.repository)
            if not repo.get("can_push"):
                raise SecurityViolationError("The configured GitHub token or App does not have push permission.")
            branches = client.list_branches(connection.repository)
            if target_branch not in branches:
                if new_branch:
                    if base_branch not in branches:
                        raise ValidationFailureError(f"Base branch '{base_branch}' was not found.")
                    base_ref = client.get_ref(connection.repository, base_branch)
                    client.create_ref(connection.repository, target_branch, str((base_ref.get("object") or {}).get("sha") or ""))
                else:
                    raise ValidationFailureError(
                        f"Branch '{target_branch}' was not found. Create it explicitly or pass new_branch."
                    )
            elif new_branch:
                raise ConflictError(f"Branch '{new_branch}' already exists; refusing to overwrite it.")
            ref = client.get_ref(connection.repository, target_branch)
            head_sha = str((ref.get("object") or {}).get("sha") or "")
            if not head_sha:
                raise ValidationFailureError("GitHub branch has no head commit.")
            head_commit = client.get_commit(connection.repository, head_sha)
            base_tree = str((head_commit.get("tree") or {}).get("sha") or "")
            if not base_tree:
                raise ValidationFailureError("GitHub head commit has no tree.")
            entries = []
            for path in sorted(files):
                blob_sha = client.create_blob(connection.repository, files[path])
                entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob_sha})
            tree_sha = client.create_tree(connection.repository, entries, base_tree)
            commit_sha = client.create_commit(
                connection.repository,
                commit_message
                or f"NEXUS TOOLX: sync {len(tools)} tool(s) under {connection.storage_dir}",
                tree_sha,
                [head_sha],
            )
            # Never force. A concurrent update fails here; retry from the new head.
            client.update_ref(connection.repository, target_branch, commit_sha)
            pr: dict[str, Any] | None = None
            if create_pr:
                if target_branch == base_branch:
                    raise ValidationFailureError("create_pr requires new_branch or a branch different from the base branch.")
                pr_data = client.create_pull_request(
                    connection.repository,
                    title=f"NEXUS TOOLX tool sync ({len(tools)} tools)",
                    head=target_branch,
                    base=base_branch,
                    body="Tool registry export generated by NEXUS TOOLX. No secrets are included.",
                )
                pr = {"number": pr_data.get("number"), "url": pr_data.get("html_url"), "state": pr_data.get("state")}
            connection.last_sync_at = utc_now()
            result = {
                "repository": connection.repository,
                "branch": target_branch,
                "base_branch": base_branch,
                "commit_sha": commit_sha,
                "files_written": sorted(files),
                "tool_count": len(tools),
                "pull_request": pr,
                "force": False,
            }
            self._finish(db, op, status="completed", result=result)
            record_audit(
                db,
                tenant_id=principal.tenant_id,
                actor_id=principal.actor_id,
                action="github.push",
                resource_type="github_connection",
                resource_id=connection.id,
                details={
                    "repository": connection.repository,
                    "branch": target_branch,
                    "commit_sha": commit_sha,
                    "tool_count": len(tools),
                    "operation_id": op.id,
                },
            )
            return result
        except Exception as exc:
            self._finish(db, op, status="failed", error=f"{type(exc).__name__}: {exc}")
            # The API request rolls back on error. Persist the failed operation separately
            # so interrupted/failed synchronization remains visible and retryable.
            db.commit()
            raise
        finally:
            client.close()
