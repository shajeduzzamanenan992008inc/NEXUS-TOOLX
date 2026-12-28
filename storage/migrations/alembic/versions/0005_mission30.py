"""Mission 30 additive tables.

Revision ID: 0005_mission30
Revises: 0004_autonomous_agents

Idempotent and additive: fresh databases created from ORM metadata are left
untouched while existing databases receive the Mission 30 tables safely.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import inspect

import storage.models  # noqa: F401
from storage.database import Base

revision = "0005_mission30"
down_revision = "0004_autonomous_agents"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "mission30_ingestion_jobs",
    "mission30_registry_transitions",
    "mission30_remediation_cases",
    "mission30_quarantine_collaborations",
    "mission30_quarantine_messages",
    "mission30_provider_policies",
    "mission30_provider_usage",
    "mission30_learning_versions",
    "mission30_learning_evaluations",
)

# Children before parents so foreign keys never block a downgrade.
DROP_ORDER = (
    "mission30_learning_evaluations",
    "mission30_learning_versions",
    "mission30_provider_usage",
    "mission30_provider_policies",
    "mission30_quarantine_messages",
    "mission30_quarantine_collaborations",
    "mission30_remediation_cases",
    "mission30_registry_transitions",
    "mission30_ingestion_jobs",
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
