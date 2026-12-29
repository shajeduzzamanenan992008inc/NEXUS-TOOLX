"""Real HTTP adapters for external and local LLM providers.

Never hardcodes API keys and honestly reports unconfigured providers.
Includes live health checks, model discovery, bounded retry/error
classification, and streaming for providers that support it.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from core.config import get_settings
from core.errors import ExternalProviderError


@dataclass
class CompletionRequest:
    prompt: str
    system: str = ""
    model_id: str = ""
    max_tokens: int = 1024
    temperature: float = 0.2


@dataclass
class CompletionResponse:
    text: str
    model_id: str
    provider_type: str
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw_metadata: dict[str, Any] | None = None


def resolve_provider_api_key(api_key_env: str | None) -> str:
    if not api_key_env:
        return ""
    val = os.getenv(api_key_env, "")
    if val:
        return val
    settings = get_settings()
    return str(getattr(settings, api_key_env.lower(), "") or "")


def is_provider_configured(provider_type: str, api_key_env: str | None, is_local: bool) -> bool:
    if provider_type == "local_deterministic":
        return True
    if is_local or provider_type == "ollama":
        return True
    return bool(resolve_provider_api_key(api_key_env))


def classify_provider_error(exc: Exception) -> str:
    """Map provider exceptions into stable error kinds for retry/failover policy."""
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return "authentication"
        if status == 429:
            return "rate_limit"
        if 400 <= status < 500:
            return "invalid_request"
        return "server_error"
    if isinstance(exc, httpx.HTTPError):
        return "network"
    if isinstance(exc, ExternalProviderError):
        msg = str(exc).lower()
        if "not configured" in msg or "api key" in msg:
            return "not_configured"
        if "unsupported provider" in msg:
            return "invalid_request"
        return "provider_error"
    if isinstance(exc, (ValueError, KeyError, IndexError, TypeError)):
        return "invalid_response"
    return "unknown"


def is_retryable_error(error_kind: str) -> bool:
    return error_kind in {"rate_limit", "timeout", "network", "server_error"}


def extract_retry_after_seconds(exc: Exception, *, default: float = 0.0) -> float:
    """Read a bounded Retry-After value (seconds or HTTP-date) from a 429/503."""
    if not isinstance(exc, httpx.HTTPStatusError):
        return default
    raw = (exc.response.headers.get("Retry-After") or "").strip()
    if not raw:
        return default
    try:
        return max(0.0, min(float(raw), 60.0))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        delta = (when - datetime.now(UTC)).total_seconds()
        return max(0.0, min(delta, 60.0))
    except (TypeError, ValueError, OverflowError):
        return default


def _extract_model_ids(provider_type: str, data: Any) -> list[str]:
    if not isinstance(data, dict):
        return []
    if provider_type in {"openai", "openai_compatible", "anthropic"}:
        return [str(m["id"]) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
    if provider_type == "gemini":
        return [
            str(m["name"]).removeprefix("models/")
            for m in data.get("models", [])
            if isinstance(m, dict) and m.get("name")
        ]
    if provider_type == "ollama":
        return [str(m["name"]) for m in data.get("models", []) if isinstance(m, dict) and m.get("name")]
    return []


async def list_provider_models(
    *,
    provider_type: str,
    base_url: str,
    api_key_env: str | None,
    timeout_seconds: float = 8.0,
) -> list[str]:
    """Discover model identifiers from a provider's native listing endpoint."""
    if provider_type == "local_deterministic":
        return ["nexus-deterministic-v1"]
    api_key = resolve_provider_api_key(api_key_env)
    headers: dict[str, str] = {}
    params: dict[str, str] = {}
    if provider_type in {"openai", "openai_compatible"}:
        if provider_type == "openai" and not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        url = f"{base_url.rstrip('/')}/models"
    elif provider_type == "anthropic":
        if not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
        url = f"{base_url.rstrip('/')}/v1/models"
    elif provider_type == "gemini":
        if not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        url = f"{base_url.rstrip('/')}/v1beta/models"
        params = {"key": api_key}
    elif provider_type == "ollama":
        url = f"{base_url.rstrip('/')}/api/tags"
    else:
        raise ExternalProviderError(f"Unsupported provider_type '{provider_type}'.")
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        resp = await client.get(url, headers=headers, params=params)
        resp.raise_for_status()
        return _extract_model_ids(provider_type, resp.json())


