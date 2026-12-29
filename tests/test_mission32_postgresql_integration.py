"""Mission 32 — genuine PostgreSQL integration tests (B-5).

These tests require a PostgreSQL server. They read the maintenance/admin URL
from ``NEXUS_TEST_POSTGRES_URL`` (for example
``postgresql+psycopg://postgres:password@127.0.0.1:5432/postgres``), create a
unique throw-away database per test, run real Alembic migrations against it,
exercise transactions/constraints/concurrency/persistence/recovery, and drop
the throw-away database afterwards.

When the environment variable is not set the tests are SKIPPED with an explicit
reason. SQLite test results elsewhere stay separately classified and are never
presented as PostgreSQL evidence.
"""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from core.errors import ConflictError
from core.types import AutonomyLevel, Principal, RegistryScope, ToolSource, UserRole
from engines.mission30.ingestion import StagedIngestionService
from execution.permissions.auth import register_user
from execution.permissions.rbac import default_scopes_for_role
from registry.service import ToolRegistryService
from storage.database import normalize_database_url
from storage.models import (
    Mission30IngestionJob,
    ToolRegistryRecord,
)

PG_ADMIN_ENV = "NEXUS_TEST_POSTGRES_URL"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _admin_url() -> str:
    raw = os.environ.get(PG_ADMIN_ENV, "").strip()
    if not raw:
        pytest.skip(
            f"{PG_ADMIN_ENV} is not set: PostgreSQL integration tests were not run (BLOCKED)."
        )
    normalized = normalize_database_url(raw)
    if not normalized.startswith("postgresql"):
        pytest.fail(f"{PG_ADMIN_ENV} must be a PostgreSQL URL, got scheme '{normalized.split(':', 1)[0]}'.")
    return normalized


class PostgreSQLSandbox:
    def __init__(self, admin_url: str) -> None:
        self.admin_url = admin_url
        self.database_name = f"nexus_m32_{uuid.uuid4().hex[:16]}"
        self._admin_engine: Engine = create_engine(
            admin_url,
            isolation_level="AUTOCOMMIT",
            pool_pre_ping=True,
            future=True,
        )
        self._engines: list[Engine] = []
        with self._admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{self.database_name}"'))

    @property
    def url(self) -> str:
        return make_url(self.admin_url).set(database=self.database_name).render_as_string(
            hide_password=False
        )

    def engine(self, **kwargs: Any) -> Engine:
        engine = create_engine(
            self.url,
            pool_pre_ping=True,
            future=True,
            **kwargs,
        )
        self._engines.append(engine)
        return engine

    def session_factory(self, **kwargs: Any) -> sessionmaker[Session]:
        engine = self.engine(**kwargs)
        return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def alembic_config(self) -> Config:
        config = Config()
        config.set_main_option("script_location", os.path.join(ROOT, "storage", "migrations", "alembic"))
        config.set_main_option("sqlalchemy.url", self.url)
        return config

    def upgrade(self, revision: str = "head") -> None:
        command.upgrade(self.alembic_config(), revision)

    def downgrade(self, revision: str) -> None:
        command.downgrade(self.alembic_config(), revision)

    def dispose(self) -> None:
        for engine in self._engines:
            engine.dispose()
        self._engines.clear()
        try:
            with self._admin_engine.connect() as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{self.database_name}" WITH (FORCE)'))
        except Exception:
            with self._admin_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :name AND pid <> pg_backend_pid()"
                    ),
                    {"name": self.database_name},
                )
                conn.execute(text(f'DROP DATABASE IF EXISTS "{self.database_name}"'))
        self._admin_engine.dispose()


@pytest.fixture
def pg_db() -> Iterator[PostgreSQLSandbox]:
    sbx = PostgreSQLSandbox(_admin_url())
    try:
        yield sbx
    finally:
        sbx.dispose()


