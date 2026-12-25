-- NEXUS TOOLX — 002 Optional pgvector Semantic Search Migration (Up)
-- Requires the pgvector PostgreSQL extension to be installed on the server.

BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE memory_records
    ADD COLUMN IF NOT EXISTS embedding_vec vector(384);

CREATE INDEX IF NOT EXISTS ix_memory_records_embedding_vec
    ON memory_records USING ivfflat (embedding_vec vector_cosine_ops)
    WITH (lists = 100);

COMMIT;