async def check_provider_health(
    *,
    provider_type: str,
    base_url: str,
    api_key_env: str | None,
    is_local: bool,
    timeout_seconds: float = 8.0,
) -> dict[str, Any]:
    """Perform a real connectivity/auth check. Never reports an unprobed provider healthy."""
    if provider_type == "local_deterministic":
        return {
            "status": "deterministic_fallback",
            "healthy": True,
            "configured": True,
            "is_real_model": False,
            "models_count": 1,
            "detail": "Deterministic local fallback adapter (not an LLM).",
        }
    configured = is_provider_configured(provider_type, api_key_env, is_local)
    if not configured:
        return {
            "status": "unconfigured",
            "healthy": False,
            "configured": False,
            "is_real_model": True,
            "error_kind": "not_configured",
            "models_count": 0,
            "detail": f"API key env '{api_key_env}' is not configured.",
        }
    try:
        models = await list_provider_models(
            provider_type=provider_type,
            base_url=base_url,
            api_key_env=api_key_env,
            timeout_seconds=timeout_seconds,
        )
        return {
            "status": "healthy",
            "healthy": True,
            "configured": True,
            "is_real_model": True,
            "models_count": len(models),
            "models_sample": models[:10],
            "detail": "Live provider endpoint answered.",
        }
    except Exception as exc:  # noqa: BLE001 - health check reports, never raises
        kind = classify_provider_error(exc)
        status = {
            "authentication": "unauthorized",
            "rate_limit": "degraded",
            "timeout": "unreachable",
            "network": "unreachable",
            "not_configured": "unconfigured",
            "server_error": "unavailable",
            "invalid_request": "unavailable",
            "invalid_response": "unavailable",
        }.get(kind, "unknown")
        return {
            "status": status,
            "healthy": False,
            "configured": True,
            "is_real_model": True,
            "error_kind": kind,
            "models_count": 0,
            "detail": str(exc)[:300],
        }