def _seed_admin(sessions: sessionmaker[Session], tenant_slug: str = "pg-m32") -> Principal:
    with sessions() as db:
        user, tenant = register_user(
            db,
            tenant_slug=tenant_slug,
            email=f"admin@{tenant_slug}.example",
            display_name="PG Admin",
            password="StrongPass123!",  # noqa: S106 - test fixture password
            role=UserRole.ADMIN,
        )
        principal = Principal(
            actor_id=user.id,
            actor_type="user",
            tenant_id=tenant.id,
            role=UserRole.ADMIN,
            email=user.email,
            scopes=default_scopes_for_role(UserRole.ADMIN),
            autonomy_level=AutonomyLevel.L3,
        )
        db.commit()
        return principal


@pytest.mark.integration
def test_pg_migration_upgrade_head_downgrade_and_reupgrade(pg_db: PostgreSQLSandbox):
    pg_db.upgrade("head")
    engine = pg_db.engine()
    tables = set(inspect(engine).get_table_names())
    assert "alembic_version" in tables
    assert "tool_registry" in tables
    for table in (
        "mission30_ingestion_jobs",
        "mission30_registry_transitions",
        "mission30_remediation_cases",
        "mission30_quarantine_collaborations",
        "mission30_learning_evaluations",
    ):
        assert table in tables, table
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == "0005_mission30"

    pg_db.downgrade("0004_autonomous_agents")
    tables_after_down = set(inspect(engine).get_table_names())
    assert "mission30_ingestion_jobs" not in tables_after_down
    assert "mission30_learning_evaluations" not in tables_after_down
    assert "tool_registry" in tables_after_down
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == "0004_autonomous_agents"

    # Re-upgrade restores additive Mission 30 tables.
    pg_db.upgrade("head")
    pg_db.upgrade("head")  # idempotent no-op
    tables_again = set(inspect(engine).get_table_names())
    assert "mission30_ingestion_jobs" in tables_again
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == "0005_mission30"


@pytest.mark.integration
def test_pg_registry_transactions_rollback_uniqueness_and_persistence(pg_db: PostgreSQLSandbox):
    pg_db.upgrade("head")
    sessions = pg_db.session_factory()
    principal = _seed_admin(sessions)
    service = ToolRegistryService()

    # Commit path.
    with sessions() as db:
        tool = service.register_tool(
            db,
            principal=principal,
            namespace="pg.m32",
            name="persisted_tool",
            description="PostgreSQL persistence and transaction verification tool",
            category="productivity",
            registry_scope=RegistryScope.PERSONAL,
            source=ToolSource.IMPORTED,
            source_code="def run(params: dict) -> dict:\n    return {'ok': True}\n",
            license_spdx="MIT",
        )
        tool_id = tool.id
        db.commit()

    # Persistence across engine disposal and a brand-new connection.
    engine = sessions.kw["bind"]
    engine.dispose()
    sessions2 = pg_db.session_factory()
    with sessions2() as db:
        fetched = db.get(ToolRegistryRecord, tool_id)
        assert fetched is not None
        assert fetched.namespace == "pg.m32"
        assert fetched.name == "persisted_tool"

    # Explicit rollback leaves no row.
    with sessions2() as db:
        service.register_tool(
            db,
            principal=principal,
            namespace="pg.m32",
            name="rolled_back_tool",
            description="Tool that must be rolled back",
            category="productivity",
            source_code="def run(params: dict) -> dict:\n    return {'ok': True}\n",
            license_spdx="MIT",
        )
        db.rollback()
    with sessions2() as db:
        rolled_back = db.scalar(
            select(ToolRegistryRecord).where(ToolRegistryRecord.name == "rolled_back_tool")
        )
        assert rolled_back is None

    # Duplicate (tenant, registry_scope, namespace, name) is rejected.
    with sessions2() as db:
        with pytest.raises(ConflictError) as exc:
            service.register_tool(
                db,
                principal=principal,
                namespace="pg.m32",
                name="persisted_tool",
                description="Duplicate tool must fail the unique constraint",
                category="productivity",
                source_code="def run(params: dict) -> dict:\n    return {'ok': True}\n",
                license_spdx="MIT",
            )
            db.commit()
        db.rollback()
        assert "already exists" in str(exc.value)
    with sessions2() as db:
        count = len(
            list(
                db.scalars(
                    select(ToolRegistryRecord).where(
                        ToolRegistryRecord.tenant_id == principal.tenant_id,
                        ToolRegistryRecord.name == "persisted_tool",
                    )
                )
            )
        )
        assert count == 1


