"""Deprecated compatibility shim for the former external REA MCP client.

NEXUS TOOLX no longer launches `npx rea-agents` or connects to an external REA
MCP server. Reverse-engineering capabilities are owned by NEXUS's own adapter
layer and MCP gateway. This module remains only so older imports fail safely
with an actionable message instead of starting a hidden external process.
"""

from __future__ import annotations

from typing import Any

DEPRECATION_MESSAGE = (
    "The external REA MCP client is deprecated and disabled. Use the NEXUS TOOLX MCP "
    "gateway tools (nexus_reverse_engineering_catalog, nexus_reverse_engineering_providers, "
    "and verified nexus.re tools) instead. No external REA process is launched."
)


class REAMCPClient:
    """Fail-closed compatibility stub; never launches an external process or MCP client."""

    deprecated = True
    transport = "none"

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        self._tools: list[dict[str, Any]] = []

    def is_alive(self) -> bool:
        return False

    def start(self) -> bool:
        return False

    def list_tools(self) -> list[dict[str, Any]]:
        return list(self._tools)

    def call_tool(self, tool_name: str, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "success": False,
            "error": f"{DEPRECATION_MESSAGE} Requested deprecated tool: {tool_name}",
            "deprecated": True,
        }

    def analyze_javascript_application(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return self.call_tool("analyze_javascript_application")

    def inspect_binary_layout(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return self.call_tool("inspect_binary_layout")

    def analyze_function(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return self.call_tool("analyze_function")

    def inspect_wasm(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return self.call_tool("inspect_wasm_artifact")

    def trace_feature(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return self.call_tool("trace_application_feature")

    def inspect_analysis_view(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return self.call_tool("inspect_analysis_view")

    def close(self) -> str:
        return "External REA MCP client is disabled."


_rea_client: REAMCPClient | None = None


def get_rea_client() -> REAMCPClient:
    global _rea_client
    if _rea_client is None:
        _rea_client = REAMCPClient()
    return _rea_client
