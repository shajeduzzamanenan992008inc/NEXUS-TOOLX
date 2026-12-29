"""Mission 32 — provider integration tests (B-2) with local mock servers.

No paid credits or external network access are used. The HTTP servers below are
explicit test doubles that verify secure credential handling, authentication
headers, model availability, inference, timeout/retry including Retry-After,
specialist routing, and provider failover recovery. Live external provider
verification remains BLOCKED when real API credentials are absent.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from core.errors import ExternalProviderError
from engines.autonomous.providers import ProviderCoordinator
from engines.autonomous.specialists import SPECIALIST_PROFILES
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
from models.capability_profiles.defaults import seed_default_providers
from models.providers.adapters import (
    CompletionRequest,
    check_provider_health,
    classify_provider_error,
    extract_retry_after_seconds,
    invoke_provider,
    invoke_provider_with_retry,
    list_provider_models,
)
from models.router.engine import ModelIntelligenceRouter, RoutingRequirements
from storage.database import session_scope
from storage.models import ModelProfile, ModelProvider


class _ProviderHandler(BaseHTTPRequestHandler):
    """Configurable OpenAI/Anthropic/Gemini/Ollama mock endpoint."""

    requests: list[dict[str, Any]] = []
    chat_fail_sequence: list[int] = []
    chat_calls = 0

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _json(self, status: int, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _record(self, body: dict[str, Any] | None = None) -> None:
        type(self).requests.append(
            {
                "method": self.command,
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "x_api_key": self.headers.get("x-api-key"),
                "anthropic_version": self.headers.get("anthropic-version"),
                "body": body,
            }
        )

    def do_GET(self) -> None:  # noqa: N802
        self._record()
        if self.path.endswith("/models"):
            if self.headers.get("x-api-key") is not None:
                if self.headers.get("x-api-key") != "anthropic-test-key":
                    self._json(401, {"error": "unauthorized"})
                    return
                self._json(200, {"data": [{"id": "mock-claude-1"}]})
                return
            if self.headers.get("Authorization") != "Bearer test-key":
                self._json(401, {"error": "unauthorized"})
                return
            self._json(200, {"data": [{"id": "mock-gpt-1"}, {"id": "mock-gpt-2"}]})
            return
        if "/v1beta/models" in self.path:
            if "key=gemini-test-key" not in self.path:
                self._json(401, {"error": "unauthorized"})
                return
            self._json(200, {"models": [{"name": "models/mock-gemini-1"}]})
            return
        if self.path.endswith("/api/tags"):
            self._json(200, {"models": [{"name": "mock-llama:8b"}]})
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw or b"{}")
        self._record(data)

        if self.path.endswith("/chat/completions"):
            if self.headers.get("Authorization") != "Bearer test-key":
                self._json(401, {"error": "unauthorized"})
                return
            type(self).chat_calls += 1
            if data.get("model") == "mock-slow":
                time.sleep(0.8)
                self._json(
                    200,
                    {"choices": [{"message": {"content": "late-response"}}]},
                )
                return
            if type(self).chat_fail_sequence:
                status = type(self).chat_fail_sequence.pop(0)
                if status == 429:
                    self._json(
                        429,
                        {"error": "rate_limited"},
                        headers={"Retry-After": "1"},
                    )
                    return
                if status == 500:
                    self._json(500, {"error": "temporary_failure"})
                    return
                if status == 400:
                    self._json(400, {"error": "bad_request"})
                    return
            self._json(
                200,
                {
                    "choices": [{"message": {"content": "mock-inference-response"}}],
                    "usage": {"prompt_tokens": 4, "completion_tokens": 3},
                },
            )
            return

        if self.path.endswith("/v1/messages"):
            if self.headers.get("x-api-key") != "anthropic-test-key":
                self._json(401, {"error": "unauthorized"})
                return
            self._json(
                200,
                {
                    "content": [{"type": "text", "text": "mock-claude-response"}],
                    "usage": {"input_tokens": 2, "output_tokens": 5},
                },
            )
            return

        if "/v1beta/models/" in self.path and ":generateContent" in self.path:
            if "key=gemini-test-key" not in self.path:
                self._json(401, {"error": "unauthorized"})
                return
            self._json(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "mock-gemini-response"}]}}],
                    "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 4},
                },
            )
            return

        if self.path.endswith("/api/generate"):
            self._json(
                200,
                {"response": "mock-ollama-response", "prompt_eval_count": 1, "eval_count": 2},
            )
            return
        self._json(404, {"error": "not_found"})


@pytest.fixture
def mock_provider(monkeypatch: pytest.MonkeyPatch):
    _ProviderHandler.requests = []
    _ProviderHandler.chat_fail_sequence = []
    _ProviderHandler.chat_calls = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ProviderHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("TEST_OPENAI_KEY", "test-key")
    monkeypatch.setenv("TEST_ANTHROPIC_KEY", "anthropic-test-key")
    monkeypatch.setenv("TEST_GEMINI_KEY", "gemini-test-key")
    try:
        yield {"base_url": base_url, "handler": _ProviderHandler}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.integration
def test_provider_authentication_headers_and_model_discovery(
    mock_provider, monkeypatch: pytest.MonkeyPatch
):
    base_url = mock_provider["base_url"]

    async def _run() -> None:
        # OpenAI-compatible auth and model discovery.
        healthy = await check_provider_health(
            provider_type="openai",
            base_url=f"{base_url}/v1",
            api_key_env="TEST_OPENAI_KEY",
            is_local=False,
        )
        assert healthy["status"] == "healthy"
        assert healthy["models_count"] == 2
        models = await list_provider_models(
            provider_type="openai",
            base_url=f"{base_url}/v1",
            api_key_env="TEST_OPENAI_KEY",
        )
        assert models == ["mock-gpt-1", "mock-gpt-2"]

        # Anthropic key header and version header.
        anthropic_models = await list_provider_models(
            provider_type="anthropic",
            base_url=base_url,
            api_key_env="TEST_ANTHROPIC_KEY",
        )
        assert anthropic_models == ["mock-claude-1"]
        anthropic_resp = await invoke_provider(
            provider_type="anthropic",
            base_url=base_url,
            api_key_env="TEST_ANTHROPIC_KEY",
            timeout_seconds=5.0,
            req=CompletionRequest(prompt="hi", model_id="mock-claude-1"),
        )
        assert anthropic_resp.text == "mock-claude-response"

        # Gemini key parameter and model discovery.
        gemini_models = await list_provider_models(
            provider_type="gemini",
            base_url=base_url,
            api_key_env="TEST_GEMINI_KEY",
        )
        assert gemini_models == ["mock-gemini-1"]
        gemini_resp = await invoke_provider(
            provider_type="gemini",
            base_url=base_url,
            api_key_env="TEST_GEMINI_KEY",
            timeout_seconds=5.0,
            req=CompletionRequest(prompt="hi", model_id="mock-gemini-1"),
        )
        assert gemini_resp.text == "mock-gemini-response"

        # Local Ollama adapter.
        ollama_resp = await invoke_provider(
            provider_type="ollama",
            base_url=base_url,
            api_key_env=None,
            timeout_seconds=5.0,
            req=CompletionRequest(prompt="hi", model_id="mock-llama:8b"),
        )
        assert ollama_resp.text == "mock-ollama-response"

        # Wrong key is honestly classified as authentication failure.
        monkeypatch.setenv("TEST_OPENAI_WRONG", "wrong-key")
        unauthorized = await check_provider_health(
            provider_type="openai",
            base_url=f"{base_url}/v1",
            api_key_env="TEST_OPENAI_WRONG",
            is_local=False,
        )
        assert unauthorized["status"] == "unauthorized"
        assert unauthorized["error_kind"] == "authentication"

    asyncio.run(_run())
    recorded = mock_provider["handler"].requests
    assert any(r["authorization"] == "Bearer test-key" for r in recorded)
    assert any(r["x_api_key"] == "anthropic-test-key" for r in recorded)
    assert any(r["anthropic_version"] is not None for r in recorded)
    assert any("key=gemini-test-key" in r["path"] for r in recorded)


@pytest.mark.integration
def test_provider_real_inference_retry_after_timeout_and_failure_classification(
    mock_provider, monkeypatch: pytest.MonkeyPatch
):
    base_url = mock_provider["base_url"]
    handler = mock_provider["handler"]

    async def _run() -> None:
        # 429 with Retry-After: 1 is retried after the server-provided delay.
        handler.chat_fail_sequence = [429]
        handler.chat_calls = 0
        started = time.monotonic()
        response = await invoke_provider_with_retry(
            provider_type="openai",
            base_url=f"{base_url}/v1",
            api_key_env="TEST_OPENAI_KEY",
            timeout_seconds=5.0,
            req=CompletionRequest(prompt="ping", model_id="mock-gpt-1"),
            max_attempts=2,
            retry_backoff_seconds=0.01,
            max_retry_after_seconds=2.0,
        )
        elapsed = time.monotonic() - started
        assert response.text == "mock-inference-response"
        assert handler.chat_calls == 2
        assert elapsed >= 0.8, f"Retry-After was not honored (elapsed={elapsed:.3f}s)"
        assert response.prompt_tokens == 4
        assert response.completion_tokens == 3

        # 400 invalid request is not retried.
        handler.chat_fail_sequence = [400]
        handler.chat_calls = 0
        with pytest.raises(httpx.HTTPStatusError) as bad_exc:
            await invoke_provider_with_retry(
                provider_type="openai",
                base_url=f"{base_url}/v1",
                api_key_env="TEST_OPENAI_KEY",
                timeout_seconds=5.0,
                req=CompletionRequest(prompt="ping", model_id="mock-gpt-1"),
                max_attempts=3,
                retry_backoff_seconds=0.01,
            )
        assert classify_provider_error(bad_exc.value) == "invalid_request"
        assert handler.chat_calls == 1

        # A slow mock-server response triggers a real adapter timeout.
        handler.chat_fail_sequence = []
        handler.chat_calls = 0
        with pytest.raises(httpx.TimeoutException) as timeout_exc:
            await invoke_provider(
                provider_type="openai",
                base_url=f"{base_url}/v1",
                api_key_env="TEST_OPENAI_KEY",
                timeout_seconds=0.15,
                req=CompletionRequest(prompt="ping", model_id="mock-slow"),
            )
        assert classify_provider_error(timeout_exc.value) == "timeout"

        # Unconfigured credential fails before any network request.
        monkeypatch.setenv("EMPTY_PROVIDER_KEY", "")
        with pytest.raises(ExternalProviderError) as unconfigured:
            await invoke_provider(
                provider_type="openai",
                base_url=f"{base_url}/v1",
                api_key_env="EMPTY_PROVIDER_KEY",
                timeout_seconds=2.0,
                req=CompletionRequest(prompt="ping", model_id="mock-gpt-1"),
            )
        assert classify_provider_error(unconfigured.value) == "not_configured"

    asyncio.run(_run())


def test_retry_after_header_parser_handles_seconds_dates_and_invalid():
    def _exc(headers: dict[str, str]) -> httpx.HTTPStatusError:
        request = httpx.Request("POST", "http://localhost/v1")
        response = httpx.Response(429, headers=headers, request=request)
        return httpx.HTTPStatusError("rate limited", request=request, response=response)

    assert extract_retry_after_seconds(_exc({"Retry-After": "2"})) == 2.0
    assert extract_retry_after_seconds(_exc({"Retry-After": "9999"})) == 60.0
    assert extract_retry_after_seconds(_exc({"Retry-After": "not-a-date"}), default=0.5) == 0.5
    # HTTP-date in the past yields 0 and never crashes.
    assert extract_retry_after_seconds(_exc({"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"})) == 0.0
    assert extract_retry_after_seconds(ValueError("x"), default=0.25) == 0.25


@pytest.mark.integration
def test_router_real_inference_and_provider_failure_recovery(
    mock_provider, isolated_env, monkeypatch: pytest.MonkeyPatch
):
    base_url = mock_provider["base_url"]

    # Second provider is a separate mock server that fails first, forcing failover.
    fail_handler = type("FailHandler", (_ProviderHandler,), {})
    fail_handler.requests = []
    fail_handler.chat_fail_sequence = [500, 500, 500]
    fail_handler.chat_calls = 0
    fail_server = ThreadingHTTPServer(("127.0.0.1", 0), fail_handler)
    fail_thread = threading.Thread(target=fail_server.serve_forever, daemon=True)
    fail_thread.start()
    fail_base = f"http://127.0.0.1:{fail_server.server_address[1]}"

    try:
        with session_scope() as db:
            tenant = ensure_default_tenant_and_bootstrap_admin(db)
            failing = ModelProvider(
                tenant_id=tenant.id,
                name="failing-primary",
                provider_type="openai",
                base_url=f"{fail_base}/v1",
                api_key_env="TEST_OPENAI_KEY",
                is_local=False,
                privacy_tier="external_cloud",
                health_status="configured",
                rate_limit_rpm=60,
                timeout_seconds=3.0,
            )
            healthy = ModelProvider(
                tenant_id=tenant.id,
                name="healthy-secondary",
                provider_type="openai",
                base_url=f"{base_url}/v1",
                api_key_env="TEST_OPENAI_KEY",
                is_local=False,
                privacy_tier="external_cloud",
                health_status="configured",
                rate_limit_rpm=60,
                timeout_seconds=3.0,
            )
            db.add_all([failing, healthy])
            db.flush()
            db.add_all(
                [
                    ModelProfile(
                        tenant_id=tenant.id,
                        provider_id=failing.id,
                        model_id="mock-gpt-1",
                        display_name="Failing primary model",
                        task_strengths=["reasoning"],
                        reasoning_score=0.99,
                        coding_score=0.99,
                        multimodal=False,
                        context_window=128000,
                        reliability_score=0.99,
                        cost_per_1k_input=0.0,
                        cost_per_1k_output=0.0,
                    ),
                    ModelProfile(
                        tenant_id=tenant.id,
                        provider_id=healthy.id,
                        model_id="mock-gpt-1",
                        display_name="Healthy secondary model",
                        task_strengths=["reasoning"],
                        reasoning_score=0.5,
                        coding_score=0.5,
                        multimodal=False,
                        context_window=128000,
                        reliability_score=0.5,
                        cost_per_1k_input=0.0,
                        cost_per_1k_output=0.0,
                    ),
                ]
            )
            db.flush()
            tenant_id = tenant.id
            failing_id = failing.id
            healthy_id = healthy.id
            db.commit()

        router = ModelIntelligenceRouter()
        with session_scope() as db:
            result = asyncio.run(
                router.route_and_invoke(
                    db,
                    tenant_id=tenant_id,
                    prompt="explain failover",
                    requirements=RoutingRequirements(
                        task_type="reasoning",
                        only_configured=True,
                        allow_deterministic_fallback=False,
                    ),
                )
            )
        assert result["response"]["text"] == "mock-inference-response"
        assert result["selected"]["provider_id"] == healthy_id
        assert result["failover_errors"], "failing provider failure must be recorded"
        kinds = {err["error_kind"] for err in result["failover_errors"]}
        assert "server_error" in kinds
        with session_scope() as db:
            assert db.get(ModelProvider, failing_id).health_status == "unhealthy"
            assert db.get(ModelProvider, healthy_id).health_status == "healthy"
    finally:
        fail_server.shutdown()
        fail_server.server_close()
        fail_thread.join(timeout=5)


@pytest.mark.integration
def test_specialist_provider_routing_and_absent_credentials_blocked_honestly(
    isolated_env, monkeypatch: pytest.MonkeyPatch
):
    # All 12 specialists are present with explicit provider requirements.
    assert len(SPECIALIST_PROFILES) == 12
    assert sum(1 for p in SPECIALIST_PROFILES.values() if p["requires_provider"]) == 7

    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        seed_default_providers(db, tenant.id)
        tenant_id = tenant.id
        coordinator = ProviderCoordinator()

        # With no live credentials, no external provider is claimed available.
        probed = asyncio.run(coordinator.probe_all(db, tenant_id=tenant_id, timeout_seconds=1.0))
        external = [r for r in probed if r["provider_type"] in {"openai", "anthropic", "gemini"}]
        assert external
        assert all(r.get("healthy") is False for r in external)
        deterministic = [r for r in probed if r["provider_type"] == "local_deterministic"]
        assert deterministic and deterministic[0]["is_real_model"] is False

        for role_id, profile in SPECIALIST_PROFILES.items():
            if profile["requires_provider"]:
                selection = coordinator.select_for_task(
                    db,
                    tenant_id=tenant_id,
                    task_type=profile["task_type"],
                    require_live=True,
                )
                assert selection["available"] is False, role_id
                assert selection["blocked"] is True, role_id
                assert selection["reason"] == "no_configured_probed_healthy_provider"
            else:
                # Deterministic specialists need no live provider.
                assert profile["task_type"] in {
                    "testing",
                    "benchmark",
                    "compatibility_review",
                    "discovery",
                    "documentation",
                }

    # With a simulated healthy provider, every provider-requiring specialist routes
    # to a configured model for its task type.
    async def fake_health(**kwargs):
        return {
            "status": "healthy",
            "healthy": True,
            "configured": True,
            "is_real_model": True,
            "models_count": 1,
        }

    monkeypatch.setattr("engines.autonomous.providers.check_provider_health", fake_health)
    monkeypatch.setattr("engines.autonomous.providers.is_provider_configured", lambda *a, **k: True)
    with session_scope() as db:
        tenant = db.scalar(select(__import__("storage.models", fromlist=["Tenant"]).Tenant).where(
            __import__("storage.models", fromlist=["Tenant"]).Tenant.id == tenant_id
        ))
        assert tenant is not None
        coordinator = ProviderCoordinator()
        asyncio.run(coordinator.probe_all(db, tenant_id=tenant_id, timeout_seconds=1.0))
        for role_id, profile in SPECIALIST_PROFILES.items():
            if not profile["requires_provider"]:
                continue
            selection = coordinator.select_for_task(
                db,
                tenant_id=tenant_id,
                task_type=profile["task_type"],
                require_live=True,
            )
            assert selection["available"] is True, role_id
            assert selection["blocked"] is False, role_id
            assert selection["fallback_chain"], role_id


@pytest.mark.security
def test_provider_credentials_not_exposed_by_api(client, monkeypatch: pytest.MonkeyPatch):
    secret = "sk-test-secret-never-expose-12345"  # noqa: S105 - test sentinel
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    response = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": "provider-secret",
            "email": "admin@provider-secret.example",
            "display_name": "Admin",
            "password": "StrongPass123!",
            "role": "admin",
        },
    )
    assert response.status_code == 201, response.text
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    models = client.get("/api/v1/models", headers=headers)
    assert models.status_code == 200, models.text
    text = models.text
    assert secret not in text
    payload = models.json()
    assert payload["providers"]
    for provider in payload["providers"]:
        assert "api_key_env" in provider
        assert "api_key" not in provider
        assert secret not in json.dumps(provider)
