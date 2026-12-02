"""Application configuration loaded from environment variables and VERSION file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def read_app_version() -> str:
    """Read the semantic milestone version from the repository VERSION file."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "VERSION"
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8").strip()
    return "1.0.0-m0"


def _find_env_file() -> str | None:
    """Locate .env in the backend or repository root if present."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / ".env"
        if candidate.is_file():
            return str(candidate)
    return None


class Settings(BaseSettings):
    """Typed application settings backed by environment variables."""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Vyntara Enterprise Intelligence Platform"
    app_env: str = "development"
    app_debug: bool = True
    app_version: str = Field(default_factory=read_app_version)
    release_line: str = "1.0"
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    secret_key: str = "dev-only-change-before-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    database_url: str = (
        "postgresql+psycopg://vyntara:vyntara_dev_password@localhost:5432/vyntara"
    )
    db_pool_pre_ping: bool = True
    db_echo: bool = False

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    ingestion_dispatch_mode: str = "celery"

    storage_backend: str = "local"
    local_storage_path: str = "./storage"
    max_upload_size_mb: int = 50

    llm_provider: str = "openai_compatible"
    llm_api_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-20b"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    vllm_base_url: str = "http://localhost:8001/v1"
    vllm_model: str = "meta-llama/Llama-3.1-8B-Instruct"
    vllm_api_key: str = ""
    llm_timeout_seconds: float = 60.0

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    rag_chunk_size: int = 800
    rag_chunk_overlap: int = 120
    rag_top_k: int = 5
    rag_min_similarity: float = 0.25

    analytics_query_timeout_seconds: float = 5.0
    analytics_max_rows: int = 200
    analytics_memory_limit: str = "256MB"

    allow_private_connector_urls: bool = False
    connector_timeout_seconds: float = 15.0
    connector_max_rows: int = 50000


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance for dependency injection and module use."""
    return Settings()

