-- NEXUS TOOLX — 001 Initial Normalized PostgreSQL Schema (Up Migration)
-- Covers all 27 core tables plus api_keys, sessions, memory_versions,
-- improvement_proposals, and evaluation_runs.

BEGIN;

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS tenants (
    id              VARCHAR(36) PRIMARY KEY,
    slug            VARCHAR(80) NOT NULL UNIQUE,
    name            VARCHAR(200) NOT NULL,
    status          VARCHAR(32) NOT NULL DEFAULT 'active',
    default_autonomy VARCHAR(8) NOT NULL DEFAULT 'L2',
    settings        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email           VARCHAR(255) NOT NULL,
    display_name    VARCHAR(200) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    role            VARCHAR(32) NOT NULL DEFAULT 'member',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, email)
);
CREATE INDEX IF NOT EXISTS ix_users_tenant_role ON users(tenant_id, role);

CREATE TABLE IF NOT EXISTS projects (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    owner_user_id   VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    slug            VARCHAR(100) NOT NULL,
    name            VARCHAR(200) NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    autonomy_level  VARCHAR(8) NOT NULL DEFAULT 'L2',
    settings        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, slug)
);
CREATE INDEX IF NOT EXISTS ix_projects_tenant ON projects(tenant_id);

CREATE TABLE IF NOT EXISTS agents (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    name            VARCHAR(160) NOT NULL,
    agent_type      VARCHAR(64) NOT NULL,
    platform        VARCHAR(64) NOT NULL DEFAULT 'custom',
    role_summary    TEXT NOT NULL DEFAULT '',
    autonomy_level  VARCHAR(8) NOT NULL DEFAULT 'L2',
    scopes          JSONB NOT NULL DEFAULT '[]'::jsonb,
    status          VARCHAR(32) NOT NULL DEFAULT 'active',
    last_seen_at    TIMESTAMPTZ,
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, name)
);
CREATE INDEX IF NOT EXISTS ix_agents_tenant_type ON agents(tenant_id, agent_type);

CREATE TABLE IF NOT EXISTS agent_capabilities (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    agent_id        VARCHAR(36) NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    capability      VARCHAR(128) NOT NULL,
    proficiency     DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    verified        BOOLEAN NOT NULL DEFAULT FALSE,
    constraints     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (agent_id, capability)
);

