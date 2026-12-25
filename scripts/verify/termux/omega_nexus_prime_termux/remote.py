"""Talk to the desktop's one AI, from a phone that cannot run it.

WHY THIS EXISTS
    The Termux package used to build its own Gemini client and its own tool
    list. That made it a second assistant: a different model call, a different
    prompt, a different idea of what the user allowed. This module removes that
    by making the phone a *client* of the desktop orchestrator over OMEGA
    Connect's authenticated gateway.

    With a link configured, every message goes to `/api/ai/handle` and the
    answer comes back from `core.intelligence` — the same routing, the same
    registry, the same permissions and the same memory as the desktop window.
    Phone-only work (torch, SMS, calls) is a capability of that one AI; it is
    not decided here.

STDLIB ONLY
    Termux installs are small and `pip` is slow on a phone, so this uses
    `urllib` and `json`, like the rest of the package.

WHAT IS NOT SENT
    The device secret stays in the phone's config file with 0600 permissions
    and travels in a header, never in a query string, so it does not land in a
    URL that a browser or proxy logs.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

# Replaced by tests with a fake opener; the only I/O seam in this module.
OPENER = urllib.request.urlopen


class RemoteError(Exception):
    """The desktop could not be reached, or refused the credential."""


class RemoteAI:
    """One authenticated client for the canonical orchestrator."""

    def __init__(self, base_url: str, *, token: str = "", device_id: str = "",
                 device_secret: str = "", timeout: float = 120.0) -> None:
        self.base_url = str(base_url or "").strip().rstrip("/")
        self.token = str(token or "").strip()
        self.device_id = str(device_id or "").strip()
        self.device_secret = str(device_secret or "").strip()
        self.timeout = float(timeout)
        self._probed_at = 0.0
        self._probe_ok = False

    # ── configuration ────────────────────────────────────────────────────────
    @classmethod
    def from_config(cls) -> "RemoteAI":
        cfg = config.load()
        return cls(
            cfg.get("gateway_url") or "",
            token=cfg.get("gateway_token") or "",
            device_id=cfg.get("gateway_device_id") or "",
            device_secret=cfg.get("gateway_device_secret") or "",
            timeout=float(cfg.get("gateway_timeout") or 120.0),
        )

    def configured(self) -> bool:
        """True when a link URL and a credential are both present."""
        if not self.base_url:
            return False
        return bool(self.token or (self.device_id and self.device_secret))

    def describe(self) -> str:
        if not self.configured():
            return "desktop link required"
        return f"desktop:{self.base_url}"

    # ── transport ────────────────────────────────────────────────────────────
    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.device_id and self.device_secret:
            headers["X-Omega-Device"] = self.device_id
            headers["X-Omega-Secret"] = self.device_secret
        return headers

    def _request(self, method: str, path: str, body: dict | None = None,
                 timeout: float | None = None) -> dict:
        if not self.base_url:
            raise RemoteError("desktop link set nahi hai")
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.base_url + path, data=data,
                                         headers=self._headers(), method=method)
        try:
            with OPENER(request, timeout=timeout or self.timeout) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise RemoteError("desktop ne credential mana kar diya") from e
            try:
                detail = json.loads(e.read().decode("utf-8", "replace"))
                message = detail.get("error") or detail.get("detail") or ""
            except Exception:                              # noqa: BLE001
                message = ""
            raise RemoteError(f"desktop error {e.code}: {message or e.reason}") from e
        except urllib.error.URLError as e:
            raise RemoteError(f"desktop tak nahi pahuncha: {e.reason}") from e
        except Exception as e:                             # noqa: BLE001
            raise RemoteError(f"{type(e).__name__}: {e}") from e
        try:
            payload = json.loads(raw or "{}")
        except Exception as e:                             # noqa: BLE001
            raise RemoteError(f"desktop ka jawab JSON nahi tha: {e}") from e
        if not isinstance(payload, dict):
            raise RemoteError("desktop ka jawab object nahi tha")
        return payload

    # ── the four requests the phone needs ────────────────────────────────────
    def available(self, *, refresh: bool = False, ttl: float = 30.0) -> bool:
        """Is the desktop reachable and does it accept this credential?

        Cached briefly because it runs before every message and on every UI
        state refresh; a probe per keystroke would be indefensible on a phone.
        """
        if not self.configured():
            return False
        if not refresh and (time.time() - self._probed_at) < ttl:
            return self._probe_ok
        try:
            self._request("GET", "/api/ai/status", timeout=5.0)
            self._probe_ok = True
        except RemoteError:
            self._probe_ok = False
        self._probed_at = time.time()
        return self._probe_ok

    def handle(self, text: str, *, session: str = "termux") -> dict:
        """One request for the one AI: answer, tool or background agent."""
        return self._request("POST", "/api/ai/handle",
                             {"text": text, "session": session})

    def ask(self, prompt: str, *, task: str = "one_shot") -> dict:
        return self._request("POST", "/api/ai/ask",
                             {"prompt": prompt, "task": task})

    def invoke(self, capability: str, arguments: dict | None = None) -> dict:
        return self._request("POST", "/api/ai/invoke",
                             {"capability": capability,
                              "arguments": dict(arguments or {})})

    def capabilities(self, query: str = "", *, limit: int = 30) -> dict:
        suffix = f"?q={urllib.parse.quote(query)}&limit={int(limit)}"
        return self._request("GET", "/api/ai/capabilities" + suffix)

    def status(self) -> dict:
        return self._request("GET", "/api/ai/status")
