"""Centralized configuration from environment variables and optional `.env` file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from the environment and an optional `.env` file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="Secure Knowledge Assistant", validation_alias="APP_NAME")
    api_version: str = Field(default="0.1.0", validation_alias="API_VERSION")
    environment: str = Field(default="development", validation_alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    refusal_message: str = Field(..., validation_alias="REFUSAL_MESSAGE")

    docs_path: Path = Field(
        default=Path("C2 Level _ Assessment/sample_docs"),
        validation_alias="DOCS_PATH",
    )

    # Local Ollama (answers, grading, and query rewrite)
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias="OLLAMA_BASE_URL",
    )
    ollama_model_name: str = Field(
        default="llama3.2:latest",
        validation_alias="OLLAMA_MODEL_NAME",
    )
    ollama_temperature: float = Field(
        default=0.1,
        ge=0.0,
        le=2.0,
        validation_alias="OLLAMA_TEMPERATURE",
    )
    ollama_max_output_tokens: int = Field(
        default=1024,
        ge=64,
        validation_alias="OLLAMA_MAX_OUTPUT_TOKENS",
    )
    ollama_timeout_seconds: float = Field(
        default=180.0,
        gt=0,
        validation_alias="OLLAMA_TIMEOUT_SECONDS",
    )
    ollama_keep_alive: str = Field(default="10m", validation_alias="OLLAMA_KEEP_ALIVE")

    chroma_host: str = Field(default="localhost", validation_alias="CHROMA_HOST")
    chroma_port: int = Field(default=8000, validation_alias="CHROMA_PORT")
    chroma_collection: str = Field(
        default="knowledge_prod",
        validation_alias="CHROMA_COLLECTION",
    )
    chroma_timeout_seconds: float = Field(default=30.0, validation_alias="CHROMA_TIMEOUT_SECONDS")

    embedding_model_name: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        validation_alias="EMBEDDING_MODEL_NAME",
    )
    embedding_batch_size: int = Field(default=32, ge=1, validation_alias="EMBEDDING_BATCH_SIZE")

    retrieval_candidate_top_k: int = Field(default=200, ge=1, validation_alias="RETRIEVAL_CANDIDATE_TOP_K")
    retrieval_final_top_k: int = Field(default=5, ge=1, validation_alias="RETRIEVAL_FINAL_TOP_K")
    reranker_enabled: bool = Field(default=True, validation_alias="RERANKER_ENABLED")
    reranker_model_name: str = Field(
        default="BAAI/bge-reranker-base",
        validation_alias="RERANKER_MODEL_NAME",
    )
    reranker_batch_size: int = Field(default=16, ge=1, validation_alias="RERANKER_BATCH_SIZE")
    retrieval_min_rerank_score: float | None = Field(
        default=None,
        validation_alias="RETRIEVAL_MIN_RERANK_SCORE",
    )
    api_keys_config: Path = Field(
        default=Path("config/api_keys.yaml"),
        validation_alias="API_KEYS_CONFIG",
    )
    api_keys_json: str | None = Field(default=None, validation_alias="API_KEYS_JSON")

    audit_log_path: Path = Field(
        default=Path("logs/audit.jsonl"),
        validation_alias="AUDIT_LOG_PATH",
    )

    mcp_host: str = Field(default="127.0.0.1", validation_alias="MCP_HOST")
    mcp_port: int = Field(default=8081, ge=1, le=65535, validation_alias="MCP_PORT")
    mcp_http_path: str = Field(default="/mcp", validation_alias="MCP_HTTP_PATH")
    mcp_json_response: bool = Field(default=False, validation_alias="MCP_JSON_RESPONSE")
    mcp_stateless_http: bool = Field(default=False, validation_alias="MCP_STATELESS_HTTP")

    ingest_target_tokens: int = Field(default=450, validation_alias="INGEST_TARGET_TOKENS")
    ingest_overlap_tokens: int = Field(default=50, validation_alias="INGEST_OVERLAP_TOKENS")
    ingest_tokens_per_word: float = Field(default=1.33, validation_alias="INGEST_TOKENS_PER_WORD")

    @field_validator("ollama_base_url", mode="before")
    @classmethod
    def _normalize_ollama_base_url(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().rstrip("/")
        return value

    @property
    def expose_openapi(self) -> bool:
        return self.environment.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    """Reset cached settings (used in tests)."""
    get_settings.cache_clear()


def load_settings() -> Settings:
    """Load settings without cache; surfaces validation errors to callers."""
    return Settings()


__all__ = ["Settings", "get_settings", "clear_settings_cache", "load_settings"]