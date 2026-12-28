"""Mission 28 REA-derived native reverse-engineering integration tests."""

from __future__ import annotations

import asyncio
import hashlib
import json
import struct
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from actions.rea_mcp_client import REAMCPClient
from engines.reverse_engineering.catalog import (
    PROVIDER_DEFINITIONS,
    artifact_formats,
    catalog_tools,
    load_catalog,
    probe_provider,
    provider_inventory,
    search_catalog,
)
from engines.reverse_engineering.native_analyzers import redact_secret_text
from integrations.mcp_server import bootstrap_runtime_data, create_mcp_server
from registry.metadata.re_tools import REA_COMMIT, implemented_tool_names, seed_re_tools
from storage.database import session_scope
from storage.models import (
    AuditEvent,
    TemporaryRegistry,
    ToolExecution,
    ToolProvenance,
    ToolRegistryRecord,
    ToolTest,
    ToolVersion,
)

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password


def _register(client: TestClient, tenant: str, email: str, role: str = "admin") -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "tenant_slug": tenant,
            "email": email,
            "display_name": email,
            "password": PASSWORD,
            "role": role,
        },
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _elf_bytes() -> bytes:
    return (
        b"\x7fELF"
        + bytes([2, 1, 1, 0])
        + b"\x00" * 8
        + struct.pack("<HHIQQQIHHHHHH", 3, 0x3E, 1, 0x401000, 0, 0, 0, 64, 56, 0, 64, 0, 0)
    )


def _tool_by_canonical(db: Any, name: str) -> ToolRegistryRecord:
    tool = db.scalar(
        select(ToolRegistryRecord).where(
            ToolRegistryRecord.canonical_id == f"nexus.re.{name}",
            ToolRegistryRecord.registry_scope == "global",
        )
    )
    assert tool is not None, name
    return tool


def test_catalog_matches_vendored_source_contracts():
    catalog = load_catalog()
    tools = catalog_tools()
    assert catalog["source_contract_count"] == len(tools) == 302
    assert catalog["snapshot_only_count"] == 0
    assert set(catalog["source_only_names"]) == {
        "audit_residual_unknowns",
        "investigate_feature",
        "prepare_bounded_process_capture",
        "trace_crash",
    }
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names))
    assert "analyze_function" in names and "inspect_binary_layout" in names
    assert "execute_rizin_command" in names and "inspect_apk_signature" in names
    for tool in tools:
        assert tool["canonical_tool_id"] == f"nexus.re.{tool['name']}"
        assert tool["license_spdx"] == "MIT"
        assert tool["source_commit"] == REA_COMMIT
        assert Path(tool["source_path"]).exists(), tool["source_path"]
        assert tool["description"] and len(tool["description"]) > 10
        assert tool["risk_level"] in {"read-only", "elevated", "critical"}
        assert tool["providers"]
        assert artifact_formats(tool)
    risky = next(tool for tool in tools if tool["name"] == "execute_rizin_command")
    assert risky["risk_level"] == "critical"
    assert risky["destructive"] is True
    assert "reverse_engineering:execute" in risky["required_permissions"]


def test_external_rea_mcp_client_is_deprecated_and_never_spawns(monkeypatch: pytest.MonkeyPatch):
    def _forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("No subprocess may be spawned by the deprecated REA client")

    monkeypatch.setattr("subprocess.Popen", _forbidden)
    client = REAMCPClient()
    assert client.is_alive() is False
    assert client.start() is False
    assert client.list_tools() == []
    result = client.call_tool("analyze_function", {"path": "x"})
    assert result["success"] is False and result["deprecated"] is True
    assert "disabled" in result["error"].lower()
    assert client.inspect_binary_layout("x")["deprecated"] is True

    client_source = Path("actions/rea_mcp_client.py").read_text(encoding="utf-8")
    assert "subprocess" not in client_source
    assert "Popen" not in client_source
    reverse_source = Path("actions/reverse_engineer.py").read_text(encoding="utf-8")
    assert "get_rea_client" not in reverse_source
    assert "actions.rea_mcp_client" not in reverse_source
    mcp_source = Path("integrations/mcp_server.py").read_text(encoding="utf-8")
    assert "rea-agents" not in mcp_source
    assert "npx" not in mcp_source
    assert "external_mcp" not in mcp_source


