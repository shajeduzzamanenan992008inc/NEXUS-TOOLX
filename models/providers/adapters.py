"""Real HTTP adapters for external and local LLM providers.

Never hardcodes API keys and honestly reports unconfigured providers.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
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
