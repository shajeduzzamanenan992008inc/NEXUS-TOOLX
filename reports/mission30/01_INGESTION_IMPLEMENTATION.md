# Mission 30 — Ingestion Implementation

## Overview

Direct, untested ingestion into the Temporary Registry with automated scanning,
testing and intelligent routing. Two approval modes: **All Allow** (automatic) and
**Ask** (user confirmation before import workflow).

## 1.1 Authorized External Agent Discovery

- External agents (Codex, Claude, other authorized agents) may connect to multiple
  MCP servers simultaneously and call tools from connected servers.
- NEXUS must have supported, authorized instrumentation to harvest tool discoveries:
  agent-provided events, gateway/proxy traces, or equivalent integration.
- Harvested data: tool definitions/schemas, versions, provenance, discovery evidence,
  source MCP server identity, execution/verification evidence.
- Privacy guardrails: never harvest credentials, secrets or unnecessary sensitive
  tool arguments.

**Key modules**: `engines/autonomous/import_policy.py`, `api/autonomous.py`

## 1.2 Immediate Temporary Registry Ingestion

### All Allow mode
- Automatically ingest eligible discovered tools into the **Temporary Registry**.
- Assign a unique ingestion ID (UUID).
- Record: source, timestamp, schema, version, provenance, discovery evidence.
- Place the tool in a **pending-scan** state.
- Schedule automated verification asynchronously (do NOT execute the tool
  during initial ingestion).

### Ask mode
- Follow the user's configured approval policy (`import_policy` table).
- Request confirmation before submitting the tool into the import workflow that
  requires approval.
- After approval: stage the tool in Temporary Registry and begin verification.
- Record: approvals, rejections, the identity/scope of the approving user.

### Idempotency
- The ingestion endpoint **must be idempotent**: duplicate events must not
  create uncontrolled duplicate records.
- Ingestion queue uses **idempotency keys** to deduplicate retries.

**Key modules**: `engines/mission30/ingestion.py`, `registry/registries.py`
(`RegistryStructureService.submit_to_temporary()`)

## 1.3 Durable Ingestion Queue

- **Persistent ingestion queue**: jobs stored in `mission30_ingestion_jobs` table
  (added by migration `0005_mission30.py`).
- **Retry with bounded exponential backoff**: configurable `max_retries` and
  `backoff_base_seconds` per-tool; each retry records attempt timestamp and
  error kind.
- **Idempotency keys**: per-tool deduplication prevents duplicate delivery.
- **Checkpoint and resume**: jobs can be checkpointed at pipeline stages; on
  worker restart, stale jobs are resumed from their last checkpoint.
- **Dead-letter handling**: permanently failed jobs (exhausted retries) are
  moved to a dead-letter queue with full error evidence; no silent data loss.
- **Crash recovery**: job state includes `checkpoint_data` JSONB field and
  `stage_progress`; on restart, the worker re-reads the last committed stage
  and continues.
- **Per-tool lifecycle status**: each `ToolRegistryRecord` tracks
  `registry_scope`, `trust_status`, `security_status`, `test_status`,
  `execution_status`, `lifecycle_status` — the single source of truth for
  where a tool currently resides.
- **Concurrent processing with resource limits**: semaphore-gated worker pool
  prevents over-subscription; configurable `max_concurrent_ingestions`.
- **Admin pause/resume and retry controls**: admin UI / API can pause the
  ingestion worker pool and resume; individual tool retries are controllable.

**Key modules**: `engines/mission30/ingestion.py`, `storage/models.py`
(`ToolRegistryRecord`, `Mission30IngestionJob`)

## 1.4 Ingestion API Endpoints

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `POST /api/v1/ingestion/stage` | POST | admin/operator | Stage a newly discovered tool in Temporary Registry (All Allow auto-stage or Ask pending) |
| `POST /api/v1/ingestion/approve` | POST | admin/operator | Approve a pending ingestion, moving tool from `pending_user_approval` to `verified_temporary` |
| `GET /api/v1/ingestion/job/{job_id}` | GET | admin/operator | Get status of an ingestion job |
| `GET /api/v1/ingestion/jobs` | GET | admin/operator | List ingestion jobs with pagination/filtering |

**RBAC**: All endpoints require `admin` or `operator` scope `ingestion:*`.

## 1.5 Verification Pipeline Entry

After ingestion staging, the 5-stage verification pipeline (see Phase 2) is
triggered asynchronously. The ingestion job transitions through:
`queued` → `processing` → `registry` → `dedup` → `verify` → `benchmark` →
`finalize` → `completed`/`quarantined`.

No unverified tool can run in production until the pipeline completes.