"""Permanent tool storage, collections, operations, backups and GitHub connections.

Revision ID: 0002_tool_storage_sync
Revises: 0001_initial_schema

The initial migration creates every current ORM table on a new database. This
revision therefore checks for existing objects before it adds them, so both new
and previously deployed databases upgrade safely.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

import storage.models  # noqa: F401
from storage.database import Base

revision = "0002_tool_storage_sync"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "tool_collections",
    "tool_collection_members",
    "tool_operations",
    "tool_backups",
    "github_connections",
)

TOOL_COLUMNS = {
    "canonical_id": lambda: sa.Column("canonical_id", sa.String(320), nullable=False, server_default=""),
    "source_repository": lambda: sa.Column("source_repository", sa.Text(), nullable=False, server_default=""),
    "source_mcp_server": lambda: sa.Column("source_mcp_server", sa.String(200), nullable=False, server_default=""),
    "original_tool_id": lambda: sa.Column("original_tool_id", sa.String(320), nullable=False, server_default=""),
    "runtime_requirements": lambda: sa.Column("runtime_requirements", sa.JSON(), nullable=False, server_default="{}"),
    "execution_status": lambda: sa.Column("execution_status", sa.String(32), nullable=False, server_default="enabled"),
    "lifecycle_status": lambda: sa.Column("lifecycle_status", sa.String(24), nullable=False, server_default="active"),
    "deprecated_at": lambda: sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
}

VERSION_COLUMNS = {
    "source_revision": lambda: sa.Column("source_revision", sa.String(160), nullable=False, server_default=""),
    "manifest": lambda: sa.Column("manifest", sa.JSON(), nullable=False, server_default="{}"),
    "dependencies": lambda: sa.Column("dependencies", sa.JSON(), nullable=False, server_default="[]"),
    "compatibility": lambda: sa.Column("compatibility", sa.JSON(), nullable=False, server_default="{}"),
    "integrity_hash": lambda: sa.Column("integrity_hash", sa.String(64), nullable=False, server_default=""),
}


def _columns(inspector, table: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if "tool_registry" in inspector.get_table_names():
        existing = _columns(inspector, "tool_registry")
        for name, factory in TOOL_COLUMNS.items():
            if name not in existing:
                op.add_column("tool_registry", factory())
        op.execute("UPDATE tool_registry SET canonical_id = COALESCE(NULLIF(canonical_id, ''), namespace || '.' || name)")
        op.execute(
            "UPDATE tool_registry SET execution_status = CASE "
            "WHEN trust_status IN ('APPROVED', 'VERIFIED', 'TESTED') AND source = 'native' THEN 'enabled' "
            "ELSE 'not_verified' END"
        )

    if "tool_versions" in inspector.get_table_names():
        existing = _columns(inspector, "tool_versions")
        for name, factory in VERSION_COLUMNS.items():
            if name not in existing:
                op.add_column("tool_versions", factory())
        op.execute("UPDATE tool_versions SET integrity_hash = COALESCE(NULLIF(integrity_hash, ''), code_hash)")

    existing_tables = set(inspector.get_table_names())
    for table in NEW_TABLES:
        if table not in existing_tables:
            Base.metadata.tables[table].create(bind=bind, checkfirst=True)

    inspector = inspect(bind)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("tool_registry")}
    if "ix_tool_registry_canonical" not in existing_indexes:
        op.create_index("ix_tool_registry_canonical", "tool_registry", ["tenant_id", "canonical_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    table_names = set(inspector.get_table_names())

    if "tool_registry" in table_names:
        indexes = {idx["name"] for idx in inspector.get_indexes("tool_registry")}
        if "ix_tool_registry_canonical" in indexes:
            op.drop_index("ix_tool_registry_canonical", table_name="tool_registry")
        existing = _columns(inspector, "tool_registry")
        with op.batch_alter_table("tool_registry") as batch:
            for name in TOOL_COLUMNS:
                if name in existing:
                    batch.drop_column(name)

    if "tool_versions" in table_names:
        existing = _columns(inspector, "tool_versions")
        with op.batch_alter_table("tool_versions") as batch:
            for name in VERSION_COLUMNS:
                if name in existing:
                    batch.drop_column(name)

    for table in reversed(NEW_TABLES):
        if table in table_names:
            Base.metadata.tables[table].drop(bind=bind, checkfirst=True)