def test_provider_inventory_never_marks_missing_providers_verified(monkeypatch: pytest.MonkeyPatch):
    for key in ("GHIDRA_INSTALL_DIR",):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PATH", "")
    assert probe_provider("ghidra")["status"] == "UNAVAILABLE"
    assert probe_provider("ghidra")["available"] is False
    assert probe_provider("ida")["status"] == "UNAVAILABLE"
    assert probe_provider("frida")["status"] == "UNAVAILABLE"
    assert probe_provider("host-process")["status"] == "BLOCKED"
    assert probe_provider("host-process")["available"] is False
    assert probe_provider("nexus-native")["status"] == "VERIFIED"
    assert probe_provider("unknown-provider")["status"] == "UNAVAILABLE"

    inventory = provider_inventory(refresh=True)
    catalog_providers = {p for tool in catalog_tools() for p in tool["providers"]}
    assert catalog_providers <= {entry["provider"] for entry in inventory}
    assert set(PROVIDER_DEFINITIONS) <= {entry["provider"] for entry in inventory}
    for entry in inventory:
        assert entry["status"] in {"VERIFIED", "AVAILABLE_UNVERIFIED", "UNAVAILABLE", "BLOCKED"}
        if entry["provider"] != "nexus-native":
            assert entry["status"] != "VERIFIED"
    result = search_catalog(provider="ghidra", include_provider_status=True)
    for item in result["items"]:
        assert item["provider_availability"]["ghidra"] in {"UNAVAILABLE", "AVAILABLE_UNVERIFIED"}


def test_registry_seeding_places_only_verified_adapters_in_global(client: TestClient):
    implemented = set(implemented_tool_names())
    assert implemented == {
        "inspect_binary_layout",
        "inspect_binary_hardening",
        "inspect_byte_entropy",
        "list_strings",
        "search_strings",
        "inspect_api_contract",
    }
    with session_scope() as db:
        global_tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == "nexus.re",
                    ToolRegistryRecord.registry_scope == "global",
                )
            )
        )
        temp_tools = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.namespace == "nexus.re",
                    ToolRegistryRecord.registry_scope == "temporary",
                )
            )
        )
        assert {tool.name for tool in global_tools} == implemented
        assert len(temp_tools) == 302 - len(implemented)
        all_names = {tool.name for tool in global_tools} | {tool.name for tool in temp_tools}
        assert len(all_names) == 302

        for tool in global_tools:
            assert tool.trust_status == "APPROVED"
            assert tool.security_status == "verified"
            assert tool.test_status == "passed"
            assert tool.execution_status == "enabled"
            assert tool.lifecycle_status == "active"
            assert tool.source == "native"
            assert tool.source_mcp_server == ""
            assert tool.source_repository == "https://github.com/morluto/rea"
            assert tool.original_tool_id == tool.name
            version = db.scalar(
                select(ToolVersion).where(
                    ToolVersion.tool_id == tool.id, ToolVersion.is_active.is_(True)
                )
            )
            assert version is not None and version.manifest["license_spdx"] == "MIT"
            assert version.manifest["source_commit"] == REA_COMMIT
            assert version.manifest["adapter"] == "engines/reverse_engineering/native_analyzers.py"
            provenance = db.scalar(
                select(ToolProvenance).where(ToolProvenance.tool_id == tool.id)
            )
            assert provenance is not None and provenance.license_spdx == "MIT"
            assert provenance.verified_at is not None
            test_row = db.scalar(
                select(ToolTest).where(
                    ToolTest.tool_id == tool.id, ToolTest.test_suite == "mission28_native_adapter_selftest"
                )
            )
            assert test_row is not None and test_row.status == "passed"

        for tool in temp_tools:
            assert tool.trust_status == "UNTRUSTED"
            assert tool.execution_status == "disabled"
            row = db.scalar(
                select(TemporaryRegistry).where(
                    TemporaryRegistry.tool_id == tool.id,
                    TemporaryRegistry.subject_type == "tool",
                )
            )
            assert row is not None
            assert row.status in {"PROVIDER_UNAVAILABLE", "PENDING_VERIFICATION"}
            assert row.checkpoint_data["external_mcp_required"] is False
            assert row.checkpoint_data["source_commit"] == REA_COMMIT
            assert row.checkpoint_data["license_spdx"] == "MIT"
        ghidra_tool = next(tool for tool in temp_tools if tool.name == "analyze_function")
        ghidra_row = db.scalar(
            select(TemporaryRegistry).where(TemporaryRegistry.tool_id == ghidra_tool.id)
        )
        assert ghidra_row is not None and ghidra_row.status in {"PROVIDER_UNAVAILABLE", "PENDING_VERIFICATION"}

        second = seed_re_tools(db, ghidra_tool.tenant_id)
        assert second["global_created"] == 0
        assert second["temporary_created"] == 0
        assert second["skipped_existing"] == 302


