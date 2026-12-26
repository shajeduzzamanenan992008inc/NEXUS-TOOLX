"""Mission 27 - autonomous tool intelligence subsystem.

Public modules:
- ``capability``: missing-capability detection and search-first reuse.
- ``generator``: deterministic/local generation, retries, delegation fallback.
- ``delegation``: ``NEXUS_TOOL_DELEGATION_V1`` agent delegation with withheld tests.
- ``verification``: independent sandbox verification and VERIFIED registration.
- ``harvester``: provenance-preserving harvesting (MCP / project / agent).
- ``dedup``: multi-signal semantic duplicate classification (advisory only).
- ``benchmark``: head-to-head benchmarking with a security hard gate.
- ``lifecycle``: verified version staging (never auto-activated).
- ``selection``: explicit activation, deprecation-without-deletion, rollback.
- ``events``: transactional outbox with idempotency, retry and DLQ.
- ``engine``: coordinator facade and summary/outbox read models.
"""

from engines.tool_intelligence.benchmark import ToolBenchmarkEngine
from engines.tool_intelligence.capability import CapabilityDetector
from engines.tool_intelligence.dedup import SemanticDeduplicator
from engines.tool_intelligence.delegation import DELEGATION_PROTOCOL, AgentDelegationService
from engines.tool_intelligence.engine import ToolIntelligenceEngine
from engines.tool_intelligence.events import event_bus
from engines.tool_intelligence.generator import ToolGenerator
from engines.tool_intelligence.harvester import ToolHarvester
from engines.tool_intelligence.lifecycle import ToolLifecycleService
from engines.tool_intelligence.selection import SelectionEngine
from engines.tool_intelligence.verification import CandidateVerifier

__all__ = [
    "AgentDelegationService",
    "CapabilityDetector",
    "CandidateVerifier",
    "DELEGATION_PROTOCOL",
    "SelectionEngine",
    "SemanticDeduplicator",
    "ToolBenchmarkEngine",
    "ToolGenerator",
    "ToolHarvester",
    "ToolIntelligenceEngine",
    "ToolLifecycleService",
    "event_bus",
]
