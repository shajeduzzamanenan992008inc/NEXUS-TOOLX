#!/usr/bin/env bash
set -euo pipefail
BACKUP_DIR="${1:-./backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

if [[ "${DATABASE_URL:-}" == postgres* ]]; then
  echo "==> Backing up PostgreSQL database..."
  pg_dump "${DATABASE_URL/+psycopg/}" > "${BACKUP_DIR}/nexus_toolx_${STAMP}.sql"
  echo "Saved ${BACKUP_DIR}/nexus_toolx_${STAMP}.sql"
else
  echo "==> Backing up SQLite database..."
  cp ./data/nexus_toolx.db "${BACKUP_DIR}/nexus_toolx_${STAMP}.db"
  echo "Saved ${BACKUP_DIR}/nexus_toolx_${STAMP}.db"
fi
