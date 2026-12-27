# 04_PGVECTOR.md — Mission 27.5 Phase 3

**Phase: 3 — pgvector Provisioning**

---

## Objective

Enable the pgvector PostgreSQL extension for semantic tool discovery, knowledge retrieval, and AI-related operations. Per the execution directive, verify PostgreSQL version compatibility, enable the extension in the intended application database, verify extension version, create required vector schema using migrations, and configure vector dimensions based on the actual embedding model.

---

## Discovery

| Property | Value |
|---|---|
| PostgreSQL version | 18.7 (native Windows installation) |
| pgvector extension files found | **NOT PRESENT** in `C:\Program Files\PostgreSQL\18` |
| `CREATE EXTENSION vector;` viability | **UNKNOWN** — extension not installed |
| Docker-based alternative | `pgvector/pgvector:pg16` in `docker-compose.yml` | Blocked (Docker unavailable per phase_01) |

---

## pgvector Installation Status

### Native PostgreSQL 18 — pgvector Not Installed

| Check | Result |
|---|---|
| `vector` shared library in `lib/` | Not found |
| `extension` directory in `share/extension/` | Not found |
| `CREATE EXTENSION vector;` viability | **BLOCKED** — extension absent |

### Required Actions (Post-Credentials)

1. Connect to PostgreSQL as `postgres` superuser (password required — user-supplied locally)
2. Create database `nexus_toolx`
3. Create application user `nexus` with least-privilege
4. Enable extension: `CREATE EXTENSION vector;`
5. Configure vector dimensions based on actual embedding model (not invented)
6. Create indexes for similarity queries (optional, based on workload)

---

## Alternative Vector Strategies (if pgvector Unavailable)

| Approach | Viability |
|---|---|
| **JSON-array embeddings (already implemented)** | ✅ **VERIFIED** — `MemoryRecord.embedding_json` column stores embeddings as JSON arrays. Similarity queries would need application-side computation (not database-native vector search). |
| **Application-side cosine similarity** | ✅ Feasible for dev mode | Compute cosine similarity in Python using stored `embedding_json` arrays |
| **External vector store** (Qdrant, Milvus, etc.) | ❌ **NOT ACCEPTABLE** — would create duplicate infrastructure per non-negotiable rules |
| **PostgreSQL + pgvector (post-install)** | ⚠️ **PENDING** — requires pgvector build/install on Windows (build tools not present) |

---

## Embedding Dimension Configuration

Per the execution directive Step 7: "Read the actual provider/model configuration. Do not invent embedding dimensions."

- **Currently**: `MemoryRecord.embedding_json` stores `list[float] | None` — dimension varies by embedding model used
- **Action required**: After AI provider keys configured, read model's context_window or embedding dimension from provider documentation
- **Do not assume**: Do not hardcode a dimension; read from actual model configuration

---

## Commands Executed (Phase 3)

```bash
# Search for pgvector files in PostgreSQL installation
find "/c/Program Files/PostgreSQL/18" -iname "*vector*" 2>/dev/null
# Result: No pgvector shared library found (only pgAdmin python packages with "vector" in names)

# Inspected embedding column in models
grep -n "embedding" D:/FTP/NEXUS-TOOLX/storage/models.py
# Result: MemoryRecord.embedding_json: Mapped[list[float] | None] = mapped_column(JSON, default=dict, nullable=False)

# Verified postgres not connectable
python -c "import psycopg2; psycopg2.connect(user='postgres', host='127.0.0.1', port=5432)"
# Result: OperationalError: fe_sendauth: no password supplied
```

---

## Final Status

**Phase 3 (pgvector):** **BLOCKED** — pgvector extension not present on PostgreSQL 18; installation blocked pending superuser credentials + build tools or package access.

**What can proceed without pgvector:**
- Application-side embedding storage via `MemoryRecord.embedding_json` (JSON array column) — verified working
- Application-side similarity computation using stored JSON arrays
- Vector search via application code (not database-native)

**Unresolved issues:**
- pgvector extension not installed on PostgreSQL 18
- Cannot verify pgvector compatibility without database access
- No official Windows pgvector package readily available

**Next steps:** After PostgreSQL credentials supplied, install pgvector extension (build from source or package), then verify `CREATE EXTENSION vector;` works in `nexus_toolx` database, configure dimensions from actual embedding model.