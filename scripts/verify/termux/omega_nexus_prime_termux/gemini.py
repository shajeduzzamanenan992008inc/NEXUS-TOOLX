# -*- coding: utf-8 -*-
"""Compatibility response shape for the Termux desktop gateway.

The phone does not construct a provider client. Text and tools are handled by
the desktop's canonical intelligence router; Gemini Live audio in the browser
remains a separate streaming transport.
"""
from __future__ import annotations

from . import remote


class GeminiError(Exception):
    """Old exception name retained for callers of the compatibility module."""


def generate(contents, system, tools=None, timeout=60):
    """Answer the latest user turn through the authenticated desktop gateway.

    The legacy arguments remain accepted so older callers fail with a useful
    result instead of silently creating a second model route. The desktop owns
    system policy and its registered tools.
    """
    client = remote.RemoteAI.from_config()
    if not client.configured():
        raise GeminiError("Desktop AI link set nahi hai; model call nahi bheja gaya.")

    prompt = ""
    for turn in reversed(contents or []):
        if isinstance(turn, dict):
            role = str(turn.get("role") or "").lower()
            parts = turn.get("parts") or []
        else:
            role = str(getattr(turn, "role", "") or "").lower()
            parts = getattr(turn, "parts", None) or []
        if role != "user":
            continue
        texts = []
        for part in parts:
            if isinstance(part, dict):
                value = part.get("text")
            else:
                value = getattr(part, "text", None)
            if value:
                texts.append(str(value))
        prompt = "\n".join(texts).strip()
        if prompt:
            break
    if not prompt:
        raise GeminiError("শেষ user turn-এ পাঠানোর মতো text নেই।")

    try:
        result = client.handle(prompt, session="termux")
    except remote.RemoteError as exc:
        raise GeminiError(str(exc)) from exc
    if not result.get("ok"):
        raise GeminiError(str(result.get("error") or "desktop AI ne jawab nahi diya"))
    answer = str(result.get("text") or "").strip()
    if not answer:
        raise GeminiError("desktop AI ne khali jawab diya")
    return {"candidates": [{"content": {"parts": [{"text": answer}]}}]}


def parts_of(resp):
    """Read the compatibility shape returned by generate()."""
    try:
        return resp["candidates"][0]["content"]["parts"]
    except Exception:
        raise GeminiError("Jawab nahi mila") from None