def test_api_reverse_engineering_provider_and_catalog_endpoints(client: TestClient):
    admin = _register(client, "m28-api", "admin@m28-api.example")
    providers = client.get("/api/v1/reverse-engineering/providers", headers=admin)
    assert providers.status_code == 200, providers.text
    body = providers.json()
    assert body["providers"]
    by_name = {entry["provider"]: entry for entry in body["providers"]}
    assert by_name["nexus-native"]["status"] == "VERIFIED"
    assert by_name["host-process"]["status"] in {"BLOCKED", "UNAVAILABLE"}
    for entry in body["providers"]:
        assert entry["status"] in {"VERIFIED", "AVAILABLE_UNVERIFIED", "UNAVAILABLE", "BLOCKED"}
        if entry["provider"] != "nexus-native":
            assert entry["status"] != "VERIFIED"

    catalog = client.get(
        "/api/v1/reverse-engineering/catalog",
        params={"query": "strings", "provider": "nexus-native", "page_size": 50},
        headers=admin,
    )
    assert catalog.status_code == 200, catalog.text
    payload = catalog.json()
    assert payload["total"] >= 1
    assert any(item["name"] == "list_strings" for item in payload["items"])
    for item in payload["items"]:
        assert "provider_availability" in item
        assert "side_effect_warnings" in item
        assert "artifact_formats" in item


