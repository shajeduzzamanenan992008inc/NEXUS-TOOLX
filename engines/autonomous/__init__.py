"""Supreme Autonomous AI Agent System (Mission 29).

This package integrates the existing NEXUS orchestrator, provider router,
tool-intelligence verification/benchmarking, three-level registry and
federation services. It does not launch an external REA MCP server and never
bypasses registry, license, provenance or sandbox gates.
"""

from __future__ import annotations

from engines.autonomous.providers import ProviderCoordinator
from engines.autonomous.specialists import SPECIALIST_PROFILES, SpecialistExecutor

__all__ = ["ProviderCoordinator", "SPECIALIST_PROFILES", "SpecialistExecutor"]
