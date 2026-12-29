"""Typed environment-driven configuration for NEXUS TOOLX."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "NEXUS TOOLX"
    app_env: str = "development"
    app_debug: bool = False
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"

    database_url: str = "sqlite:///./data/nexus_toolx.db"
    redis_url: str = ""

    jwt_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    encryption_key: str = ""
    # Previous Encryption Key enables key rotation: new secrets encrypt with the current
    # key; existing ciphertext decrypts with the current key first, then this previous key.
    encryption_key_previous: str = ""
    default_autonomy_level: str = "L2"

    # When false (required in production), public registration cannot create new tenants.
    allow_tenant_self_signup: bool = True
    # When false, /docs, /redoc and /openapi.json are disabled.
    enable_api_docs: bool = True

    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    bootstrap_tenant_slug: str = "default"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    sandbox_timeout_seconds: float = 15.0
    sandbox_memory_mb: int = 256
    sandbox_cpu_seconds: int = 10
    sandbox_allow_network: bool = False
    sandbox_work_dir: str = "./data/sandbox"
    # Hardened container sandbox controls (Docker/Podman; never host fallback).
    sandbox_container_runtime: str = ""
    sandbox_container_image: str = ""
    sandbox_container_user: str = "65534:65534"
    sandbox_pids_limit: int = 64
    sandbox_cpu_limit: float = 1.0
    sandbox_output_max_bytes: int = 256000
    sandbox_isolation_attestation_file: str = "./data/sandbox/isolation_attestation.json"
    # Explicit sandbox backend selection. Development/test default is the built-in
    # isolated subprocess + AST analyzer. Production requires a registered hardened
    # backend (for example a container/microVM runtime) and fails closed otherwise;
    # there is no silent fallback to the development backend.
    sandbox_backend: str = "isolated_subprocess_ast_sandbox"
    backup_dir: str = "./backups"

    # Portable tool storage and import/export limits.
    tool_storage_dir: str = "./data/tool_storage"
    tool_max_upload_bytes: int = 25 * 1024 * 1024
    tool_max_zip_entries: int = 2000
    tool_max_uncompressed_bytes: int = 50 * 1024 * 1024
    tool_max_export_tools: int = 5000
    tool_max_export_bytes: int = 60 * 1024 * 1024

    # Autonomous tool intelligence (Mission 27) policies and limits.
    tool_generation_max_attempts: int = 3
    tool_generation_timeout_seconds: float = 30.0
    tool_generation_max_code_bytes: int = 200_000
    tool_verification_timeout_seconds: float = 15.0
    tool_verification_memory_mb: int = 256
    tool_verification_max_dependencies: int = 20
    tool_verification_latency_runs: int = 2
    tool_allow_external_dependencies: bool = False
    tool_require_approval_for_high_risk: bool = True
    tool_generation_auto_delegate: bool = True
    # Mission 27 policy: generated/delegated tools are NEVER auto-activated.
    # Activation is always an explicit admin/operator decision (and rollback is explicit).
    tool_generation_auto_activate: bool = False
    tool_benchmark_default_runs: int = 3
    tool_benchmark_max_runs: int = 10
    tool_benchmark_min_reliability: float = 0.85
    tool_benchmark_noise_tolerance: float = 0.02
    tool_benchmark_weights: str = "reliability=0.40,performance=0.25,code_quality=0.15,resource_efficiency=0.10,maintainability=0.10"
    tool_dedup_exact_threshold: float = 0.99
    tool_dedup_equivalent_threshold: float = 0.80
    tool_dedup_similar_threshold: float = 0.60
    tool_dedup_related_threshold: float = 0.35
    tool_dedup_schema_threshold: float = 0.80
    tool_dedup_behavior_threshold: float = 0.90
    tool_harvest_default_enabled: bool = True
    tool_harvest_allow_external_source_copy: bool = False
    tool_intelligence_rate_limit_per_minute: int = 240

    # License policy (enforced before executable/imported tool runs).
    # Empty allow-list denies only explicitly denied licenses; when set, tools must
    # declare a license on that list. UNLICENSED/NOASSERTION are denied when
    # TOOL_REQUIRE_DECLARED_LICENSE=true.
    tool_license_allowlist: str = ""
    tool_license_denylist: str = ""
    tool_require_declared_license: bool = False

    # API/general auth abuse protection (per-minute, per-client/principal).
    api_rate_limit_per_minute: int = 600
    auth_rate_limit_per_minute: int = 30
    register_rate_limit_per_minute: int = 10
    rate_limit_trust_forwarded_for: bool = False

    # GitHub App/user-token integration. Tokens can also be stored encrypted per
    # connection. No GitHub password is ever accepted or stored.
    github_api_base_url: str = "https://api.github.com"
    github_token: str = ""

    max_agent_depth: int = 4
    max_agent_iterations: int = 12
    max_workflow_timeout_seconds: float = 120.0
    max_tokens_per_task: int = 32000

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    ollama_base_url: str = "http://127.0.0.1:11434"

    # MCP gateway rate limiting (per-user/agent/session/tool, global, burst,
    # concurrency). Policy is admin-configurable via JSON file or API.
    mcp_rate_limit_enabled: bool = True
    mcp_rate_limit_policy_file: str = "./config/mcp_rate_limits.json"

    mcp_transport: str = "stdio"
    mcp_server_name: str = "nexus-toolx"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8765
    mcp_streamable_path: str = "/mcp"
    # Streamable HTTP is loopback-only unless an operator explicitly opts in.
    mcp_allow_remote_http: bool = False
    mcp_auth_issuer_url: str = "http://127.0.0.1:8765"
    mcp_http_require_auth: bool = True

    otel_service_name: str = "nexus-toolx"
    otel_exporter_otlp_endpoint: str = ""

    @field_validator("default_autonomy_level")
    @classmethod
    def validate_autonomy(cls, value: str) -> str:
        allowed = {"L0", "L1", "L2", "L3", "L4", "L5"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"default_autonomy_level must be one of {sorted(allowed)}")
        return upper

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def tool_license_allowlist_items(self) -> set[str]:
        return {item.strip().upper() for item in self.tool_license_allowlist.split(",") if item.strip()}

    @property
    def tool_license_denylist_items(self) -> set[str]:
        return {item.strip().upper() for item in self.tool_license_denylist.split(",") if item.strip()}

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def sandbox_path(self) -> Path:
        path = Path(self.sandbox_work_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def production_config_errors(self) -> list[str]:
        """Return blocking configuration errors for APP_ENV=production.

        These errors are enforced at API startup; they are never warnings only.
        """
        if not self.is_production:
            return []
        errors: list[str] = []
        if "jwt_secret" not in self.model_fields_set or len(self.jwt_secret) < 32 or "CHANGE_ME" in self.jwt_secret:
            errors.append("JWT_SECRET must be explicitly set to a strong random secret (>=32 chars) in production.")
        if not self.encryption_key or "CHANGE_ME" in self.encryption_key or len(self.encryption_key) < 32:
            errors.append("ENCRYPTION_KEY must be explicitly set to a strong secret (>=32 chars) in production.")
        if self.app_debug:
            errors.append("APP_DEBUG must be false in production.")
        if "*" in self.cors_origin_list:
            errors.append("CORS_ORIGINS must list explicit origins (wildcard '*' is unsafe with credentials).")
        if self.sandbox_allow_network:
            errors.append("SANDBOX_ALLOW_NETWORK must be false in production.")
        if self.allow_tenant_self_signup:
            errors.append("ALLOW_TENANT_SELF_SIGNUP must be false in production (use bootstrap admin or invites).")
        if self.enable_api_docs:
            errors.append("ENABLE_API_DOCS must be false in production unless explicitly approved.")
        if self.database_url.startswith("sqlite"):
            errors.append("PostgreSQL is required for production instead of SQLite.")
        if not self.redis_url:
            errors.append("REDIS_URL must be set for production distributed coordination.")
        if self.mcp_transport == "streamable-http" and not self.mcp_http_require_auth:
            errors.append("MCP_HTTP_REQUIRE_AUTH must be true for production streamable-http MCP.")
        if self.mcp_transport == "streamable-http" and self.mcp_host.strip().lower() not in {"127.0.0.1", "localhost", "::1"} and not self.mcp_allow_remote_http:
            errors.append(
                "MCP_HOST must bind to loopback in production unless MCP_ALLOW_REMOTE_HTTP=true is explicitly set behind TLS."
            )
        return errors

    def validate_production_safety(self) -> list[str]:
        """Return security warnings when production settings are weak or non-ideal."""
        warnings: list[str] = []
        if self.is_production:
            warnings.extend(self.production_config_errors())
            if self.database_url.startswith("sqlite"):
                warnings.append("PostgreSQL is strongly recommended for production instead of SQLite.")
            if not self.redis_url:
                warnings.append("REDIS_URL is not set; cache and rate-limited paths use the process-local memory backend.")
            if self.mcp_allow_remote_http:
                warnings.append(
                    "MCP_ALLOW_REMOTE_HTTP=true: terminate TLS and enforce network access controls in front of the MCP gateway."
                )
        return warnings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (used in tests after monkeypatching env vars)."""
    get_settings.cache_clear()
