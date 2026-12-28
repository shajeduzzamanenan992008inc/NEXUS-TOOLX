"""Autonomous mission, specialist task, external authorization and import tables.

Revision ID: 0004_autonomous_agents
Revises: 0003_tool_intelligence

Additive and idempotent: fresh databases created from ORM metadata are left
untouched while existing databases at 0003 receive the new tables safely.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import inspect

import storage.models  # noqa: F401
from storage.database import Base

revision = "0004_autonomous_agents"
down_revision = "0003_tool_intelligence"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "autonomous_missions",
    "autonomous_mission_tasks",
    "external_agent_authorizations",
    "external_import_requests",
)

DROP_ORDER = (
    "autonomous_mission_tasks",
    "external_import_requests",
    "external_agent_authorizations",
    "autonomous_missions",
)


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table in NEW_TABLES:
        if table not in existing:
            Base.metadata.tables[table].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table in DROP_ORDER:
        if table in existing:
            Base.metadata.tables[table].drop(bind=bind, checkfirst=True)
