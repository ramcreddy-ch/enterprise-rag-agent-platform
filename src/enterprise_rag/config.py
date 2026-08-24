"""Centralized settings, loaded from environment variables (.env in dev)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "enterprise-rag-agent-platform"
    environment: str = "development"
    log_level: str = "INFO"
    api_port: int = 8080

    # LLM
    llm_provider: str = "fake"  # fake | anthropic
    anthropic_api_key: str = "sk-ant-changeme"
    llm_synthesis_model: str = "claude-sonnet-5"
    llm_classification_model: str = "claude-haiku-4-5"

    # Embeddings (Anthropic has no first-party embeddings API; production
    # deployments point this at Voyage AI, Anthropic's recommended embedding
    # partner, or an in-VPC embedding service. "fake" is deterministic and
    # used for local dev/CI so tests never require network access.)
    embedding_provider: str = "fake"  # fake | voyage
    embedding_dim: int = 384
    voyage_api_key: str = "pa-changeme"
    voyage_model: str = "voyage-3-large"

    # Search backend
    search_backend: str = "fake"  # fake | opensearch
    opensearch_host: str = "localhost"
    opensearch_port: int = 9200
    opensearch_username: str = "admin"
    opensearch_password: str = "changeme"
    opensearch_use_ssl: bool = False
    opensearch_index: str = "enterprise-corpus"

    # Postgres
    postgres_dsn: str = "postgresql://rag_app:changeme@localhost:5432/enterprise_rag"
    postgres_checkpoint_schema: str = "checkpoints"

    # Redis cache
    redis_url: str = "redis://localhost:6379/0"
    cache_enabled: bool = True
    cache_ttl_seconds: int = 900

    # Escalation
    escalation_webhook_url: str = "https://ticketing.internal.example.com/api/v1/tickets"
    escalation_queue: str = "rag-human-review"

    # Guardrails
    groundedness_min_score: float = Field(default=0.55, ge=0.0, le=1.0)
    retrieval_confidence_min: float = Field(default=0.4, ge=0.0, le=1.0)
    max_synthesis_retries: int = 1

    # Observability
    otel_exporter_otlp_endpoint: str = "http://localhost:4318"
    otel_traces_enabled: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