def test_verified_native_tools_execute_through_api_with_bounded_evidence(
    client: TestClient, tmp_path: Path
):
    admin = _register(client, "m28-exec", "admin@m28-exec.example")
    elf = tmp_path / "sample.elf"
    elf.write_bytes(_elf_bytes())
    sample = tmp_path / "strings.bin"
    sample.write_bytes(b"hello nexus reverse engineering\nAKIAABCDEFGHIJKLMNOP\n-----BEGIN RSA PRIVATE KEY-----\nsecret\n")
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "Demo API", "version": "1.2.3"},
        "paths": {"/items": {"get": {"operationId": "listItems", "summary": "List items"}}},
    }
    with session_scope() as db:
        ids = {name: _tool_by_canonical(db, name).id for name in implemented_tool_names()}

    calls = [
        ("inspect_binary_layout", {"path": str(elf)}),
        ("inspect_binary_hardening", {"path": str(elf)}),
        ("inspect_byte_entropy", {"path": str(elf), "window_bytes": 256}),
        ("list_strings", {"path": str(sample), "limit": 50}),
        ("search_strings", {"path": str(sample), "query": "nexus"}),
        ("inspect_api_contract", {"spec_json": json.dumps(spec)}),
    ]
    outputs: dict[str, dict[str, Any]] = {}
    for name, params in calls:
        resp = client.post(
            f"/api/v1/tools/{ids[name]}/execute", headers=admin, json={"params": params}
        )
        assert resp.status_code == 200, (name, resp.text)
        body = resp.json()
        assert body["status"] == "success", (name, body)
        assert body["sandbox_mode"] == "native_trusted"
        outputs[name] = body["output"]

    assert outputs["inspect_binary_layout"]["layout"]["format"] == "ELF64"
    assert outputs["inspect_binary_layout"]["layout"]["entry_point"] == "0x401000"
    assert outputs["inspect_binary_hardening"]["hardening"]["pie"] is True
    assert outputs["inspect_byte_entropy"]["window_count"] >= 1
    assert outputs["inspect_byte_entropy"]["entropy_overall"] >= 0.0
    strings = outputs["list_strings"]["strings"]
    assert all("AKIAABCDEFGHIJKLMNOP" not in item["value"] for item in strings)
    assert any(item["redacted"] for item in strings)
    assert outputs["search_strings"]["total_matches"] >= 1
    assert outputs["inspect_api_contract"]["title"] == "Demo API"
    assert outputs["inspect_api_contract"]["endpoint_count"] == 1
    assert outputs["inspect_api_contract"]["external_network_used"] is False

    with session_scope() as db:
        executions = list(db.scalars(select(ToolExecution)))
        assert len(executions) >= len(calls)
        audits = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "tool.execute")))
        assert len(audits) >= len(calls)


def test_rbac_blocks_member_and_requires_execute_scope_for_elevated_tool(
    client: TestClient, tmp_path: Path
):
    admin = _register(client, "m28-rbac", "admin@m28-rbac.example", "admin")
    member = _register(client, "m28-rbac", "member@m28-rbac.example", "member")
    developer = _register(client, "m28-rbac", "dev@m28-rbac.example", "developer")
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"nexus rbac test string")
    with session_scope() as db:
        entropy_id = _tool_by_canonical(db, "inspect_byte_entropy").id
        layout_id = _tool_by_canonical(db, "inspect_binary_layout").id

    denied_member = client.post(
        f"/api/v1/tools/{entropy_id}/execute", headers=member, json={"params": {"path": str(sample)}}
    )
    assert denied_member.status_code == 403, denied_member.text
    assert "permission" in denied_member.text.lower() or "scope" in denied_member.text.lower()

    allowed_dev = client.post(
        f"/api/v1/tools/{entropy_id}/execute",
        headers=developer,
        json={"params": {"path": str(sample)}},
    )
    assert allowed_dev.status_code == 200, allowed_dev.text
    assert allowed_dev.json()["status"] == "success"

    denied_scope = client.post(
        f"/api/v1/tools/{layout_id}/execute",
        headers=developer,
        json={"params": {"path": str(sample)}},
    )
    assert denied_scope.status_code == 403, denied_scope.text

    allowed_admin = client.post(
        f"/api/v1/tools/{layout_id}/execute", headers=admin, json={"params": {"path": str(sample)}}
    )
    assert allowed_admin.status_code == 200, allowed_admin.text


