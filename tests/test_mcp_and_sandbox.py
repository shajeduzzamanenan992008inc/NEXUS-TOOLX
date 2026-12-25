"""Tests for sandbox enforcement (AST + subprocess + timeout) and official MCP Python SDK v2 server."""

from __future__ import annotations

import asyncio
import json

import pytest

from core.errors import SecurityViolationError
from execution.sandbox.runner import execute_python_in_sandbox
from execution.sandbox.static_analyzer import analyze_python_code
from integrations.mcp_server import bootstrap_runtime_data, create_mcp_server


@pytest.mark.security
def test_sandbox_static_analyzer_blocks_escapes():
    bad_samples = [
        "import subprocess\ndef run(p): return {}",
        "def run(p): return eval('1+1')",
        "def run(p): return ().__class__.__bases__[0].__subclasses__()",
        "def run(p): return open('/etc/passwd').read()",
    ]
    for code in bad_samples:
        res = analyze_python_code(code)
        assert res.passed is False, f"Expected block for: {code}"
        with pytest.raises(SecurityViolationError):
            execute_python_in_sandbox(code, {})


@pytest.mark.security
def test_sandbox_executes_safe_code_and_enforces_timeout(isolated_env):
    ok = execute_python_in_sandbox(
        "import math\ndef run(params: dict) -> dict:\n    return {'hyp': math.hypot(params['a'], params['b'])}\n",
        {"a": 3, "b": 4},
        timeout_seconds=5.0,
    )
    assert ok.ok is True
    assert ok.output == {"hyp": 5.0}
    assert ok.sandbox_mode == "isolated_subprocess_ast_sandbox"

    timed = execute_python_in_sandbox(
        "def run(params: dict) -> dict:\n    while True:\n        pass\n",
        {},
        timeout_seconds=0.8,
    )
    assert timed.ok is False
    assert timed.timed_out is True


@pytest.mark.mcp
def test_mcp_v2_server_exposes_tools_and_resources(isolated_env):
    bootstrap_runtime_data()
    server = create_mcp_server()

    async def _exercise():
        tools = await server.list_tools()
        tool_names = {t.name for t in tools}
        assert "nexus_discover_tools" in tool_names
        assert "nexus_execute_tool" in tool_names
        assert "nexus_create_tool" in tool_names
        assert "nexus_memory_store" in tool_names
        assert "nexus_orchestrate" in tool_names

        resources = await server.list_resources()
        res_uris = {str(r.uri) for r in resources}
        assert "nexus://engines/catalog" in res_uris

        res = await server.call_tool("nexus_discover_tools", {"query": "calculator"})
        raw_text = res[0].text if isinstance(res, (list, tuple)) else str(res)
        # Support MCP v2 CallToolResult or content list
        if hasattr(res, "content"):
            raw_text = res.content[0].text
        payload = json.loads(raw_text)
        assert payload["total"] >= 1
        assert any(item["full_name"] == "nexus.math.calculator" for item in payload["items"])

    asyncio.run(_exercise())