async def invoke_provider(
    *,
    provider_type: str,
    base_url: str,
    api_key_env: str | None,
    timeout_seconds: float,
    req: CompletionRequest,
) -> CompletionResponse:
    start = time.perf_counter()
    if provider_type == "local_deterministic":
        # Honest deterministic local fallback adapter (never claims to be an LLM).
        summary = req.prompt.strip().replace("\n", " ")[:320]
        return CompletionResponse(
            text=f"[local-deterministic] Processed structured request ({len(req.prompt)} chars): {summary}",
            model_id=req.model_id or "nexus-deterministic-v1",
            provider_type=provider_type,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            prompt_tokens=max(1, len(req.prompt) // 4),
            completion_tokens=max(1, len(summary) // 4),
            raw_metadata={"note": "Deterministic non-LLM adapter for offline routing and testing."},
        )

    api_key = resolve_provider_api_key(api_key_env)
    if provider_type in {"openai", "openai_compatible"}:
        if provider_type == "openai" and not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json={
                    "model": req.model_id,
                    "messages": messages,
                    "max_tokens": req.max_tokens,
                    "temperature": req.temperature,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        return CompletionResponse(
            text=text,
            model_id=req.model_id,
            provider_type=provider_type,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
        )

    if provider_type == "anthropic":
        if not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": req.model_id,
            "max_tokens": req.max_tokens,
            "messages": [{"role": "user", "content": req.prompt}],
        }
        if req.system:
            payload["system"] = req.system
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(f"{base_url.rstrip('/')}/v1/messages", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = "".join(block.get("text", "") for block in data.get("content", []))
        usage = data.get("usage", {})
        return CompletionResponse(
            text=text,
            model_id=req.model_id,
            provider_type=provider_type,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            prompt_tokens=int(usage.get("input_tokens", 0)),
            completion_tokens=int(usage.get("output_tokens", 0)),
        )

    if provider_type == "gemini":
        if not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        url = f"{base_url.rstrip('/')}/v1beta/models/{req.model_id}:generateContent"
        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": req.prompt}]}],
            "generationConfig": {"maxOutputTokens": req.max_tokens, "temperature": req.temperature},
        }
        if req.system:
            body["systemInstruction"] = {"parts": [{"text": req.system}]}
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(url, params={"key": api_key}, json=body)
            resp.raise_for_status()
            data = resp.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        usage = data.get("usageMetadata", {})
        return CompletionResponse(
            text=text,
            model_id=req.model_id,
            provider_type=provider_type,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            prompt_tokens=int(usage.get("promptTokenCount", 0)),
            completion_tokens=int(usage.get("candidatesTokenCount", 0)),
        )

    if provider_type == "ollama":
        body = {
            "model": req.model_id,
            "prompt": f"{req.system}\n\n{req.prompt}" if req.system else req.prompt,
            "stream": False,
        }
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(f"{base_url.rstrip('/')}/api/generate", json=body)
            resp.raise_for_status()
            data = resp.json()
        return CompletionResponse(
            text=str(data.get("response", "")),
            model_id=req.model_id,
            provider_type=provider_type,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            prompt_tokens=int(data.get("prompt_eval_count", 0)),
            completion_tokens=int(data.get("eval_count", 0)),
        )

    raise ExternalProviderError(f"Unsupported provider_type '{provider_type}'.")


async def invoke_provider_with_retry(
    *,
    provider_type: str,
    base_url: str,
    api_key_env: str | None,
    timeout_seconds: float,
    req: CompletionRequest,
    max_attempts: int = 2,
    retry_backoff_seconds: float = 0.15,
    max_retry_after_seconds: float = 10.0,
) -> CompletionResponse:
    """Invoke a provider with bounded retry and Retry-After support.

    Only transient error kinds are retried. A provider-supplied Retry-After
    header overrides the base backoff but is capped by
    ``max_retry_after_seconds`` so one provider cannot stall a request.
    """
    last_exc: Exception | None = None
    attempts = max(1, min(max_attempts, 3))
    for attempt in range(1, attempts + 1):
        try:
            return await invoke_provider(
                provider_type=provider_type,
                base_url=base_url,
                api_key_env=api_key_env,
                timeout_seconds=timeout_seconds,
                req=req,
            )
        except Exception as exc:  # noqa: BLE001 - classified and re-raised below
            last_exc = exc
            if attempt < attempts and is_retryable_error(classify_provider_error(exc)):
                retry_after = extract_retry_after_seconds(exc)
                delay = max(retry_backoff_seconds * attempt, min(retry_after, max_retry_after_seconds))
                await asyncio.sleep(delay)
                continue
            raise
    assert last_exc is not None  # pragma: no cover - loop always returns or raises
    raise last_exc


async def stream_provider(
    *,
    provider_type: str,
    base_url: str,
    api_key_env: str | None,
    timeout_seconds: float,
    req: CompletionRequest,
) -> AsyncIterator[dict[str, Any]]:
    """Yield normalized delta events. Uses native streaming for OpenAI-compatible and Ollama.

    Anthropic/Gemini/deterministic adapters emit a single final delta with
    ``streaming: False`` so callers can distinguish true token streaming.
    """
    if provider_type in {"openai", "openai_compatible"}:
        api_key = resolve_provider_api_key(api_key_env)
        if provider_type == "openai" and not api_key:
            raise ExternalProviderError(f"API key env '{api_key_env}' is not configured.")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})
        async with httpx.AsyncClient(timeout=timeout_seconds) as client, client.stream(
            "POST",
            f"{base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json={
                "model": req.model_id,
                "messages": messages,
                "max_tokens": req.max_tokens,
                "temperature": req.temperature,
                "stream": True,
            },
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                choice = (data.get("choices") or [{}])[0]
                delta = (choice.get("delta") or {}).get("content") or ""
                if delta:
                    yield {
                        "delta": delta,
                        "done": False,
                        "model_id": req.model_id,
                        "provider_type": provider_type,
                        "streaming": True,
                    }
        yield {
            "delta": "",
            "done": True,
            "model_id": req.model_id,
            "provider_type": provider_type,
            "streaming": True,
        }
        return

    if provider_type == "ollama":
        body = {
            "model": req.model_id,
            "prompt": f"{req.system}\n\n{req.prompt}" if req.system else req.prompt,
            "stream": True,
        }
        prompt_tokens = 0
        completion_tokens = 0
        async with httpx.AsyncClient(timeout=timeout_seconds) as client, client.stream(
            "POST", f"{base_url.rstrip('/')}/api/generate", json=body
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                chunk = str(data.get("response", "") or "")
                if chunk:
                    yield {
                        "delta": chunk,
                        "done": False,
                        "model_id": req.model_id,
                        "provider_type": provider_type,
                        "streaming": True,
                    }
                if data.get("done"):
                    prompt_tokens = int(data.get("prompt_eval_count", 0))
                    completion_tokens = int(data.get("eval_count", 0))
        yield {
            "delta": "",
            "done": True,
            "model_id": req.model_id,
            "provider_type": provider_type,
            "streaming": True,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
        }
        return

    # Honest non-streaming fallback: one final delta event, marked streaming=False.
    resp = await invoke_provider(
        provider_type=provider_type,
        base_url=base_url,
        api_key_env=api_key_env,
        timeout_seconds=timeout_seconds,
        req=req,
    )
    yield {
        "delta": resp.text,
        "done": False,
        "model_id": resp.model_id,
        "provider_type": provider_type,
        "streaming": False,
    }
    yield {
        "delta": "",
        "done": True,
        "model_id": resp.model_id,
        "provider_type": provider_type,
        "streaming": False,
        "prompt_tokens": resp.prompt_tokens,
        "completion_tokens": resp.completion_tokens,
        "latency_ms": resp.latency_ms,
    }
