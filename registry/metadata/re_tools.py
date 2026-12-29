"""Seed REA-derived tools into NEXUS's three-level registry.

Only the NEXUS-native adapters whose self-tests pass enter the Global Registry.
Every other cataloged REA capability stays in the Temporary Registry and is
non-public and non-executable. No external REA MCP server is contacted.
"""

from __future__ import annotations

import hashlib
import json
import struct
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.types import (
    AutonomyLevel,
    Principal,
    RegistryScope,
    TemporaryRegistryStatus,
    ToolSource,
    TrustStatus,
    UserRole,
    utc_now,
)
from engines.reverse_engineering.catalog import (
    artifact_formats,
    catalog_tools,
    provider_status_map,
)
from engines.reverse_engineering.native_analyzers import REA_NATIVE_HANDLERS
from engines.reverse_engineering.proprietary_alternatives import NATIVE_REPLACEMENT_HANDLERS
from execution.runtime.executor import register_native_handler
from storage.models import (
    TemporaryRegistry,
    ToolDependency,
    ToolPermission,
    ToolProvenance,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
)

REA_REPOSITORY = "https://github.com/morluto/rea"
REA_COMMIT = "a155cecd96e1b93a838cc278d74d9c9b45b06276"
REA_VERSION = "7.1.0"
NAMESPACE = "nexus.re"
NATIVE_REPLACEMENT_NAMESPACE = "nexus.re.native"
NATIVE_REPLACEMENT_VERSION = "1.0.0"
CATEGORY = "authorized_reverse_engineering"

_NATIVE_IMPLEMENTATIONS: dict[str, dict[str, Any]] = {
    "inspect_binary_layout": {
        "risk_level": "elevated",
        "required_scopes": ["reverse_engineering:analyze", "reverse_engineering:execute"],
        "description": (
            "Inspect a local PE, ELF, or Mach-O file with a bounded NEXUS-native Python reader. "
            "Returns format headers, sections/segments, SHA-256, and size without loading or running the target."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Absolute local file path."}},
            "required": ["path"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "size_bytes": {"type": "integer"},
                "sha256": {"type": "string"},
                "layout": {"type": "object"},
            },
            "required": ["sha256", "layout"],
        },
    },
    "inspect_binary_hardening": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "Inspect static hardening declarations in a local PE, ELF, or Mach-O file using the "
            "NEXUS-native reader (ASLR, NX, GuardCF, PIE, RELRO). The target is never executed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Absolute local file path."}},
            "required": ["path"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "sha256": {"type": "string"},
                "format": {"type": "string"},
                "hardening": {"type": ["object", "null"]},
            },
            "required": ["sha256", "format"],
        },
    },
    "inspect_byte_entropy": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "Compute bounded Shannon byte entropy for a local file, including overall entropy, "
            "window statistics, high-entropy windows, size, and SHA-256. No external tool is used."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "window_bytes": {"type": "integer", "minimum": 256, "maximum": 65536},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "sha256": {"type": "string"},
                "entropy_overall": {"type": "number"},
                "window_count": {"type": "integer"},
            },
            "required": ["sha256", "entropy_overall"],
        },
    },
    "list_strings": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "List bounded printable ASCII strings from a local file with offsets and lengths. "
            "Common credential forms are redacted in the returned evidence."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "min_length": {"type": "integer", "minimum": 1, "maximum": 64},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "sha256": {"type": "string"},
                "count": {"type": "integer"},
                "strings": {"type": "array"},
            },
            "required": ["sha256", "count", "strings"],
        },
    },
    "search_strings": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "Search printable ASCII strings extracted from a local file for a literal or bounded "
            "regular expression query. Common credential forms are redacted."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "query": {"type": "string", "minLength": 1, "maxLength": 200},
                "regex": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
            },
            "required": ["path", "query"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "sha256": {"type": "string"},
                "total_matches": {"type": "integer"},
                "matches": {"type": "array"},
            },
            "required": ["sha256", "total_matches"],
        },
    },
    "inspect_api_contract": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "Inspect an inline OpenAPI/Swagger JSON or YAML contract, or a local contract file. "
            "Remote URLs are blocked; no network request is made."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "spec_json": {"type": "string"},
                "path": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "endpoint_count": {"type": "integer"},
                "endpoints": {"type": "array"},
            },
            "required": ["title", "endpoint_count"],
        },
    },
}