CREATE TABLE IF NOT EXISTS api_keys (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id         VARCHAR(36) REFERENCES users(id) ON DELETE CASCADE,
    agent_id        VARCHAR(36) REFERENCES agents(id) ON DELETE CASCADE,
    name            VARCHAR(160) NOT NULL,
    key_prefix      VARCHAR(24) NOT NULL,
    key_hash        VARCHAR(128) NOT NULL UNIQUE,
    scopes          JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_revoked      BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at      TIMESTAMPTZ,
    last_used_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_api_keys_tenant ON api_keys(tenant_id);

CREATE TABLE IF NOT EXISTS sessions (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id         VARCHAR(36) REFERENCES users(id) ON DELETE CASCADE,
    agent_id        VARCHAR(36) REFERENCES agents(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    transport       VARCHAR(32) NOT NULL DEFAULT 'http',
    autonomy_level  VARCHAR(8) NOT NULL DEFAULT 'L2',
    scopes          JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ,
    ended_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_sessions_tenant_active ON sessions(tenant_id, is_active);

CREATE TABLE IF NOT EXISTS model_providers (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name            VARCHAR(120) NOT NULL,
    provider_type   VARCHAR(64) NOT NULL,
    base_url        VARCHAR(500) NOT NULL,
    api_key_env     VARCHAR(120),
    is_local        BOOLEAN NOT NULL DEFAULT FALSE,
    privacy_tier    VARCHAR(32) NOT NULL DEFAULT 'standard',
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    health_status   VARCHAR(32) NOT NULL DEFAULT 'unknown',
    rate_limit_rpm  INTEGER NOT NULL DEFAULT 60,
    timeout_seconds DOUBLE PRECISION NOT NULL DEFAULT 30.0,
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS model_profiles (
    id                  VARCHAR(36) PRIMARY KEY,
    tenant_id           VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    provider_id         VARCHAR(36) NOT NULL REFERENCES model_providers(id) ON DELETE CASCADE,
    model_id            VARCHAR(200) NOT NULL,
    display_name        VARCHAR(200) NOT NULL,
    task_strengths      JSONB NOT NULL DEFAULT '[]'::jsonb,
    reasoning_score     DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    coding_score        DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    multimodal          BOOLEAN NOT NULL DEFAULT FALSE,
    context_window      INTEGER NOT NULL DEFAULT 8192,
    latency_ms_estimate DOUBLE PRECISION NOT NULL DEFAULT 1000.0,
    cost_per_1k_input   DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    cost_per_1k_output  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    reliability_score   DOUBLE PRECISION NOT NULL DEFAULT 0.9,
    verified_capabilities BOOLEAN NOT NULL DEFAULT FALSE,
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (provider_id, model_id)
);

CREATE TABLE IF NOT EXISTS tool_registry (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    owner_user_id   VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    registry_scope  VARCHAR(24) NOT NULL DEFAULT 'personal',
    namespace       VARCHAR(160) NOT NULL,
    name            VARCHAR(160) NOT NULL,
    description     TEXT NOT NULL,
    category        VARCHAR(64) NOT NULL,
    source          VARCHAR(32) NOT NULL DEFAULT 'native',
    creator         VARCHAR(160) NOT NULL DEFAULT 'system',
    version         VARCHAR(48) NOT NULL DEFAULT '1.0.0',
    trust_status    VARCHAR(24) NOT NULL DEFAULT 'UNTRUSTED',
    security_status VARCHAR(32) NOT NULL DEFAULT 'pending',
    test_status     VARCHAR(32) NOT NULL DEFAULT 'pending',
    is_revoked      BOOLEAN NOT NULL DEFAULT FALSE,
    is_benchmark    BOOLEAN NOT NULL DEFAULT FALSE,
    input_schema    JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_schema   JSONB NOT NULL DEFAULT '{}'::jsonb,
    compatibility   JSONB NOT NULL DEFAULT '{}'::jsonb,
    tags            JSONB NOT NULL DEFAULT '[]'::jsonb,
    usage_count     INTEGER NOT NULL DEFAULT 0,
    error_count     INTEGER NOT NULL DEFAULT 0,
    avg_latency_ms  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    dedup_hash      VARCHAR(64) NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, registry_scope, namespace, name)
);
CREATE INDEX IF NOT EXISTS ix_tool_registry_scope_cat ON tool_registry(tenant_id, registry_scope, category);
CREATE INDEX IF NOT EXISTS ix_tool_registry_trust ON tool_registry(trust_status, is_revoked);
CREATE INDEX IF NOT EXISTS ix_tool_registry_dedup ON tool_registry(dedup_hash);

CREATE TABLE IF NOT EXISTS tool_versions (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    tool_id         VARCHAR(36) NOT NULL REFERENCES tool_registry(id) ON DELETE CASCADE,
    version         VARCHAR(48) NOT NULL,
    changelog       TEXT NOT NULL DEFAULT '',
    source_code     TEXT,
    code_hash       VARCHAR(64) NOT NULL DEFAULT '',
    input_schema    JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_schema   JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      VARCHAR(160) NOT NULL DEFAULT 'system',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tool_id, version)
);

CREATE TABLE IF NOT EXISTS tool_dependencies (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    tool_id         VARCHAR(36) NOT NULL REFERENCES tool_registry(id) ON DELETE CASCADE,
    package_name    VARCHAR(160) NOT NULL,
    version_spec    VARCHAR(80) NOT NULL DEFAULT '',
    dep_type        VARCHAR(32) NOT NULL DEFAULT 'runtime',
    approved        BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tool_permissions (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    tool_id         VARCHAR(36) NOT NULL REFERENCES tool_registry(id) ON DELETE CASCADE,
    permission      VARCHAR(128) NOT NULL,
    risk_level      VARCHAR(24) NOT NULL DEFAULT 'low',
    required_autonomy VARCHAR(8) NOT NULL DEFAULT 'L2',
    justification   TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tool_id, permission)
);

CREATE TABLE IF NOT EXISTS tool_provenance (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    tool_id         VARCHAR(36) NOT NULL REFERENCES tool_registry(id) ON DELETE CASCADE,
    origin_type     VARCHAR(64) NOT NULL,
    origin_ref      TEXT NOT NULL DEFAULT '',
    license_spdx    VARCHAR(80) NOT NULL DEFAULT 'UNLICENSED',
    author_identity VARCHAR(200) NOT NULL DEFAULT '',
    artifact_sha256 VARCHAR(64) NOT NULL DEFAULT '',
    verified_at     TIMESTAMPTZ,
    notes           JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tool_tests (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    tool_id         VARCHAR(36) NOT NULL REFERENCES tool_registry(id) ON DELETE CASCADE,
    version         VARCHAR(48) NOT NULL,
    test_suite      VARCHAR(120) NOT NULL,
    status          VARCHAR(24) NOT NULL,
    passed_count    INTEGER NOT NULL DEFAULT 0,
    failed_count    INTEGER NOT NULL DEFAULT 0,
    duration_ms     DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    details         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tool_executions (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    tool_id         VARCHAR(36) NOT NULL REFERENCES tool_registry(id) ON DELETE CASCADE,
    actor_id        VARCHAR(160) NOT NULL DEFAULT '',
    session_id      VARCHAR(36),
    input_payload   JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_payload  JSONB,
    status          VARCHAR(24) NOT NULL,
    error_message   TEXT,
    sandbox_mode    VARCHAR(32) NOT NULL DEFAULT 'native',
    duration_ms     DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_tool_executions_tenant_tool ON tool_executions(tenant_id, tool_id);

CREATE TABLE IF NOT EXISTS tool_imports (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    source_agent_id VARCHAR(36) REFERENCES agents(id) ON DELETE SET NULL,
    tool_id         VARCHAR(36) REFERENCES tool_registry(id) ON DELETE SET NULL,
    import_format   VARCHAR(48) NOT NULL,
    status          VARCHAR(32) NOT NULL,
    validation_report JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_hash    VARCHAR(64) NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS mcp_connections (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    name            VARCHAR(160) NOT NULL,
    transport       VARCHAR(32) NOT NULL,
    endpoint        TEXT NOT NULL,
    auth_type       VARCHAR(32) NOT NULL DEFAULT 'none',
    credential_ref  TEXT,
    health_status   VARCHAR(32) NOT NULL DEFAULT 'unknown',
    is_enabled      BOOLEAN NOT NULL DEFAULT TRUE,
    is_revoked      BOOLEAN NOT NULL DEFAULT FALSE,
    timeout_seconds DOUBLE PRECISION NOT NULL DEFAULT 20.0,
    rate_limit_rpm  INTEGER NOT NULL DEFAULT 60,
    discovered_tools_count INTEGER NOT NULL DEFAULT 0,
    last_sync_at    TIMESTAMPTZ,
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS workflows (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    name            VARCHAR(160) NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    version         VARCHAR(48) NOT NULL DEFAULT '1.0.0',
    graph_json      JSONB NOT NULL DEFAULT '{}'::jsonb,
    validation_status VARCHAR(32) NOT NULL DEFAULT 'pending',
    created_by      VARCHAR(160) NOT NULL DEFAULT 'system',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS workflow_executions (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    workflow_id     VARCHAR(36) NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
    actor_id        VARCHAR(160) NOT NULL DEFAULT '',
    status          VARCHAR(32) NOT NULL,
    input_payload   JSONB NOT NULL DEFAULT '{}'::jsonb,
    step_results    JSONB NOT NULL DEFAULT '[]'::jsonb,
    output_payload  JSONB,
    error_message   TEXT,
    duration_ms     DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at     TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS memory_records (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    agent_id        VARCHAR(36) REFERENCES agents(id) ON DELETE SET NULL,
    tool_id         VARCHAR(36) REFERENCES tool_registry(id) ON DELETE SET NULL,
    category        VARCHAR(32) NOT NULL,
    title           VARCHAR(240) NOT NULL,
    content         TEXT NOT NULL,
    source          TEXT NOT NULL DEFAULT '',
    confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.7,
    version         INTEGER NOT NULL DEFAULT 1,
    embedding_json  JSONB,
    tags            JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_deleted      BOOLEAN NOT NULL DEFAULT FALSE,
    contradicts_id  VARCHAR(36),
    expires_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_memory_tenant_cat ON memory_records(tenant_id, category, is_deleted);

CREATE TABLE IF NOT EXISTS memory_versions (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    memory_id       VARCHAR(36) NOT NULL REFERENCES memory_records(id) ON DELETE CASCADE,
    version         INTEGER NOT NULL,
    content         TEXT NOT NULL,
    confidence      DOUBLE PRECISION NOT NULL,
    reason          TEXT NOT NULL DEFAULT '',
    changed_by      VARCHAR(160) NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (memory_id, version)
);

CREATE TABLE IF NOT EXISTS knowledge_entities (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    entity_type     VARCHAR(64) NOT NULL,
    name            VARCHAR(240) NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    properties      JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.8,
    source          TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, entity_type, name)
);

CREATE TABLE IF NOT EXISTS knowledge_relationships (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_id       VARCHAR(36) NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
    target_id       VARCHAR(36) NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
    relation_type   VARCHAR(80) NOT NULL,
    weight          DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.8,
    evidence        TEXT NOT NULL DEFAULT '',
    properties      JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_kg_rel_tenant ON knowledge_relationships(tenant_id, relation_type);

CREATE TABLE IF NOT EXISTS research_sources (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    title           VARCHAR(300) NOT NULL,
    url             TEXT NOT NULL DEFAULT '',
    source_type     VARCHAR(48) NOT NULL DEFAULT 'document',
    credibility_score DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    epistemic_label VARCHAR(24) NOT NULL DEFAULT 'hypothesis',
    excerpt         TEXT NOT NULL DEFAULT '',
    citation        TEXT NOT NULL DEFAULT '',
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    project_id      VARCHAR(36) REFERENCES projects(id) ON DELETE SET NULL,
    requested_by    VARCHAR(160) NOT NULL,
    action_type     VARCHAR(80) NOT NULL,
    target_type     VARCHAR(64) NOT NULL,
    target_id       VARCHAR(64) NOT NULL,
    risk_level      VARCHAR(24) NOT NULL DEFAULT 'medium',
    status          VARCHAR(24) NOT NULL DEFAULT 'pending',
    summary         TEXT NOT NULL,
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    decided_by      VARCHAR(160),
    decision_note   TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at      TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_approvals_tenant_status ON approval_requests(tenant_id, status);

CREATE TABLE IF NOT EXISTS audit_events (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    actor_id        VARCHAR(160) NOT NULL,
    actor_type      VARCHAR(32) NOT NULL DEFAULT 'user',
    action          VARCHAR(120) NOT NULL,
    resource_type   VARCHAR(64) NOT NULL,
    resource_id     VARCHAR(64) NOT NULL DEFAULT '',
    outcome         VARCHAR(24) NOT NULL DEFAULT 'success',
    details         JSONB NOT NULL DEFAULT '{}'::jsonb,
    correlation_id  VARCHAR(64) NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_audit_tenant_created ON audit_events(tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS security_events (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    severity        VARCHAR(24) NOT NULL,
    event_type      VARCHAR(80) NOT NULL,
    actor_id        VARCHAR(160) NOT NULL DEFAULT '',
    target          VARCHAR(200) NOT NULL DEFAULT '',
    blocked         BOOLEAN NOT NULL DEFAULT TRUE,
    message         TEXT NOT NULL,
    details         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_security_tenant_sev ON security_events(tenant_id, severity);

CREATE TABLE IF NOT EXISTS background_jobs (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    job_type        VARCHAR(80) NOT NULL,
    status          VARCHAR(24) NOT NULL DEFAULT 'queued',
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    result          JSONB,
    error_message   TEXT,
    attempts        INTEGER NOT NULL DEFAULT 0,
    max_attempts    INTEGER NOT NULL DEFAULT 3,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS usage_metrics (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    metric_name     VARCHAR(120) NOT NULL,
    metric_value    DOUBLE PRECISION NOT NULL,
    unit            VARCHAR(32) NOT NULL DEFAULT 'count',
    dimensions      JSONB NOT NULL DEFAULT '{}'::jsonb,
    recorded_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_usage_tenant_metric ON usage_metrics(tenant_id, metric_name);

CREATE TABLE IF NOT EXISTS improvement_proposals (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    category        VARCHAR(48) NOT NULL,
    title           VARCHAR(240) NOT NULL,
    evidence_summary TEXT NOT NULL,
    proposed_change JSONB NOT NULL DEFAULT '{}'::jsonb,
    baseline_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    candidate_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    status          VARCHAR(32) NOT NULL DEFAULT 'proposed',
    approved_by     VARCHAR(160),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(36) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    target_type     VARCHAR(48) NOT NULL,
    target_id       VARCHAR(64) NOT NULL DEFAULT '',
    suite_name      VARCHAR(120) NOT NULL,
    status          VARCHAR(24) NOT NULL,
    score           DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    metrics         JSONB NOT NULL DEFAULT '{}'::jsonb,
    comparison      JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMIT;
