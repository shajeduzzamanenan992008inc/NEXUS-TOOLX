"""Mission 29 evidence run: process all 296 REA Temporary tools through the
autonomous mission system and record real classification counts.

Runs against a throwaway SQLite database (no production data touched).
Writes results to scratchpad/mission29_evidence.json for the final reports.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections import Counter

_TMP = tempfile.mkdtemp(prefix="nx_m29_ev_")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP + '/evidence.db'}"
os.environ["JWT_SECRET"] = "evidence-secret-key-at-least-32-chars-long!"
os.environ["ENCRYPTION_KEY"] = "evidence-encryption-key-for-fernet-12345"
os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import reset_settings_cache  # noqa: E402

reset_settings_cache()

from sqlalchemy import select, func  # noqa: E402

from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin  # noqa: E402
from models.capability_profiles.defaults import seed_default_providers  # noqa: E402
from registry.metadata.re_tools import seed_re_tools  # noqa: E402
from storage.database import init_db, session_scope  # noqa: E402
from storage.models import (  # noqa: E402
    AutonomousMissionTask,
    ModelProvider,
    ToolRegistryRecord,
)
from core.types import Principal, UserRole  # noqa: E402
from engines.autonomous.missions import AutonomousMissionService  # noqa: E402
from engines.autonomous.providers import ProviderCoordinator  # noqa: E402
import engines.reverse_engineering.catalog as _catalog_mod  # noqa: E402
from engines.reverse_engineering.catalog import provider_status_map as _real_probe  # noqa: E402

_cached_probe: dict | None = None
def _fast_probe() -> dict:
    global _cached_probe
    if _cached_probe is None:
        _cached_probe = _real_probe()
    return _cached_probe

init_db()

with session_scope() as db:
    tenant = ensure_default_tenant_and_bootstrap_admin(db)
    seed_re_tools(db, tenant.id)
    seed_default_providers(db, tenant.id)
    tenant_id = tenant.id
    admin = "evidence-runner"

principal = Principal(
    tenant_id=tenant_id,
    actor_id=admin,
    actor_type="user",
    role=UserRole.ADMIN,
    email="evidence@nexus.local",
    scopes=[],
    project_id=None,
)

service = AutonomousMissionService(provider_probe=_fast_probe)
providers = ProviderCoordinator()

evidence: dict = {"tenant": tenant.slug, "providers": [], "classifications": {}, "sample_tasks": []}

with session_scope() as db:
    inv = providers.inventory(db, tenant_id=tenant_id)
    evidence["providers"] = inv
    live = [p for p in inv if p["available"]]
    evidence["providers_live_available"] = len(live)
    evidence["providers_total"] = len(inv)
    evidence["providers_deterministic_non_llm"] = [
        p["name"] for p in inv if p["deterministic_fallback_available"]
    ]

    # Registry baseline
    scopes = Counter(
        db.scalars(
            select(ToolRegistryRecord.registry_scope).where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.is_benchmark.is_(False),
            )
        )
    )
    evidence["registry_baseline"] = dict(scopes)
    re_temp = db.scalar(
        select(func.count(ToolRegistryRecord.id)).where(
            ToolRegistryRecord.tenant_id == tenant_id,
            ToolRegistryRecord.namespace == "nexus.re",
            ToolRegistryRecord.registry_scope == "temporary",
            ToolRegistryRecord.is_benchmark.is_(False),
        )
    )
    evidence["rea_temporary_tools"] = int(re_temp or 0)
    re_global = db.scalar(
        select(func.count(ToolRegistryRecord.id)).where(
            ToolRegistryRecord.tenant_id == tenant_id,
            ToolRegistryRecord.namespace == "nexus.re",
            ToolRegistryRecord.registry_scope == "global",
        )
    )
    evidence["rea_global_tools"] = int(re_global or 0)

    mission = service.create_mission(
        db,
        principal=principal,
        mission_type="rea_temporary_recovery",
        objective="Mission 29 evidence run: classify all REA Temporary tools with honest, reproducible gates.",
    )
    evidence["mission_id"] = mission.id

    executed = service.run_mission(db, principal=principal, mission_id=mission.id)
    evidence["mission_status"] = executed.status

    tasks = list(
        db.scalars(
            select(AutonomousMissionTask).where(AutonomousMissionTask.mission_id == mission.id)
        )
    )
    cls = Counter(t.classification for t in tasks if t.classification)
    evidence["classifications"] = dict(sorted(cls.items()))
    evidence["total_tasks"] = len(tasks)
    evidence["completed"] = len([t for t in tasks if t.status == "completed"])
    evidence["failed"] = len([t for t in tasks if t.status == "failed"])
    delegated = [t for t in tasks if (t.evidence or {}).get("delegation_id")]
    evidence["delegation_records"] = len(delegated)

    # Registry after run: must be unchanged (mission is evidence-only).
    scopes_after = Counter(
        db.scalars(
            select(ToolRegistryRecord.registry_scope).where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.is_benchmark.is_(False),
            )
        )
    )
    evidence["registry_after_run"] = dict(scopes_after)
    evidence["registry_scope_mutated_by_mission"] = scopes_after != scopes

    # Sample one task per classification for the report.
    seen: set[str] = set()
    for t in tasks:
        key = t.classification
        if key in seen:
            continue
        seen.add(key)
        ev = dict(t.evidence or {})
        ev["tool"] = t.original_tool_id
        evidence["sample_tasks"].append(ev)

    evidence["summary"] = executed.summary

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scratchpad", "mission29_evidence.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(os.path.normpath(out), "w", encoding="utf-8") as fh:
    json.dump(evidence, fh, indent=2, default=str)

print(json.dumps({k: v for k, v in evidence.items() if k != "sample_tasks" and k != "providers"}, indent=2, default=str))
print("Wrote", os.path.normpath(out))
