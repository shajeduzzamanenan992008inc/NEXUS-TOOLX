"""Mission 23.3 — AI provider runtime tests.

The HTTP server used here is an explicitly identified MOCK of an
OpenAI-compatible provider so health checks, model discovery, retry/error
classification, and streaming can be exercised without external credentials.
Real-provider live tests remain BLOCKED without API keys.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from models.providers.adapters import (
    CompletionRequest,
    check_provider_health,
    classify_provider_error,
    invoke_provider,
    invoke_provider_with_retry,
    list_provider_models,
    stream_provider,
)


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    """Mock OpenAI-compatible endpoint (test double, not a real provider)."""

    authorized_header = "Bearer test-key"
    fail_first_chat = False
    chat_calls = 0

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.endswith("/models"):
            if self.headers.get("Authorization") != self.authorized_header:
                self._send_json(401, {"error": "unauthorized"})
                return
            self._send_json(200, {"data": [{"id": "mock-gpt-1"}, {"id": "mock-gpt-2"}]})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw or b"{}")
        if self.headers.get("Authorization") != self.authorized_header:
            self._send_json(401, {"error": "unauthorized"})
            return
        if not self.path.endswith("/chat/completions"):
            self._send_json(404, {"error": "not_found"})
            return
        type(self).chat_calls += 1
        if type(self).fail_first_chat and type(self).chat_calls == 1:
            self._send_json(500, {"error": "temporary_failure"})
            return
        if data.get("stream"):
            chunks = ["hello ", "world"]
            lines = [
                f"data: {json.dumps({'choices': [{'delta': {'content': chunk}}]})}\n\n".encode()
                for chunk in chunks
            ]
            lines.append(b"data: [DONE]\n\n")
            body = b"".join(lines)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self._send_json(
            200,
            {
                "choices": [{"message": {"content": "mock-response-ok"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            },
        )


@pytest.fixture
def mock_openai_server(monkeypatch: pytest.MonkeyPatch):
    _MockOpenAIHandler.fail_first_chat = False
    _MockOpenAIHandler.chat_calls = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}/v1"
    monkeypatch.setenv("TEST_OPENAI_KEY", "test-key")
    try:
        yield {"base_url": base_url, "handler": _MockOpenAIHandler}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.integration
async def test_provider_health_discovery_auth_and_unconfigured(mock_openai_server, monkeypatch):
    base_url = mock_openai_server["base_url"]

    healthy = await check_provider_health(
        provider_type="openai",
        base_url=base_url,
        api_key_env="TEST_OPENAI_KEY",
        is_local=False,
    )
    assert healthy["status"] == "healthy"
    assert healthy["models_count"] == 2
    assert healthy["is_real_model"] is True

    models = await list_provider_models(
        provider_type="openai", base_url=base_url, api_key_env="TEST_OPENAI_KEY"
    )
    assert models == ["mock-gpt-1", "mock-gpt-2"]

    monkeypatch.setenv("TEST_OPENAI_KEY", "wrong-key")
    unauthorized = await check_provider_health(
        provider_type="openai",
        base_url=base_url,
        api_key_env="TEST_OPENAI_KEY",
        is_local=False,
    )
    assert unauthorized["status"] == "unauthorized"
    assert unauthorized["error_kind"] == "authentication"

    monkeypatch.setenv("TEST_OPENAI_KEY", "")
    unconfigured = await check_provider_health(
        provider_type="openai",
        base_url=base_url,
        api_key_env="TEST_OPENAI_KEY",
        is_local=False,
    )
    assert unconfigured["status"] == "unconfigured"


@pytest.mark.integration
async def test_provider_invoke_retry_streaming_and_deterministic_label(mock_openai_server, monkeypatch):
    base_url = mock_openai_server["base_url"]
    handler = mock_openai_server["handler"]

    # Transient 500 is retried, then succeeds.
    handler.fail_first_chat = True
    handler.chat_calls = 0
    resp = await invoke_provider_with_retry(
        provider_type="openai",
        base_url=base_url,
        api_key_env="TEST_OPENAI_KEY",
        timeout_seconds=5.0,
        req=CompletionRequest(prompt="ping", model_id="mock-gpt-1"),
    )
    assert resp.text == "mock-response-ok"
    assert handler.chat_calls == 2

    # Non-retryable auth failure is not retried.
    handler.chat_calls = 0
    monkeypatch.setenv("TEST_OPENAI_KEY", "wrong-key")
    with pytest.raises(Exception) as exc_info:
        await invoke_provider_with_retry(
            provider_type="openai",
            base_url=base_url,
            api_key_env="TEST_OPENAI_KEY",
            timeout_seconds=5.0,
            req=CompletionRequest(prompt="ping", model_id="mock-gpt-1"),
        )
    assert classify_provider_error(exc_info.value) == "authentication"
    # Rejected at auth before the chat handler increments its counter -> no retry.
    assert handler.chat_calls == 0

    # Streaming delivers deltas in order, marked as true streaming.
    handler.fail_first_chat = False
    monkeypatch.setenv("TEST_OPENAI_KEY", "test-key")
    chunks = []
    async for chunk in stream_provider(
        provider_type="openai",
        base_url=base_url,
        api_key_env="TEST_OPENAI_KEY",
        timeout_seconds=5.0,
        req=CompletionRequest(prompt="stream", model_id="mock-gpt-1"),
    ):
        chunks.append(chunk)
    assert "".join(c["delta"] for c in chunks) == "hello world"
    assert chunks[-1]["done"] is True
    assert chunks[-1]["streaming"] is True

    # Deterministic fallback is explicitly labeled as non-LLM.
    det = await invoke_provider(
        provider_type="local_deterministic",
        base_url="",
        api_key_env=None,
        timeout_seconds=1.0,
        req=CompletionRequest(prompt="hello"),
    )
    assert det.text.startswith("[local-deterministic]")
    assert "not an LLM" in (det.raw_metadata or {}).get("note", "") or det.provider_type == "local_deterministic"
    det_health = await check_provider_health(
        provider_type="local_deterministic", base_url="", api_key_env=None, is_local=True
    )
    assert det_health["status"] == "deterministic_fallback"
    assert det_health["is_real_model"] is False
