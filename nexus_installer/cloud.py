"""Authenticated HTTP client for a NEXUS TOOLX server (self-hosted or cloud)."""

from __future__ import annotations

import asyncio
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from core.version import __version__
from nexus_installer.agents import LOOPBACK_HOSTS

DEFAULT_TIMEOUT = 10.0
DEFAULT_RETRIES = 2
DEFAULT_BACKOFF = 0.4
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RESPONSE_BYTES = 2_000_000


class CloudError(Exception):
    """User-facing cloud error. Never carries credentials or tokens."""

    def __init__(
        self, message: str, *, kind: str = "error", status: int | None = None, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retryable = retryable


def normalize_base_url(url: str) -> str:
    """Validate and normalize a server base URL. Plain http is loopback-only."""
    raw = (url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise CloudError(
            "URL must start with http:// or https:// and include a host name.", kind="invalid_url"
        )
    if parsed.username or parsed.password:
        raise CloudError("Do not put credentials in the URL.", kind="invalid_url")
    host = (parsed.hostname or "").lower()
    if not host:
        raise CloudError("URL must include a host name.", kind="invalid_url")
    if parsed.scheme == "http" and host not in LOOPBACK_HOSTS:
        raise CloudError(
            "Plain http is allowed only for localhost. Use https:// for a remote server.",
            kind="invalid_url",
        )
    if parsed.query or parsed.fragment:
        raise CloudError("URL must not include a query string or fragment.", kind="invalid_url")
    path = parsed.path.rstrip("/")
    if path.endswith("/api/v1"):
        path = path[: -len("/api/v1")]
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, "", "", "")).rstrip("/")


def _error_message(raw: bytes) -> str:
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ""
    if isinstance(data, dict):
        message = data.get("message") or data.get("detail") or data.get("error")
        if isinstance(message, str):
            return message[:240]
    return ""


class CloudClient:
    """Small bounded-retry HTTP client using only the standard library."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        backoff: float = DEFAULT_BACKOFF,
        sleep: Any = time.sleep,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self.timeout = timeout
        self.retries = max(0, retries)
        self.backoff = backoff
        self.sleep = sleep

    def _request_once(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None,
        token: str | None,
        api_key: str | None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/api/v1{path}"
        headers = {
            "Accept": "application/json",
            "User-Agent": f"nexus-toolx-cli/{__version__}",
        }
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if api_key:
            headers["X-API-Key"] = api_key
        request = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                raw = response.read(MAX_RESPONSE_BYTES)
        except urllib.error.HTTPError as exc:
            raw_error = b""
            try:
                raw_error = exc.read(MAX_RESPONSE_BYTES)
            except OSError:
                raw_error = b""
            status = int(exc.code)
            message = _error_message(raw_error) or f"Server returned HTTP {status}."
            if status in {401, 403}:
                kind = "auth"
            elif status == 404:
                kind = "not_found"
            elif status == 429:
                kind = "rate_limited"
            elif status >= 500:
                kind = "server"
            else:
                kind = "http"
            raise CloudError(
                message,
                kind=kind,
                status=status,
                retryable=status in RETRY_STATUSES,
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise CloudError(
                f"Cannot reach {self.base_url}: {reason}", kind="network", retryable=True
            ) from None
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise CloudError("Server returned an invalid JSON response.", kind="protocol") from None
        return parsed if isinstance(parsed, dict) else {"items": parsed}

    def request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        token: str | None = None,
        api_key: str | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        attempts = 1 + (self.retries if retry else 0)
        last: CloudError | None = None
        for attempt in range(attempts):
            try:
                return self._request_once(method, path, body=body, token=token, api_key=api_key)
            except CloudError as exc:
                last = exc
                if not exc.retryable or attempt == attempts - 1:
                    raise
                if self.sleep is not None and self.backoff > 0:
                    self.sleep(self.backoff * (2**attempt))
        assert last is not None  # pragma: no cover - loop always returns or raises
        raise last

    # ---------------- Endpoints ----------------

    def health(self) -> dict[str, Any]:
        return self.request("GET", "/health")

    def version(self) -> dict[str, Any]:
        return self.request("GET", "/version")

    def login(self, *, tenant_slug: str, email: str, password: str) -> dict[str, Any]:
        return self.request(
            "POST",
            "/auth/login",
            body={"tenant_slug": tenant_slug, "email": email, "password": password},
        )

    def me(self, api_key: str) -> dict[str, Any]:
        return self.request("GET", "/auth/me", api_key=api_key)

    def create_api_key(self, token: str, *, name: str, scopes: list[str]) -> dict[str, Any]:
        # Not retried: a retry could create a duplicate API key.
        return self.request(
            "POST", "/auth/api-keys", body={"name": name, "scopes": scopes}, token=token, retry=False
        )

    def list_api_keys(self, api_key: str) -> list[dict[str, Any]]:
        data = self.request("GET", "/auth/api-keys", api_key=api_key)
        items = data.get("items", [])
        return items if isinstance(items, list) else []

    def revoke_api_key(self, api_key: str, key_id: str) -> dict[str, Any]:
        quoted = urllib.parse.quote(key_id, safe="")
        return self.request("DELETE", f"/auth/api-keys/{quoted}", api_key=api_key)

    def search_tools(
        self, api_key: str, *, query: str = "", scope: str | None = None, page_size: int = 20
    ) -> dict[str, Any]:
        params: dict[str, str] = {"q": query, "page_size": str(page_size)}
        if scope:
            params["scope"] = scope
        return self.request("GET", f"/tools?{urllib.parse.urlencode(params)}", api_key=api_key)

    def invoke_tool(self, api_key: str, tool_id: str, params: dict[str, Any]) -> dict[str, Any]:
        quoted = urllib.parse.quote(tool_id, safe="")
        return self.request(
            "POST", f"/tools/{quoted}/execute", body={"params": params}, api_key=api_key
        )


def verify_mcp_gateway(url: str, token: str | None = None, *, timeout: float = 8.0) -> dict[str, Any]:
    """Open a real MCP session to the streamable-http gateway and run initialize + ping."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "error": "MCP gateway URL must start with http:// or https://."}
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host not in LOOPBACK_HOSTS:
        return {"ok": False, "error": "Plain http MCP gateway is allowed only for localhost."}

    async def _run() -> dict[str, Any]:
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with (
            httpx.AsyncClient(headers=headers, timeout=timeout) as http,
            streamable_http_client(url, http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            info = await asyncio.wait_for(session.initialize(), timeout)
            ping = await asyncio.wait_for(session.send_ping(), timeout)
            tools = await asyncio.wait_for(session.list_tools(), timeout)
            return {
                "ok": True,
                "server_name": info.server_info.name,
                "ping": ping is not None,
                "tools_count": len(tools.tools),
            }

    try:
        return asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - report every connection failure honestly
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
