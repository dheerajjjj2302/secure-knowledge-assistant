"""Centralized configuration from environment variables and optional `.env` file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings. Extend here as later phases add Gemini, Chroma, and auth."""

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

    # Reserved for later phases (optional in Phase 1)
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    gemini_model_name: str = Field(default="gemini-3.5-flash-lite", validation_alias="GEMINI_MODEL_NAME")
    gemini_temperature: float = Field(default=0.1, ge=0.0, le=2.0, validation_alias="GEMINI_TEMPERATURE")
    gemini_max_output_tokens: int = Field(default=1024, ge=64, validation_alias="GEMINI_MAX_OUTPUT_TOKENS")
    gemini_timeout_seconds: float = Field(default=60.0, gt=0, validation_alias="GEMINI_TIMEOUT_SECONDS")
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

    retrieval_candidate_top_k: int = Field(default=20, ge=1, validation_alias="RETRIEVAL_CANDIDATE_TOP_K")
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