def test_path_traversal_ssrf_and_invalid_inputs_fail_closed(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    admin = _register(client, "m28-safety", "admin@m28-safety.example")
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"nexus safety string")
    with session_scope() as db:
        strings_id = _tool_by_canonical(db, "list_strings").id
        api_id = _tool_by_canonical(db, "inspect_api_contract").id

    traversal = client.post(
        f"/api/v1/tools/{strings_id}/execute",
        headers=admin,
        json={"params": {"path": str(tmp_path / ".." / "secret.txt")}},
    )
    assert traversal.status_code == 403, traversal.text
    url = client.post(
        f"/api/v1/tools/{strings_id}/execute",
        headers=admin,
        json={"params": {"path": "https://example.com/file"}},
    )
    assert url.status_code == 403, url.text
    relative = client.post(
        f"/api/v1/tools/{strings_id}/execute",
        headers=admin,
        json={"params": {"path": "relative/file.bin"}},
    )
    assert relative.status_code == 403, relative.text
    missing = client.post(
        f"/api/v1/tools/{strings_id}/execute",
        headers=admin,
        json={"params": {"path": str(tmp_path / "does-not-exist.bin")}},
    )
    assert missing.status_code == 422, missing.text
    ssrf = client.post(
        f"/api/v1/tools/{api_id}/execute",
        headers=admin,
        json={"params": {"spec_json": "https://example.com/openapi.json"}},
    )
    assert ssrf.status_code == 403, ssrf.text
    bad_yaml = client.post(
        f"/api/v1/tools/{api_id}/execute",
        headers=admin,
        json={"params": {"spec_json": "not: [valid: yaml"}},
    )
    assert bad_yaml.status_code == 422, bad_yaml.text

    monkeypatch.setenv("NEXUS_RE_ANALYSIS_ROOT", str(tmp_path / "allowed"))
    escaped = client.post(
        f"/api/v1/tools/{strings_id}/execute",
        headers=admin,
        json={"params": {"path": str(sample)}},
    )
    assert escaped.status_code == 403, escaped.text

    assert redact_secret_text("AKIAABCDEFGHIJKLMNOP") == "[REDACTED]"
    assert "secret-value" not in redact_secret_text("password=secret-value")


def test_temporary_reverse_engineering_tools_are_never_public_or_executable(client: TestClient):
    admin = _register(client, "default", "m28-temp-admin@default.example", "admin")
    other_admin = _register(client, "m28-other", "admin@m28-other.example", "admin")
    with session_scope() as db:
        temp_tool = db.scalar(
            select(ToolRegistryRecord).where(
                ToolRegistryRecord.namespace == "nexus.re",
                ToolRegistryRecord.name == "analyze_function",
                ToolRegistryRecord.registry_scope == "temporary",
            )
        )
        assert temp_tool is not None
        temp_id = temp_tool.id

    denied = client.post(
        f"/api/v1/tools/{temp_id}/execute", headers=admin, json={"params": {"path": "/x"}}
    )
    assert denied.status_code == 403, denied.text
    assert "temporary" in denied.text.lower()

    global_list = client.get("/api/v1/registries/global?page_size=100", headers=admin)
    assert global_list.status_code == 200
    global_names = {item["full_name"] for item in global_list.json()["items"]}
    assert "nexus.re.inspect_binary_layout" in global_names
    assert "nexus.re.analyze_function" not in global_names

    temp_items: list[dict[str, Any]] = []
    temp_total = 0
    for page in range(1, 5):
        temp_list = client.get(
            "/api/v1/registries/temporary", params={"page_size": 100, "page": page}, headers=admin
        )
        assert temp_list.status_code == 200, temp_list.text
        temp_body = temp_list.json()
        temp_total = temp_body["total"]
        temp_items.extend(temp_body["items"])
        if len(temp_items) >= temp_total:
            break
    assert temp_total >= 296
    assert any(item["full_name"] == "nexus.re.analyze_function" for item in temp_items)
    assert len(temp_items) == temp_total

    # Temporary RE submissions are tenant-isolated: another tenant sees none of them.
    other_temp = client.get("/api/v1/registries/temporary?page_size=100", headers=other_admin)
    assert other_temp.status_code == 200
    assert other_temp.json()["total"] == 0
    other_global = client.get("/api/v1/registries/global?page_size=100", headers=other_admin)
    assert other_global.status_code == 200
    assert "nexus.re.inspect_binary_layout" in {
        item["full_name"] for item in other_global.json()["items"]
    }
    assert "nexus.re.analyze_function" not in {
        item["full_name"] for item in other_global.json()["items"]
    }