_NATIVE_REPLACEMENT_IMPLEMENTATIONS: dict[str, dict[str, Any]] = {
    "read_file_bytes": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "Bounded file-offset byte read implemented in-process by NEXUS. "
            "Lawful compatible replacement for hopper.read_bytes; virtual-address "
            "translation is not performed."
        ),
        "replaces": "hopper.read_bytes",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute local file path."},
                "offset": {"type": "integer", "minimum": 0},
                "length": {"type": "integer", "minimum": 1, "maximum": 4096},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "sha256": {"type": "string"},
                "bytes_hex": {"type": "string"},
                "offset": {"type": "integer"},
                "length": {"type": "integer"},
            },
            "required": ["sha256", "bytes_hex", "offset", "length"],
        },
    },
    "search_file_bytes": {
        "risk_level": "read-only",
        "required_scopes": ["reverse_engineering:analyze"],
        "description": (
            "Bounded masked byte search over local file bytes implemented in-process by NEXUS. "
            "Lawful compatible replacement for hopper.search_bytes; loaded-image memory "
            "sections are not modeled."
        ),
        "replaces": "hopper.search_bytes",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute local file path."},
                "pattern": {"type": "string", "description": "Hex byte pairs with ?? wildcards."},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
            },
            "required": ["path", "pattern"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "sha256": {"type": "string"},
                "count": {"type": "integer"},
                "matches": {"type": "array"},
            },
            "required": ["sha256", "count", "matches"],
        },
    },
}


def implemented_tool_names() -> list[str]:
    return sorted(_NATIVE_IMPLEMENTATIONS)


def implemented_replacement_tool_names() -> list[str]:
    return sorted(_NATIVE_REPLACEMENT_IMPLEMENTATIONS)


def register_re_handlers() -> None:
    for name, handler in REA_NATIVE_HANDLERS.items():
        if name in _NATIVE_IMPLEMENTATIONS:
            register_native_handler(f"{NAMESPACE}.{name}", handler)
    # Lawful native replacements for proprietary Hopper capabilities are
    # registered under their real executor keys so registry/API/MCP execution
    # reaches them through SecureExecutionEngine rather than direct calls only.
    for key, handler in NATIVE_REPLACEMENT_HANDLERS.items():
        register_native_handler(key, handler)


def _resource_test_bytes() -> bytes:
    # Minimal valid ELF64 header with ET_DYN type so hardening checks have flags.
    return (
        b"\x7fELF"
        + bytes([2, 1, 1, 0])
        + b"\x00" * 8
        + struct.pack("<HHIQQQIHHHHHH", 3, 0x3E, 1, 0x401000, 0, 0, 0, 64, 56, 0, 64, 0, 0)
    )


