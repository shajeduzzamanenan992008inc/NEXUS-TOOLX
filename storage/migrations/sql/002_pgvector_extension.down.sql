-- NEXUS TOOLX — 002 Optional pgvector Semantic Search Migration (Down)

BEGIN;

DROP INDEX IF EXISTS ix_memory_records_embedding_vec;
ALTER TABLE memory_records DROP COLUMN IF EXISTS embedding_vec;

COMMIT;
