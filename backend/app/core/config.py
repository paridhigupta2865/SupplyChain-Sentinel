"""
Centralised application configuration using Pydantic BaseSettings.

Design choice:
- Every secret, connection string, and tunable hyperparameter comes from
  environment variables (or backend/.env in local dev).
- Render supplies `postgres://...` URLs on some tiers; SQLAlchemy 2.0 expects
  `postgresql+psycopg2://...`, so we normalise it in a property.
"""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "SupplyChain Sentinel API"
    APP_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = (
        "postgresql+psycopg2://sentinel:sentinel_dev_password@localhost:5432/supplychain_sentinel"
    )

    # Security / JWT
    SECRET_KEY: str = "dev-only-insecure-secret-replace-in-env"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Storage paths
    MODELS_DIR: str = "../models"
    DATA_DIR: str = "../data"

    # RAG / Embeddings
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_DIM: int = 384
    RAG_CHUNK_SIZE: int = 700
    RAG_CHUNK_OVERLAP: int = 120
    RAG_TOP_K: int = 5

    # LLM provider ('none' | 'openai' | 'gemini' | 'anthropic')
    LLM_PROVIDER: str = "none"
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_API_KEY: str = ""

    @property
    def sqlalchemy_database_url(self) -> str:
        url = self.DATABASE_URL
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg2://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def models_path(self) -> Path:
        return Path(self.MODELS_DIR).resolve()

    @property
    def data_path(self) -> Path:
        return Path(self.DATA_DIR).resolve()


@lru_cache
def get_settings() -> Settings:
    """Cached singleton settings object so .env is parsed only once."""
    return Settings()
