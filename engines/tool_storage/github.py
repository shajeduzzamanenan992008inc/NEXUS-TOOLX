"""Least-privilege GitHub REST client for tool repository import/export.

No GitHub password is accepted. Authentication uses a user token or GitHub App
token stored encrypted per connection, or ``GITHUB_TOKEN``. Pushes never force.
"""

from __future__ import annotations

import base64
import re
from typing import Any
from urllib.parse import quote

import httpx

from core.config import get_settings
from core.errors import ConflictError, ExternalProviderError, SecurityViolationError
from engines.tool_storage.common import redact_secrets, sha256_bytes

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubClient:
    def __init__(
        self,
        *,
        token: str = "",
        api_base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.api_base_url = (api_base_url or get_settings().github_api_base_url).rstrip("/")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "NEXUS-TOOLX-Tool-Sync",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(
            base_url=self.api_base_url,
            headers=headers,
            timeout=30.0,
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def _error(self, response: httpx.Response, action: str) -> None:
        detail = redact_secrets((response.text or "")[:400])
        if response.status_code == 409:
            raise ConflictError(f"GitHub conflict during {action}. No force-push is attempted. {detail}")
        if response.status_code in {401, 403}:
            raise SecurityViolationError(f"GitHub authorization failed during {action}. Check token permissions. {detail}")
        if response.status_code == 404:
            raise ExternalProviderError(f"GitHub resource not found during {action}. {detail}")
        raise ExternalProviderError(f"GitHub request failed during {action} (HTTP {response.status_code}). {detail}")

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ExternalProviderError(f"GitHub network request failed: {type(exc).__name__}.") from exc
        if response.status_code >= 400:
            self._error(response, f"{method} {path.split('?')[0]}")
        if not response.content:
            return {}
        return response.json()

    @staticmethod
    def _repo_path(repository: str) -> str:
        if not REPO_RE.fullmatch(repository):
            raise SecurityViolationError("GitHub repository must use the owner/repository format.")
        return f"/repos/{repository}"

    def validate_repository(self, repository: str) -> dict[str, Any]:
        data = self.request("GET", self._repo_path(repository))
        return {
            "repository": data.get("full_name", repository),
            "default_branch": data.get("default_branch", "main"),
            "private": bool(data.get("private", False)),
            "html_url": data.get("html_url", ""),
            "permissions": data.get("permissions", {}),
            "can_push": bool((data.get("permissions") or {}).get("push", False)),
        }

    def list_branches(self, repository: str) -> list[str]:
        rows = self.request("GET", f"{self._repo_path(repository)}/branches", params={"per_page": 100}) or []
        return [str(row.get("name")) for row in rows if row.get("name")]

    def list_releases(self, repository: str) -> list[dict[str, Any]]:
        rows = self.request("GET", f"{self._repo_path(repository)}/releases", params={"per_page": 30}) or []
        return [
            {
                "tag_name": row.get("tag_name"),
                "name": row.get("name"),
                "draft": bool(row.get("draft", False)),
                "prerelease": bool(row.get("prerelease", False)),
                "published_at": row.get("published_at"),
                "zipball_url": row.get("zipball_url"),
            }
            for row in rows
        ]

    def get_ref(self, repository: str, branch: str) -> dict[str, Any]:
        return self.request("GET", f"{self._repo_path(repository)}/git/ref/heads/{quote(branch, safe='/')}")

    def get_commit(self, repository: str, sha: str) -> dict[str, Any]:
        return self.request("GET", f"{self._repo_path(repository)}/git/commits/{sha}")

    def create_blob(self, repository: str, content: bytes) -> str:
        data = self.request(
            "POST",
            f"{self._repo_path(repository)}/git/blobs",
            json={"content": base64.b64encode(content).decode("ascii"), "encoding": "base64"},
        )
        return str(data.get("sha", ""))

    def create_tree(self, repository: str, entries: list[dict[str, Any]], base_tree: str) -> str:
        data = self.request(
            "POST",
            f"{self._repo_path(repository)}/git/trees",
            json={"base_tree": base_tree, "tree": entries},
        )
        return str(data.get("sha", ""))

    def create_commit(self, repository: str, message: str, tree_sha: str, parents: list[str]) -> str:
        data = self.request(
            "POST",
            f"{self._repo_path(repository)}/git/commits",
            json={"message": message, "tree": tree_sha, "parents": parents},
        )
        return str(data.get("sha", ""))

    def create_ref(self, repository: str, branch: str, sha: str) -> dict[str, Any]:
        return self.request(
            "POST",
            f"{self._repo_path(repository)}/git/refs",
            json={"ref": f"refs/heads/{branch}", "sha": sha},
        )

    def update_ref(self, repository: str, branch: str, sha: str) -> dict[str, Any]:
        # force is always false. A non-fast-forward update fails with a conflict.
        return self.request(
            "PATCH",
            f"{self._repo_path(repository)}/git/refs/heads/{quote(branch, safe='/')}",
            json={"sha": sha, "force": False},
        )

    def create_pull_request(self, repository: str, *, title: str, head: str, base: str, body: str = "") -> dict[str, Any]:
        return self.request(
            "POST",
            f"{self._repo_path(repository)}/pulls",
            json={"title": title, "head": head, "base": base, "body": body},
        )

    def download_archive(self, repository: str, ref: str, *, max_bytes: int) -> bytes:
        path = f"{self._repo_path(repository)}/zipball/{quote(ref, safe='/')}"
        try:
            response = self._client.get(path, headers={"Accept": "application/vnd.github+json"})
        except httpx.HTTPError as exc:
            raise ExternalProviderError(f"GitHub archive download failed: {type(exc).__name__}.") from exc
        if response.status_code >= 400:
            self._error(response, "archive download")
        content = response.content
        if len(content) > max_bytes:
            raise SecurityViolationError("GitHub archive is larger than the configured import limit.")
        return content

    @staticmethod
    def archive_sha256(content: bytes) -> str:
        return sha256_bytes(content)