def test_mcp_gateway_exposes_native_reverse_engineering_tools(client: TestClient, tmp_path: Path):
    bootstrap_runtime_data()
    server = create_mcp_server()
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"nexus mcp reverse engineering string")

    async def _exercise() -> None:
        tools = await server.list_tools()
        names = {tool.name for tool in tools}
        assert {
            "nexus_discover_tools",
            "nexus_reverse_engineering_providers",
            "nexus_reverse_engineering_catalog",
            "nexus_re_inspect_binary_layout",
            "nexus_re_inspect_binary_hardening",
            "nexus_re_inspect_byte_entropy",
            "nexus_re_list_strings",
            "nexus_re_search_strings",
            "nexus_re_inspect_api_contract",
        } <= names

        async def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
            result = await server.call_tool(name, args)
            if hasattr(result, "content"):
                raw = result.content[0].text
            elif isinstance(result, (list, tuple)):
                raw = result[0].text
            else:
                raw = str(result)
            return json.loads(raw)

        providers = await call("nexus_reverse_engineering_providers", {})
        assert any(entry["provider"] == "nexus-native" for entry in providers["providers"])
        for entry in providers["providers"]:
            if entry["provider"] != "nexus-native":
                assert entry["status"] != "VERIFIED"

        catalog = await call(
            "nexus_reverse_engineering_catalog",
            {"query": "binary", "provider": "nexus-native", "family": "native"},
        )
        assert catalog["total"] >= 1
        assert any(item["name"] == "inspect_binary_layout" for item in catalog["items"])

        discovered = await call(
            "nexus_discover_tools", {"provider": "nexus-native", "family": "native", "page_size": 50}
        )
        assert any(item["full_name"] == "nexus.re.inspect_binary_layout" for item in discovered["items"])
        assert all(item["providers"] == ["nexus-native"] for item in discovered["items"])

        entropy = await call("nexus_re_inspect_byte_entropy", {"path": str(sample)})
        assert entropy["status"] == "success", entropy
        assert entropy["output"]["sha256"] == hashlib.sha256(sample.read_bytes()).hexdigest()

        strings = await call("nexus_re_list_strings", {"path": str(sample), "limit": 10})
        assert strings["status"] == "success"
        assert any("nexus" in item["value"] for item in strings["output"]["strings"])

        api = await call(
            "nexus_re_inspect_api_contract",
            {
                "spec_json": json.dumps(
                    {
                        "openapi": "3.0.0",
                        "info": {"title": "MCP API", "version": "1"},
                        "paths": {"/ping": {"get": {}}},
                    }
                )
            },
        )
        assert api["status"] == "success"
        assert api["output"]["endpoint_count"] == 1

    asyncio.run(_exercise())


def test_catalog_covers_required_capability_checklist():
    tools = catalog_tools()
    haystack = " ".join(
        f"{tool['name']} {tool['family']} {tool['description']} {' '.join(tool['providers'])}"
        for tool in tools
    ).lower()
    provider_definitions = set(PROVIDER_DEFINITIONS)
    for expected_provider in (
        "ghidra",
        "ida",
        "hopper",
        "cutter",
        "rizin",
        "objdump",
        "gdb",
        "frida",
        "jadx",
        "apktool",
        "adb",
        "playwright",
        "electron",
        "dotnet",
        "jvm",
        "jeb",
        "evm",
        "gpu",
        "rust",
        "go",
        "wasm",
        "python",
        "yara",
        "uefi",
        "pcap",
        "sqlite",
    ):
        assert expected_provider in provider_definitions, expected_provider
    for keyword in (
        "macho",
        "baml",
        "protobuf",
        "nuget",
        "vsix",
        "erlang",
        "v8",
        "firmware",
        "oci",
        "apk",
        "flutter",
        "source-map",
    ):
        assert keyword in haystack, keyword
