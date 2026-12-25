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
    default_autonomy_level: str = "L2"

    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    bootstrap_tenant_slug: str = "default"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    sandbox_timeout_seconds: float = 15.0
    sandbox_memory_mb: int = 256
    sandbox_cpu_seconds: int = 10
    sandbox_allow_network: bool = False
    sandbox_work_dir: str = "./data/sandbox"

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

    mcp_transport: str = "stdio"
    mcp_server_name: str = "nexus-toolx"
    mcp_streamable_path: str = "/mcp"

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
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def sandbox_path(self) -> Path:
        path = Path(self.sandbox_work_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def validate_production_safety(self) -> list[str]:
        """Return security warnings when critical production settings are weak."""
        warnings: list[str] = []
        if self.is_production:
            if len(self.jwt_secret) < 32 or "CHANGE_ME" in self.jwt_secret:
                warnings.append("JWT_SECRET must be a strong random secret (>=32 chars) in production.")
            if self.database_url.startswith("sqlite"):
                warnings.append("PostgreSQL is strongly recommended for production instead of SQLite.")
            if not self.encryption_key or "CHANGE_ME" in self.encryption_key:
                warnings.append("ENCRYPTION_KEY should be set in production for credential isolation.")
            if self.sandbox_allow_network:
                warnings.append("SANDBOX_ALLOW_NETWORK is enabled in production.")
        return warnings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (used in tests after monkeypatching env vars)."""
    get_settings.cache_clear()