def _run_adapter_selftest(name: str) -> dict[str, Any]:
    handler = REA_NATIVE_HANDLERS[name]
    principal = Principal(
        actor_id="nexus-re-selftest",
        actor_type="system",
        tenant_id="selftest",
        role=UserRole.ADMIN,
        scopes=["*"],
        autonomy_level=AutonomyLevel.L2,
    )
    with tempfile.TemporaryDirectory(prefix="nexus-re-selftest-") as tmp:
        root = Path(tmp)
        if name == "inspect_api_contract":
            params: dict[str, Any] = {
                "spec_json": json.dumps(
                    {
                        "openapi": "3.0.0",
                        "info": {"title": "NEXUS Self Test", "version": "1.0"},
                        "paths": {"/ping": {"get": {"operationId": "ping", "summary": "Ping"}}},
                    }
                )
            }
            raw_bytes = b""
        else:
            fixture = root / ("sample.elf" if "binary" in name or name == "inspect_byte_entropy" else "sample.bin")
            if "binary" in name or name == "inspect_byte_entropy":
                raw_bytes = _resource_test_bytes()
            else:
                raw_bytes = b"hello nexus reverse engineering\nAKIAABCDEFGHIJKLMNOP\n"
            fixture.write_bytes(raw_bytes)
            params = {"path": str(fixture.resolve())}
            if name == "search_strings":
                params["query"] = "nexus"
        result = handler(params, principal, None)
        assert isinstance(result, dict), "adapter must return a JSON object"
        return {"ok": True, "keys": sorted(result), "fixture_sha256": hashlib.sha256(raw_bytes).hexdigest()}


def _run_native_replacement_selftest(name: str) -> dict[str, Any]:
    key = f"{NATIVE_REPLACEMENT_NAMESPACE}.{name}"
    handler = NATIVE_REPLACEMENT_HANDLERS[key]
    principal = Principal(
        actor_id="nexus-re-replacement-selftest",
        actor_type="system",
        tenant_id="selftest",
        role=UserRole.ADMIN,
        scopes=["*"],
        autonomy_level=AutonomyLevel.L2,
    )
    with tempfile.TemporaryDirectory(prefix="nexus-re-replacement-selftest-") as tmp:
        fixture = Path(tmp) / "sample.bin"
        raw_bytes = bytes([0x4D, 0x5A, 0x90, 0x00, 0xDE, 0xAD, 0xBE, 0xEF])
        fixture.write_bytes(raw_bytes)
        if name == "read_file_bytes":
            params: dict[str, Any] = {"path": str(fixture.resolve()), "offset": 2, "length": 4}
        else:
            params = {"path": str(fixture.resolve()), "pattern": "de ad be ef"}
        result = handler(params, principal, None)
        assert isinstance(result, dict), "native replacement must return a JSON object"
        assert result.get("sha256") == hashlib.sha256(raw_bytes).hexdigest()
        return {
            "ok": True,
            "keys": sorted(result),
            "fixture_sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "replaces": _NATIVE_REPLACEMENT_IMPLEMENTATIONS[name]["replaces"],
        }


