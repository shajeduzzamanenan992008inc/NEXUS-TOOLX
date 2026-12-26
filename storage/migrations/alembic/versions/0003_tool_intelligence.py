"""Autonomous tool intelligence tables (Mission 27).

Revision ID: 0003_tool_intelligence
Revises: 0002_tool_storage_sync

These tables extend the existing tool registry with generation, delegation,
verification, security findings, harvesting provenance, duplicate analysis,
benchmarking, selection decisions, lifecycle, activation/rollback history and
platform event backing. The migration is additive and idempotent: a fresh
database already created from the ORM metadata is left untouched, while an
existing database at revision 0002 receives the new tables safely.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

import storage.models  # noqa: F401
from storage.database import Base

revision = "0003_tool_intelligence"
down_revision = "0002_tool_storage_sync"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "tool_generation_tasks",
    "tool_generation_attempts",
    "agent_delegations",
    "tool_verification_runs",
    "tool_security_findings",
    "tool_benchmark_runs",
    "tool_benchmark_measurements",
    "tool_duplicate_relationships",
    "tool_selection_decisions",
    "tool_activation_history",
    "tool_rollback_history",
    "tool_lifecycle_events",
    "tool_harvest_events",
    "platform_events",
)

# Children before parents so foreign keys never block a downgrade.
DROP_ORDER = (
    "tool_security_findings",
    "tool_generation_attempts",
    "tool_benchmark_measurements",
    "agent_delegations",
    "tool_generation_tasks",
    "tool_verification_runs",
    "tool_benchmark_runs",
    "tool_duplicate_relationships",
    "tool_selection_decisions",
    "tool_activation_history",
    "tool_rollback_history",
    "tool_lifecycle_events",
    "tool_harvest_events",
    "platform_events",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    for table in NEW_TABLES:
        if table not in existing_tables:
            Base.metadata.tables[table].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    table_names = set(inspector.get_table_names())
    for table in DROP_ORDER:
        if table in table_names:
            Base.metadata.tables[table].drop(bind=bind, checkfirst=True)