@pytest.mark.integration
def test_pg_concurrent_ingestion_is_idempotent_and_constrained(pg_db: PostgreSQLSandbox):
    pg_db.upgrade("head")
    sessions = pg_db.session_factory(pool_size=12, max_overflow=8)
    principal = _seed_admin(sessions)
    service = StagedIngestionService()
    candidate = {
        "namespace": "pg.concurrent",
        "name": "race_tool",
        "description": "Concurrent staged ingestion verification tool",
        "category": "productivity",
        "version": "1.0.0",
        "source_code": "def run(params: dict) -> dict:\n    return {'ok': True}\n",
        "license_spdx": "MIT",
    }
    idempotency_key = f"pg-race-{uuid.uuid4().hex}"
    workers = 8
    barrier = threading.Barrier(workers)
    results: list[dict[str, Any]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def submit() -> None:
        barrier.wait(timeout=10)
        try:
            with sessions() as db:
                result = service.create_job(
                    db,
                    principal=principal,
                    source_type="imported",
                    source_identity="pg-concurrency-test",
                    candidate=dict(candidate),
                    test_cases=[{"name": "smoke", "input": {}}],
                    idempotency_key=idempotency_key,
                )
                db.commit()
                with lock:
                    results.append(result)
        except BaseException as exc:  # noqa: BLE001 - collected for assertion
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=submit) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not errors, f"Concurrent ingestion raised: {errors!r}"
    assert len(results) == workers
    created = [r for r in results if not r.get("idempotent_replay")]
    assert len(created) == 1
    ids = {r["id"] for r in results}
    assert len(ids) == 1
    with sessions() as db:
        rows = list(
            db.scalars(
                select(Mission30IngestionJob).where(
                    Mission30IngestionJob.tenant_id == principal.tenant_id,
                    Mission30IngestionJob.idempotency_key == idempotency_key,
                )
            )
        )
    assert len(rows) == 1

    # Same idempotency key with different payload is refused, not overwritten.
    with sessions() as db:
        changed = dict(candidate)
        changed["description"] = "A different candidate payload"
        with pytest.raises(ConflictError):
            service.create_job(
                db,
                principal=principal,
                source_type="imported",
                source_identity="pg-concurrency-test",
                candidate=changed,
                test_cases=[{"name": "smoke", "input": {}}],
                idempotency_key=idempotency_key,
            )
            db.commit()
        db.rollback()


@pytest.mark.integration
def test_pg_connection_handling_and_recovery_after_failed_transaction(pg_db: PostgreSQLSandbox):
    pg_db.upgrade("head")
    sessions = pg_db.session_factory(pool_size=4, max_overflow=2, pool_pre_ping=True)
    principal = _seed_admin(sessions)

    # A failed SQL transaction must be rolled back cleanly; the pooled connection
    # must recover and serve subsequent work.
    with sessions() as db:
        with pytest.raises(IntegrityError):
            db.execute(text("INSERT INTO tool_registry (id, tenant_id, namespace, name, description, category) VALUES ('x', 'missing-tenant', 'a', 'b', 'c', 'productivity')"))
            db.commit()
        db.rollback()
    with sessions() as db:
        assert db.execute(text("SELECT 1")).scalar_one() == 1

    # Concurrent readers/writers through the pool.
    errors: list[BaseException] = []
    def worker(index: int) -> None:
        try:
            with sessions() as db:
                service = ToolRegistryService()
                service.register_tool(
                    db,
                    principal=principal,
                    namespace="pg.pool",
                    name=f"tool_{index}",
                    description=f"Pool concurrency tool {index}",
                    category="productivity",
                    source_code="def run(params: dict) -> dict:\n    return {'ok': True}\n",
                    license_spdx="MIT",
                )
                db.commit()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not errors, errors
    with sessions() as db:
        rows = list(
            db.scalars(
                select(ToolRegistryRecord).where(
                    ToolRegistryRecord.tenant_id == principal.tenant_id,
                    ToolRegistryRecord.namespace == "pg.pool",
                )
            )
        )
    assert len(rows) == 6