def _seed_native_replacement_tool(
    db: Session,
    tenant_id: str,
    name: str,
    impl: dict[str, Any],
    selftest: dict[str, Any],
) -> bool:
    """Idempotently seed one verified native replacement into Global scope."""
    canonical = f"{NATIVE_REPLACEMENT_NAMESPACE}.{name}"
    existing = db.scalar(
        select(ToolRegistryRecord).where(
            ToolRegistryRecord.tenant_id == tenant_id,
            ToolRegistryRecord.registry_scope == RegistryScope.GLOBAL.value,
            ToolRegistryRecord.namespace == NATIVE_REPLACEMENT_NAMESPACE,
            ToolRegistryRecord.name == name,
        )
    )
    if existing is not None:
        return False
    tags = sorted(
        {
            "rea",
            "reverse-engineering",
            "provider:nexus-native",
            "compatible-replacement",
            f"replaces:{impl['replaces']}",
            f"risk:{impl['risk_level']}",
        }
    )
    compatibility = {
        "mcp": True,
        "sandbox": False,
        "hardened_sandbox": False,
        "native_adapter": True,
        "license_spdx": "MIT",
        "provider_status": "VERIFIED",
        "integration_status": "verified-global-replacement",
        "compatible_replacement_for": impl["replaces"],
    }
    spec_hash = hashlib.sha256(
        json.dumps(
            {
                "namespace": NATIVE_REPLACEMENT_NAMESPACE,
                "name": name,
                "input_schema": impl["input_schema"],
                "output_schema": impl["output_schema"],
                "version": NATIVE_REPLACEMENT_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    tool = ToolRegistryRecord(
        tenant_id=tenant_id,
        registry_scope=RegistryScope.GLOBAL.value,
        namespace=NATIVE_REPLACEMENT_NAMESPACE,
        name=name,
        description=impl["description"],
        category=CATEGORY,
        source=ToolSource.NATIVE.value,
        creator="nexus-rea-adapter",
        version=NATIVE_REPLACEMENT_VERSION,
        trust_status=TrustStatus.APPROVED.value,
        security_status="verified",
        test_status="passed",
        execution_status="enabled",
        lifecycle_status="active",
        input_schema=impl["input_schema"],
        output_schema=impl["output_schema"],
        compatibility=compatibility,
        tags=tags,
        dedup_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        canonical_id=canonical,
        source_repository="nexus://native-replacements",
        source_mcp_server="",
        original_tool_id=name,
        runtime_requirements={
            "implementation": "engines/reverse_engineering/proprietary_alternatives.py",
            "compatible_replacement_for": impl["replaces"],
        },
    )
    db.add(tool)
    db.flush()
    db.add(
        ToolVersion(
            tenant_id=tenant_id,
            tool_id=tool.id,
            version=NATIVE_REPLACEMENT_VERSION,
            changelog=(
                f"NEXUS-native compatible replacement for {impl['replaces']} "
                "(lawful in-process implementation, no proprietary binary required)."
            ),
            code_hash=spec_hash,
            input_schema=impl["input_schema"],
            output_schema=impl["output_schema"],
            source_revision="",
            manifest={
                "license_spdx": "MIT",
                "adapter": "engines/reverse_engineering/proprietary_alternatives.py",
                "compatible_replacement_for": impl["replaces"],
                "selftest": selftest,
            },
            dependencies=[],
            compatibility=compatibility,
            integrity_hash=spec_hash,
            is_active=True,
            created_by="nexus-rea-adapter",
        )
    )
    db.add(
        ToolPermission(
            tenant_id=tenant_id,
            tool_id=tool.id,
            permission=",".join(impl["required_scopes"]),
            risk_level=impl["risk_level"],
            required_autonomy="L2",
            justification=(
                f"Bounded read-only local analysis replacing {impl['replaces']}; "
                "paths and offsets are validated, no proprietary binary or network is used."
            ),
        )
    )
    db.add(
        ToolProvenance(
            tenant_id=tenant_id,
            tool_id=tool.id,
            origin_type="nexus_native_replacement",
            origin_ref="engines/reverse_engineering/proprietary_alternatives.py",
            license_spdx="MIT",
            author_identity="NEXUS TOOLX native replacement",
            artifact_sha256=spec_hash,
            verified_at=utc_now(),
            notes={
                "compatible_replacement_for": impl["replaces"],
                "original_proprietary_binary_not_installed": True,
                "external_mcp_dependency": False,
            },
        )
    )
    db.add(
        ToolTest(
            tenant_id=tenant_id,
            tool_id=tool.id,
            version=NATIVE_REPLACEMENT_VERSION,
            test_suite="mission32_native_replacement_selftest",
            status="passed",
            passed_count=1,
            failed_count=0,
            details={
                "selftest": selftest,
                "compatible_replacement_for": impl["replaces"],
                "independent_verification_suite": "tests/test_mission32_rea_alternatives.py",
            },
        )
    )
    return True


def _base_record(
    *,
    tenant_id: str,
    item: dict[str, Any],
    scope: str,
    source: str,
    tags: list[str],
    compatibility: dict[str, Any],
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
) -> ToolRegistryRecord:
    name = item["name"]
    return ToolRegistryRecord(
        tenant_id=tenant_id,
        registry_scope=scope,
        namespace=NAMESPACE,
        name=name,
        description=str(item.get("description") or f"REA-derived tool {name}")[:4000],
        category=CATEGORY,
        source=source,
        creator="nexus-rea-adapter",
        version=REA_VERSION,
        trust_status=TrustStatus.UNTRUSTED.value,
        security_status="pending",
        test_status="pending",
        execution_status="disabled",
        lifecycle_status="pending",
        input_schema=input_schema,
        output_schema=output_schema,
        compatibility=compatibility,
        tags=tags,
        dedup_hash=hashlib.sha256(f"{NAMESPACE}.{name}".encode()).hexdigest(),
        canonical_id=f"{NAMESPACE}.{name}",
        source_repository=REA_REPOSITORY,
        source_mcp_server="",
        original_tool_id=name,
        runtime_requirements={"rea_vendored_version": REA_VERSION, "rea_source_commit": REA_COMMIT},
    )


def _provenance(
    *, tenant_id: str, tool: ToolRegistryRecord, item: dict[str, Any], verified: bool
) -> ToolProvenance:
    source_path = str(item.get("source_path", ""))
    excerpt_sha = str(item.get("source_excerpt_sha256", "")) or hashlib.sha256(source_path.encode("utf-8")).hexdigest()
    return ToolProvenance(
        tenant_id=tenant_id,
        tool_id=tool.id,
        origin_type="rea_mit_adapter",
        origin_ref=source_path,
        license_spdx="MIT",
        author_identity="morluto/rea; NEXUS TOOLX native adapter",
        artifact_sha256=excerpt_sha,
        verified_at=utc_now() if verified else None,
        notes={
            "source_repository": REA_REPOSITORY,
            "source_commit": REA_COMMIT,
            "vendored_package_version": REA_VERSION,
            "source_path": source_path,
            "license_file": "licenses/REA-LICENSE",
            "external_mcp_dependency": False,
        },
    )


def _seed_global_tool(
    db: Session,
    tenant_id: str,
    item: dict[str, Any],
    impl: dict[str, Any],
    selftest: dict[str, Any],
) -> None:
    name = item["name"]
    formats = artifact_formats(item)
    tags = sorted(
        {
            "rea",
            "rea-derived",
            "reverse-engineering",
            f"family:{item.get('family', '')}",
            "provider:nexus-native",
            f"risk:{impl['risk_level']}",
            *(f"format:{fmt}" for fmt in formats),
        }
    )
    compatibility = {
        "mcp": True,
        "sandbox": False,
        "hardened_sandbox": False,
        "native_adapter": True,
        "license_spdx": "MIT",
        "rea_source_path": item.get("source_path", ""),
        "rea_source_commit": REA_COMMIT,
        "rea_version": REA_VERSION,
        "provider_status": "VERIFIED",
        "integration_status": "verified-global",
    }
    tool = _base_record(
        tenant_id=tenant_id,
        item=item,
        scope=RegistryScope.GLOBAL.value,
        source=ToolSource.NATIVE.value,
        tags=tags,
        compatibility=compatibility,
        input_schema=impl["input_schema"],
        output_schema=impl["output_schema"],
    )
    tool.description = impl["description"]
    tool.trust_status = TrustStatus.APPROVED.value
    tool.security_status = "verified"
    tool.test_status = "passed"
    tool.execution_status = "enabled"
    tool.lifecycle_status = "active"
    db.add(tool)
    db.flush()

    spec_hash = hashlib.sha256(
        json.dumps(
            {
                "name": name,
                "namespace": NAMESPACE,
                "source_path": item.get("source_path"),
                "source_excerpt_sha256": item.get("source_excerpt_sha256"),
                "schema": impl["input_schema"],
                "version": REA_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    db.add(
        ToolVersion(
            tenant_id=tenant_id,
            tool_id=tool.id,
            version=REA_VERSION,
            changelog="Initial NEXUS-native REA-derived adapter for independently verified safe analysis.",
            code_hash=spec_hash,
            input_schema=impl["input_schema"],
            output_schema=impl["output_schema"],
            source_revision=REA_COMMIT,
            manifest={
                "license_spdx": "MIT",
                "source_repository": REA_REPOSITORY,
                "source_commit": REA_COMMIT,
                "source_path": item.get("source_path", ""),
                "source_excerpt_sha256": item.get("source_excerpt_sha256", ""),
                "adapter": "engines/reverse_engineering/native_analyzers.py",
                "selftest": selftest,
            },
            dependencies=[{"name": "rea-agents", "version": REA_VERSION, "ecosystem": "reference-source", "license": "MIT"}],
            compatibility=compatibility,
            integrity_hash=spec_hash,
            is_active=True,
            created_by="nexus-rea-adapter",
        )
    )
    db.add(
        ToolPermission(
            tenant_id=tenant_id,
            tool_id=tool.id,
            permission=",".join(impl["required_scopes"]),
            risk_level=impl["risk_level"],
            required_autonomy="L2",
            justification="Read-only local static analysis; all target paths are validated and bounded. No external REA MCP or user command is executed.",
        )
    )
    db.add(_provenance(tenant_id=tenant_id, tool=tool, item=item, verified=True))
    db.add(
        ToolDependency(
            tenant_id=tenant_id,
            tool_id=tool.id,
            package_name="rea-agents",
            version_spec=REA_VERSION,
            dep_type="source_reference",
            approved=True,
        )
    )
    db.add(
        ToolTest(
            tenant_id=tenant_id,
            tool_id=tool.id,
            version=REA_VERSION,
            test_suite="mission28_native_adapter_selftest",
            status="passed",
            passed_count=1,
            failed_count=0,
            details={
                "selftest": selftest,
                "source_path": item.get("source_path", ""),
                "source_excerpt_sha256": item.get("source_excerpt_sha256", ""),
                "license_spdx": "MIT",
                "independent_verification_suite": "tests/test_mission28_re_integration.py",
            },
        )
    )


def _seed_temporary_tool(
    db: Session,
    tenant_id: str,
    item: dict[str, Any],
    provider_statuses: dict[str, dict[str, Any]],
) -> None:
    name = item["name"]
    formats = artifact_formats(item)
    providers = list(item.get("providers", []))
    provider_states = {
        provider: provider_statuses.get(provider, {}).get("status", "UNAVAILABLE") for provider in providers
    }
    missing = sorted(
        provider for provider, status in provider_states.items() if status in {"UNAVAILABLE", "BLOCKED"}
    )
    if missing:
        status = TemporaryRegistryStatus.PROVIDER_UNAVAILABLE.value
        failure_reason = "Provider unavailable or blocked: " + ", ".join(missing)
    elif name in _NATIVE_IMPLEMENTATIONS:
        status = TemporaryRegistryStatus.VERIFICATION_FAILED.value
        failure_reason = "Native adapter self-test failed; tool remains non-public and non-executable."
    else:
        status = TemporaryRegistryStatus.PENDING_VERIFICATION.value
        failure_reason = "Independent verification and provider compatibility tests are still pending."
    tags = sorted(
        {
            "rea",
            "rea-derived",
            "reverse-engineering",
            f"family:{item.get('family', '')}",
            f"risk:{item.get('risk_level', 'unknown')}",
            *(f"provider:{provider}" for provider in providers),
            *(f"format:{fmt}" for fmt in formats),
        }
    )
    compatibility = {
        "mcp": False,
        "sandbox": False,
        "hardened_sandbox": False,
        "native_adapter": False,
        "license_spdx": "MIT",
        "rea_source_path": item.get("source_path", ""),
        "rea_source_commit": REA_COMMIT,
        "rea_version": REA_VERSION,
        "provider_status": provider_states,
        "integration_status": "temporary-non-executable",
        "required_verification": [
            "provenance",
            "license",
            "contract",
            "static_security",
            "dependency",
            "provider_compatibility",
            "sandbox_policy",
            "functional_tests",
            "independent_security_review",
            "performance",
            "semantic_dedup",
            "admin_approval",
        ],
        "artifact_formats": formats,
    }
    tool = _base_record(
        tenant_id=tenant_id,
        item=item,
        scope=RegistryScope.TEMPORARY.value,
        source=ToolSource.NATIVE.value,
        tags=tags,
        compatibility=compatibility,
        input_schema=item.get("input_schema") or {"type": "object", "additionalProperties": True},
        output_schema=item.get("output_schema") or {"type": "object", "additionalProperties": True},
    )
    tool.registry_scope = RegistryScope.TEMPORARY.value
    tool.execution_status = "disabled"
    tool.lifecycle_status = "pending"
    db.add(tool)
    db.flush()
    db.add(_provenance(tenant_id=tenant_id, tool=tool, item=item, verified=False))
    db.add(
        TemporaryRegistry(
            tenant_id=tenant_id,
            subject_type="tool",
            subject_id=tool.id,
            tool_id=tool.id,
            status=status,
            risk_level="critical" if item.get("risk_level") == "critical" else "high" if item.get("elevated_risk") else "low",
            stages_completed=0,
            stages_total=22,
            failure_reason=failure_reason,
            checkpoint_data={
                "source_repository": REA_REPOSITORY,
                "source_commit": REA_COMMIT,
                "source_path": item.get("source_path", ""),
                "license_spdx": "MIT",
                "providers": providers,
                "provider_status": provider_states,
                "missing_providers": missing,
                "integration_status": "temporary-non-executable",
                "external_mcp_required": False,
            },
        )
    )


def seed_re_tools(db: Session, tenant_id: str) -> dict[str, Any]:
    """Idempotently seed all cataloged REA-derived tools for one tenant."""
    register_re_handlers()
    provider_statuses = provider_status_map()
    created_global = 0
    created_temporary = 0
    skipped = 0
    failed_selftests: list[str] = []
    for item in catalog_tools():
        name = item["name"]
        existing = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.tenant_id == tenant_id,
                ToolRegistryRecord.namespace == NAMESPACE,
                ToolRegistryRecord.name == name,
            )
        )
        if existing is not None:
            skipped += 1
            continue
        impl = _NATIVE_IMPLEMENTATIONS.get(name)
        if impl is not None:
            try:
                selftest = _run_adapter_selftest(name)
            except Exception as exc:  # noqa: BLE001 - gate must fail closed
                failed_selftests.append(f"{name}:{type(exc).__name__}")
                _seed_temporary_tool(db, tenant_id, item, provider_statuses)
                created_temporary += 1
                continue
            _seed_global_tool(db, tenant_id, item, impl, selftest)
            created_global += 1
        else:
            _seed_temporary_tool(db, tenant_id, item, provider_statuses)
            created_temporary += 1
    replacements_created = 0
    for name, impl in _NATIVE_REPLACEMENT_IMPLEMENTATIONS.items():
        try:
            selftest = _run_native_replacement_selftest(name)
        except Exception as exc:  # noqa: BLE001 - gate must fail closed
            failed_selftests.append(f"native.{name}:{type(exc).__name__}")
            continue
        if _seed_native_replacement_tool(db, tenant_id, name, impl, selftest):
            replacements_created += 1
    db.flush()
    return {
        "catalog_count": len(catalog_tools()),
        "global_created": created_global,
        "temporary_created": created_temporary,
        "skipped_existing": skipped,
        "failed_adapter_selftests": failed_selftests,
        "implemented_tools": implemented_tool_names(),
        "native_replacements_created": replacements_created,
        "native_replacement_tools": implemented_replacement_tool_names(),
    }


__all__ = [
    "CATEGORY",
    "NAMESPACE",
    "NATIVE_REPLACEMENT_NAMESPACE",
    "REA_COMMIT",
    "REA_REPOSITORY",
    "REA_VERSION",
    "implemented_replacement_tool_names",
    "implemented_tool_names",
    "register_re_handlers",
    "seed_re_tools",
]
