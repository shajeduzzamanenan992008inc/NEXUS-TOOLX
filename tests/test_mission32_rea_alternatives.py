"""Mission 32 — proprietary REA binary identification and lawful alternatives (B-3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.errors import AuthorizationError, SecurityViolationError, ValidationFailureError
from core.types import AutonomyLevel, Principal, UserRole
from engines.reverse_engineering.catalog import (
    catalog_tools,
    provider_inventory,
    provider_status_map,
)
from engines.reverse_engineering.proprietary_alternatives import (
    NATIVE_REPLACEMENT_HANDLERS,
    PROPRIETARY_PROVIDERS,
    nexus_re_native_read_file_bytes,
    nexus_re_native_search_file_bytes,
    proprietary_binaries_report,
)
from execution.runtime.executor import get_native_handler
from registry.metadata.re_tools import NATIVE_REPLACEMENT_NAMESPACE, register_re_handlers
from storage.database import session_scope
from storage.models import ToolRegistryRecord
from tests._mission30_test_helpers import register


def _principal(scopes: list[str] | None = None, role: UserRole = UserRole.ADMIN) -> Principal:
    return Principal(
        actor_id="re-user",
        actor_type="user",
        tenant_id="re-tenant",
        role=role,
        scopes=scopes if scopes is not None else ["reverse_engineering:analyze"],
        autonomy_level=AutonomyLevel.L2,
    )


def test_exactly_three_proprietary_binaries_identified_with_licensing_and_references():
    report = proprietary_binaries_report()
    assert report["count"] == 3
    assert set(report["binaries"]) == {"ida", "hopper", "jeb"}
    assert PROPRIETARY_PROVIDERS == ("ida", "hopper", "jeb")
    policy = report["policy"].lower()
    assert "authorization" in policy and "no download" in policy

    expected = {
        "ida": {"ida64", "ida", "idat64", "idat"},
        "hopper": {"hopper"},
        "jeb": {"jeb", "jeb_console"},
    }
    for provider, entry in report["binaries"].items():
        assert entry["license_spdx"] == "Proprietary"
        assert set(entry["executables"]) == expected[provider]
        assert entry["required_functionality"]
        assert entry["dependency_references"]["catalog"] == "registry/metadata/rea_tool_catalog.json"
        assert entry["dependency_references"]["contract_sources"]
        assert entry["download_or_install"].startswith("NOT PERFORMED")
        assert entry["catalog_tools"], provider
        assert entry["catalog_tool_count"] == len(entry["catalog_tools"])
        assert entry["current_status"] == "UNAVAILABLE"
        assert entry["available"] is False

    # Catalog tool names are real catalog entries.
    all_names = {tool["name"] for tool in catalog_tools()}
    for entry in report["binaries"].values():
        assert set(entry["catalog_tools"]) <= all_names
    assert report["binaries"]["hopper"]["catalog_tools"] == [
        "address_to_file_offset",
        "read_bytes",
        "search_bytes",
    ]
    assert set(report["binaries"]["jeb"]["catalog_tools"]) == {
        "decompile_jeb_item",
        "inspect_jeb_client",
        "list_jeb_units",
        "open_jeb_project",
    }


def test_provider_inventory_never_reports_proprietary_as_available_or_verified():
    inventory = {item["provider"]: item for item in provider_inventory()}
    statuses = provider_status_map()
    for provider in PROPRIETARY_PROVIDERS:
        item = inventory[provider]
        assert item["status"] == "UNAVAILABLE", provider
        assert item["available"] is False, provider
        assert item["executable"] is None, provider
        assert item["license_spdx"] == "Proprietary"
        assert statuses[provider]["status"] == "UNAVAILABLE"
    # No cataloged binary-dependent tool is reported verified for missing proprietary providers.
    for tool in catalog_tools():
        providers = tool.get("providers") or []
        if not providers or not all(p == "nexus-native" for p in providers):
            states = [statuses.get(p, {}).get("status", "UNAVAILABLE") for p in providers]
            assert "VERIFIED" not in states or any(p == "nexus-native" for p in providers)


def test_compatible_native_replacements_read_and_search_bytes(tmp_path: Path):
    sample = tmp_path / "sample.bin"
    payload = bytes([0x4D, 0x5A, 0x90, 0x00, 0xDE, 0xAD, 0xBE, 0xEF, 0x41, 0x42])
    sample.write_bytes(payload)

    read_result = nexus_re_native_read_file_bytes(
        {"path": str(sample), "offset": 2, "length": 4}, _principal(), None
    )
    assert read_result["bytes_hex"] == payload[2:6].hex()
    assert read_result["offset"] == 2
    assert read_result["length"] == 4
    assert read_result["replacement_for"] == "hopper.read_bytes"
    assert read_result["sha256"]

    search_result = nexus_re_native_search_file_bytes(
        {"path": str(sample), "pattern": "de ad be ef"}, _principal(), None
    )
    assert search_result["count"] == 1
    assert search_result["matches"][0]["offset"] == 4
    assert search_result["replacement_for"] == "hopper.search_bytes"

    wildcard_result = nexus_re_native_search_file_bytes(
        {"path": str(sample), "pattern": "4d 5a ?? 00"}, _principal(), None
    )
    assert wildcard_result["count"] == 1
    assert wildcard_result["matches"][0]["offset"] == 0

    unknown_result = nexus_re_native_search_file_bytes(
        {"path": str(sample), "pattern": "ff ff ff"}, _principal(), None
    )
    assert unknown_result["count"] == 0

    assert set(NATIVE_REPLACEMENT_HANDLERS) == {
        "nexus.re.native.read_file_bytes",
        "nexus.re.native.search_file_bytes",
    }


def test_native_replacements_enforce_scope_bounds_and_safe_paths(tmp_path: Path):
    sample = tmp_path / "safe.bin"
    sample.write_bytes(b"AAAA")
    # Missing required scope is denied.
    with pytest.raises(AuthorizationError):
        nexus_re_native_read_file_bytes(
            {"path": str(sample)}, _principal(scopes=[], role=UserRole.MEMBER), None
        )
    # URL targets are rejected; relative paths and traversal are rejected.
    with pytest.raises(SecurityViolationError):
        nexus_re_native_read_file_bytes({"path": "https://example.invalid/a.bin"}, _principal(), None)
    with pytest.raises(SecurityViolationError):
        nexus_re_native_read_file_bytes({"path": "relative.bin"}, _principal(), None)
    with pytest.raises(SecurityViolationError):
        nexus_re_native_read_file_bytes({"path": str(tmp_path / ".." / "safe.bin")}, _principal(), None)
    # Out-of-range parameters and invalid patterns are rejected.
    with pytest.raises(ValidationFailureError):
        nexus_re_native_read_file_bytes({"path": str(sample), "length": 999999}, _principal(), None)
    with pytest.raises(ValidationFailureError):
        nexus_re_native_read_file_bytes({"path": str(sample), "offset": -1}, _principal(), None)
    with pytest.raises(ValidationFailureError):
        nexus_re_native_search_file_bytes({"path": str(sample), "pattern": "zz"}, _principal(), None)
    with pytest.raises(ValidationFailureError):
        nexus_re_native_search_file_bytes({"path": str(sample), "pattern": "?? ??"}, _principal(), None)


def test_unsupported_capabilities_are_explicit_and_not_claimed_implemented():
    report = proprietary_binaries_report()
    unsupported = report["explicitly_unsupported"]
    for name in (
        "hopper.address_to_file_offset",
        "jeb.decompile_jeb_item",
        "jeb.open_jeb_project",
        "jeb.list_jeb_units",
        "jeb.inspect_jeb_client",
        "ida.search_guidance",
        "ida.read_guidance_section",
    ):
        assert name in unsupported
        assert unsupported[name]
    # The report makes no claim that proprietary binaries are installed or usable.
    serialized = json.dumps(report).lower()
    assert "downloaded" not in serialized or "not performed" in serialized
    assert all(entry["available"] is False for entry in report["binaries"].values())


def test_native_replacements_are_registered_seeded_and_executable_via_api(
    client: TestClient, tmp_path: Path
):
    admin, _ = register(client, "m32-rea-exec", "admin@m32-rea-exec.example")

    # Executor wiring is real: every exported handler resolves through the runtime.
    register_re_handlers()
    for key in NATIVE_REPLACEMENT_HANDLERS:
        assert get_native_handler(key) is NATIVE_REPLACEMENT_HANDLERS[key]

    # The provider API surfaces the honest proprietary-binary report.
    providers = client.get("/api/v1/reverse-engineering/providers", headers=admin)
    assert providers.status_code == 200, providers.text
    alternatives = providers.json()["proprietary_alternatives"]
    assert alternatives["count"] == 3
    assert set(alternatives["binaries"]) == {"ida", "hopper", "jeb"}
    assert "hopper.address_to_file_offset" in alternatives["explicitly_unsupported"]

    sample = tmp_path / "replacement.bin"
    payload = bytes([0x4D, 0x5A, 0x90, 0x00, 0xDE, 0xAD, 0xBE, 0xEF, 0x41, 0x42])
    sample.write_bytes(payload)

    with session_scope() as db:
        tools = {
            tool.name: tool
            for tool in db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == NATIVE_REPLACEMENT_NAMESPACE,
                    ToolRegistryRecord.registry_scope == "global",
                )
            )
        }
    assert set(tools) == {"read_file_bytes", "search_file_bytes"}
    for tool in tools.values():
        assert tool.trust_status == "APPROVED"
        assert tool.execution_status == "enabled"
        assert tool.source == "native"
        assert tool.compatibility["compatible_replacement_for"] in {
            "hopper.read_bytes",
            "hopper.search_bytes",
        }

    read_resp = client.post(
        f"/api/v1/tools/{tools['read_file_bytes'].id}/execute",
        headers=admin,
        json={"params": {"path": str(sample.resolve()), "offset": 2, "length": 4}},
    )
    assert read_resp.status_code == 200, read_resp.text
    read_body = read_resp.json()
    assert read_body["status"] == "success", read_body
    assert read_body["sandbox_mode"] == "native_trusted"
    assert read_body["output"]["bytes_hex"] == payload[2:6].hex()
    assert read_body["output"]["replacement_for"] == "hopper.read_bytes"

    search_resp = client.post(
        f"/api/v1/tools/{tools['search_file_bytes'].id}/execute",
        headers=admin,
        json={"params": {"path": str(sample.resolve()), "pattern": "de ad be ef"}},
    )
    assert search_resp.status_code == 200, search_resp.text
    search_body = search_resp.json()
    assert search_body["status"] == "success", search_body
    assert search_body["output"]["count"] == 1
    assert search_body["output"]["matches"][0]["offset"] == 4
    assert search_body["output"]["replacement_for"] == "hopper.search_bytes"
