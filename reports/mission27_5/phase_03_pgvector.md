# Phase 3 — pgvector Provisioning

**Objective:** Verify pgvector extension availability and compatibility with PostgreSQL 18 for NEXUS TOOLX vector capabilities (semantic tool discovery, knowledge retrieval).

---

## 3.1 Discovery

| Property | Status |
|---|---|
| PostgreSQL version | 18.7 (native Windows installation, running on port 5432) |
| pgvector extension files found in `C:\Program Files\PostgreSQL\18` | **NOT FOUND** |
| pgvector shared library (`vector.so`/`vector.dll`) | Not found in lib directory |
| pgvector SQL extension files | Not found in share/extension directory |
| PostgreSQL docker image alternative | `pgvector/pgvector:pg16` in `docker-compose.yml` — but Docker is blocked (phase_01_docker.md) |

**Findings:** pgvector extension is NOT installed on this PostgreSQL 18 instance. The native PostgreSQL installation at `C:\Program Files\PostgreSQL\18` contains only core PostgreSQL binaries — no pgvector extension shared library or SQL files.

---

## 3.2 pgvector Installation Requirements

To enable pgvector, one of the following is required:

| Path | Viability | Notes |
|---|---|---|
| Windows native pgvector binaries (compiled from source) | Requires build tools (cmake, gcc, etc.) not installed | Not readily available as an official package |
| pgvector package via package manager | Not available via chocolatey/winget confirmed yet | Requires admin rights |
| Docker-based pgvector (pgvector/pgvector:pg16) | Docker Desktop blocked (virtualization disabled) | Blocked per phase_01_docker.md |
| Post-install pgvector from pre-built Windows release | Not found in standard locations | Requires user-provided build/admin access |

**Per mission rules:** "Do not silently substitute an unrelated vector implementation." pgvector must be verified via the actual provider/model configuration.

---

## 3.3 Existing Vector Code Inspection

| File | Finding |
|---|---|
| `storage/models.py` | `MemoryRecord.embedding_json: Mapped[list[float] | None]` — stores embeddings as JSON array |
| `core/Self_autonomous_evolution.py` | (not yet read — pending) |
| `core/intelligence/knowledge_index.py` | Potential vector search implementation |
| `docker-compose.yml` | Uses `pgvector/pgvector:pg16` — indicates intended pgvector integration |
| `storage/database.py` | SQLAlchemy with `normalize_database_url()` for PostgreSQL |

---

## 3.4 Alternative Vector Strategies

| Approach | Viability |
|---|---|
| Native PostgreSQL + pgvector extension | **PENDING** — requires pgvector installation + credentials |
| JSON-array embeddings stored in PostgreSQL | **ALREADY IMPLEMENTED** via `MemoryRecord.embedding_json` — similarity queries would need application-side computation (not database-side vector search) |
| Application-side cosine similarity | Possible fallback for development mode |
| External vector store (Qdrant, Milvus, etc.) | Would create duplicate infrastructure — NOT acceptable per non-negotiable rules |

**Decision:** pgvector remains blocked until extension installation is possible. The application's `MemoryRecord.embedding_json` column provides application-side storage but not database-side vector search/indexes.

---

## 3.5 Commands Executed

```bash
# Search for pgvector files in PostgreSQL installation
find "/c/Program Files/PostgreSQL/18" -iname "*vector*" 2>/dev/null
# Result: No pgvector shared library found (only pgAdmin python packages with "vector" in names)

# Inspected pg_hba.conf for authentication mode
cat "/c/Program Files/PostgreSQL/18/data/pg_hba.conf"
# Result: scram-sha-256 for all connections (requires postgres password)

# Inspected pgvector-related sections in code
grep -r "vector" D:/FTP/NEXUS-TOOLX/storage/models.py D:/FTP/NEXUS-TOOLX/core/Self_autonomous_evolution.py
# Result: MemoryRecord.embedding_json stores embeddings as JSON array
```

---

## 3.6 Final Status

**Phase 3:** pgvector **BLOCKED** pending:
1. PostgreSQL superuser credentials (to connect and create extension)
2. pgvector extension installation (not present on system)
3. Build tools or package access to install pgvector on Windows

**What can proceed without pgvector:**
- Application-side embedding storage via `MemoryRecord.embedding_json` (JSON array column)
- Application-side similarity computation using stored JSON arrays
- Vector search via application code (not database-native)

**Unresolved issues:**
- pgvector extension not installed on PostgreSQL 18
- Cannot verify pgvector compatibility without database access
- No official Windows pgvector package readily available

**Next steps:**
1. User provides PostgreSQL credentials locally
2. User installs pgvector extension (build from source or package)
3. Verify `CREATE EXTENSION vector;` works in nexus_toolx database
4. Configure vector dimensions based on actual embedding model