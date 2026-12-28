"""Mission 3.3 sandbox production fail-closed tests.

Configuration-level fail-closed behavior is verified here. These tests do NOT
claim that the development subprocess backend is hardened isolation: the
checkout has no hardened backend, so production execution and publication must
be refused.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.errors import SecurityViolationError
from execution.sandbox.runner import (
    DEVELOPMENT_SANDBOX_BACKEND,
    execute_python_in_sandbox,
    resolve_sandbox_backend,
    sandbox_capabilities,
)
from storage.database import session_scope
from storage.models import ToolRegistryRecord

PASSWORD = "StrongPass123!"  # noqa: S105 - test fixture password
PASSING_TEST_CASES: list[dict[str, Any]] = [
    {
        "name": "echo_check",
        "input": {"name": "sentinel"},
        "expect_keys": ["ok", "name"],
        "expect_equals": {"ok": True, "name": "sentinel"},
    }
]


def test_production_refuses_non_hardened_backend_and_execution(
    monkeypatch: pytest.MonkeyPatch,
):
    settings = get_settings()
    production = settings.model_copy(
        update={
            "sandbox_backend": DEVELOPMENT_SANDBOX_BACKEND,
            "app_env": "production",
        }
    )
    assert production.is_production is True

    with pytest.raises(SecurityViolationError) as resolve_exc:
        resolve_sandbox_backend(production)
    assert "not a hardened production isolation boundary" in str(resolve_exc.value)

    monkeypatch.setattr("execution.sandbox.runner.get_settings", lambda: production)
    with pytest.raises(SecurityViolationError) as execute_exc:
        execute_python_in_sandbox(
            "def run(params: dict) -> dict:\n    return {'ok': True}\n",
            {},
            timeout_seconds=2.0,
        )
    assert "not a hardened production isolation boundary" in str(execute_exc.value)

    capabilities = sandbox_capabilities()
    assert capabilities["configured_backend"] == DEVELOPMENT_SANDBOX_BACKEND
    assert capabilities["hardened"] is False
    assert capabilities["production_ready"] is False
    assert capabilities["isolation_class"] == "process_ast_allowlist_development"


def test_development_backend_is_explicitly_not_hardened():
    settings = get_settings()
    backend = resolve_sandbox_backend(settings)
    assert backend.name == DEVELOPMENT_SANDBOX_BACKEND
    assert backend.hardened is False
    assert "development" in backend.isolation_class.lower()


def test_production_publication_is_blocked_when_hardened_sandbox_is_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    def register(tenant: str, email: str, role: str) -> tuple[dict[str, str], dict[str, Any]]:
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

    admin, _ = register("m33-sbx-prod", "admin@m33-sbx-prod.example", "admin")
    dev, _ = register("m33-sbx-prod", "dev@m33-sbx-prod.example", "developer")
    created = client.post(
        "/api/v1/tools/factory",
        headers=dev,
        json={
            "namespace": "mission33.sandbox",
            "name": "production_block_tool",
            "description": "Mission 3.3 production sandbox publication gate tool",
            "category": "productivity",
            "registry_scope": "personal",
            "source_code": (
                "def run(params: dict) -> dict:\n"
                "    return {'ok': True, 'name': str(params.get('name', ''))}\n"
            ),
            "smoke_test_input": {"name": "smoke"},
            "force_create": True,
        },
    )
    assert created.status_code == 201, created.text
    tool = created.json()["tool"]
    submitted = client.post(
        "/api/v1/registries/temporary/submit",
        headers=dev,
        json={"tool_id": tool["id"], "reason": "Mission 3.3 sandbox production gate"},
    )
    assert submitted.status_code == 201, submitted.text
    sid = submitted.json()["submission_id"]
    verified = client.post(
        f"/api/v1/registries/temporary/{sid}/verify",
        headers=dev,
        json={"suite_name": "mission33_sandbox_prod", "test_cases": PASSING_TEST_CASES},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "READY_FOR_PUBLICATION"

    production = get_settings().model_copy(update={"app_env": "production"})
    monkeypatch.setattr("registry.registries.get_settings", lambda: production)
    publish = client.post(
        f"/api/v1/registries/temporary/{sid}/publish",
        headers=admin,
        json={"note": "must fail closed in production without hardened sandbox"},
    )
    assert publish.status_code == 422, publish.text
    message = publish.text.lower()
    assert "production" in message or "hardened" in message, publish.text
    with session_scope() as db:
        tool_row = db.get(ToolRegistryRecord, tool["id"])
        assert tool_row is not None
        assert tool_row.registry_scope == "temporary"
