"""Shared behavioral-test helpers for the Mission 30 acceptance tests.

The helpers create fixtures through the real HTTP API and registry services so
each replaced stub exercises production code paths instead of hand-built rows.
"""

from __future__ import annotations

import hashlib
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.types import Principal, RegistryScope, ToolSource, TrustStatus
from registry.service import ToolRegistryService
from storage.database import session_scope
from storage.models import ToolVersion

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password only
DEFAULT_NAMESPACE = "mission30.tests"


def default_source(version: int = 1) -> str:
    return (
        "def run(params: dict) -> dict:\n"
        f"    return {{'ok': True, 'name': str(params.get('name', '')), 'v': {version}}}\n"
    )


PASSING_CASES: list[dict[str, Any]] = [
    {
        "name": "echo_check",
        "input": {"name": "sentinel"},
        "expect_keys": ["ok", "name"],
        "expect_equals": {"ok": True, "name": "sentinel"},
    }
]

FAILING_CASES: list[dict[str, Any]] = [
    {
        "name": "deliberate_mismatch",
        "input": {"name": "actual"},
        "expect_keys": ["ok"],
        "expect_equals": {"name": "different"},
    }
]


def register(
    client: TestClient, tenant: str, email: str, role: str = "admin"
) -> tuple[dict[str, str], dict[str, Any]]:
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
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def principal_of(data: dict[str, Any]) -> Principal:
    return Principal.model_validate(data["principal"])


def make_tool(
    client: TestClient,
    headers: dict[str, str],
    name: str,
    *,
    namespace: str = DEFAULT_NAMESPACE,
    source_code: str | None = None,
    smoke_test_input: dict[str, Any] | None = None,
    input_schema: dict[str, Any] | None = None,
    output_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "namespace": namespace,
        "name": name,
        "description": f"Mission 30 behavioral test tool {name}",
        "category": "productivity",
        "registry_scope": "personal",
        "source_code": source_code or default_source(),
        "smoke_test_input": smoke_test_input if smoke_test_input is not None else {},
        "force_create": True,
    }
    if input_schema is not None:
        payload["input_schema"] = input_schema
    if output_schema is not None:
        payload["output_schema"] = output_schema
    resp = client.post("/api/v1/tools/factory", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["tool"]


def submit(
    client: TestClient,
    headers: dict[str, str],
    tool_id: str,
    *,
    reason: str = "Mission 30 behavioral test",
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"tool_id": tool_id, "reason": reason, **extra}
    resp = client.post("/api/v1/registries/temporary/submit", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def verify(
    client: TestClient,
    headers: dict[str, str],
    submission_id: str,
    test_cases: list[dict[str, Any]] | None = None,
    *,
    suite_name: str = "mission30_behavioral",
) -> dict[str, Any]:
    resp = client.post(
        f"/api/v1/registries/temporary/{submission_id}/verify",
        headers=headers,
        json={
            "suite_name": suite_name,
            "test_cases": PASSING_CASES if test_cases is None else test_cases,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def make_ready_tool(
    client: TestClient,
    dev_headers: dict[str, str],
    name: str,
    *,
    namespace: str = DEFAULT_NAMESPACE,
    source_code: str | None = None,
) -> tuple[dict[str, Any], str]:
    tool = make_tool(client, dev_headers, name, namespace=namespace, source_code=source_code)
    submission = submit(client, dev_headers, tool["id"])
    body = verify(client, dev_headers, submission["submission_id"])
    assert body["status"] == "READY_FOR_PUBLICATION", body
    assert body["registry"] == "temporary", body
    return tool, submission["submission_id"]


def create_raw_tool(
    principal: Principal,
    *,
    namespace: str,
    name: str,
    source_code: str,
    version: str = "1.0.0",
    description: str | None = None,
    permissions: list[Any] | None = None,
    license_spdx: str = "MIT",
    origin_ref: str = "mission30-test-origin",
    source_repository: str = "",
    source_mcp_server: str = "",
    canonical_id: str | None = None,
    runtime_requirements: dict[str, Any] | None = None,
    input_schema: dict[str, Any] | None = None,
    output_schema: dict[str, Any] | None = None,
    source: ToolSource = ToolSource.IMPORTED,
) -> dict[str, Any]:
    """Register a tool directly (never executed) and return its persisted identity."""
    service = ToolRegistryService()
    with session_scope() as db:
        tool = service.register_tool(
            db,
            principal=principal,
            namespace=namespace,
            name=name,
            description=description or f"Mission 30 raw test tool {name}",
            category="productivity",
            registry_scope=RegistryScope.PERSONAL,
            source=source,
            version=version,
            input_schema=input_schema or {"type": "object", "properties": {}},
            output_schema=output_schema or {"type": "object"},
            source_code=source_code,
            permissions=permissions or [],
            license_spdx=license_spdx,
            origin_ref=origin_ref,
            trust_status=TrustStatus.UNTRUSTED,
            canonical_id=canonical_id,
            source_repository=source_repository,
            source_mcp_server=source_mcp_server,
            runtime_requirements=runtime_requirements or {},
        )
        active = db.query(ToolVersion).filter_by(tool_id=tool.id, is_active=True).one_or_none()
        return {
            "id": tool.id,
            "namespace": tool.namespace,
            "name": tool.name,
            "full_name": f"{tool.namespace}.{tool.name}",
            "version": tool.version,
            "source_hash": hashlib.sha256(source_code.encode("utf-8")).hexdigest(),
            "active_source": active.source_code if active is not None else source_code,
        }


def stage_raw_temporary_tool(
    client: TestClient,
    admin_headers: dict[str, str],
    admin_principal: Principal,
    name: str,
    *,
    source_code: str,
    namespace: str = DEFAULT_NAMESPACE,
    permissions: list[Any] | None = None,
    version: str = "1.0.0",
    input_schema: dict[str, Any] | None = None,
    output_schema: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    tool = create_raw_tool(
        admin_principal,
        namespace=namespace,
        name=name,
        source_code=source_code,
        version=version,
        permissions=permissions,
        input_schema=input_schema,
        output_schema=output_schema,
    )
    submission = submit(client, admin_headers, tool["id"])
    assert submission["registry"] == "temporary", submission
    return tool, submission


def quarantine_raw_via_api(
    client: TestClient,
    admin_headers: dict[str, str],
    tool_id: str,
    *,
    category: str = "failed",
    reason: str = "Mission 30 quarantine behavioral test",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/registries/quarantine",
        headers=admin_headers,
        json={"tool_id": tool_id, "category": category, "reason": reason},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["registry"] == "quarantine", body
    return body


def quarantined_via_failed_verification(
    client: TestClient,
    dev_headers: dict[str, str],
    name: str,
    *,
    namespace: str = DEFAULT_NAMESPACE,
    source_code: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    tool = make_tool(client, dev_headers, name, namespace=namespace, source_code=source_code)
    submission = submit(client, dev_headers, tool["id"])
    body = verify(client, dev_headers, submission["submission_id"], FAILING_CASES)
    assert body["registry"] == "quarantine", body
    assert body["status"] == "VERIFICATION_FAILED", body
    return tool, submission["submission_id"], body


def global_names(client: TestClient, headers: dict[str, str]) -> set[str]:
    resp = client.get("/api/v1/registries/global?page_size=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return {item["full_name"] for item in resp.json()["items"]}



def active_version(db: Session, tool_id: str) -> ToolVersion:
    version = db.query(ToolVersion).filter_by(tool_id=tool_id, is_active=True).one_or_none()
    assert version is not None
    return version
