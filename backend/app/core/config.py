"""Application settings, loaded once from the environment / .env file."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # Database
    database_url: str = "postgresql+psycopg2://engrafo:engrafo@db:5432/engrafo"

    # OpenAI
    openai_api_key: str = ""
    openai_chat_model: str = "gpt-4.1-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    # Auth / JWT
    jwt_secret_key: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7

    # Retrieval / RAG tuning
    chunk_size_tokens: int = 300
    chunk_overlap_tokens: int = 50
    retrieval_top_k: int = 5
    retrieval_similarity_floor: float = 0.75

    # Escalation de-duplication
    escalation_dedup_threshold: float = 0.85
    escalation_dedup_candidates: int = 5

    # File storage
    data_dir: str = "/app/data"

    # SMTP
    smtp_host: str = "mailhog"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_from_email: str = "hr-noreply@engrafo.local"
    smtp_from_name: str = "Engrafo HR"

    # Frontend
    api_base_url: str = "http://backend:8000"

    @cached_property
    def pdf_dir(self) -> Path:
        return Path(self.data_dir) / "pdfs"

    @cached_property
    def highlighted_dir(self) -> Path:
        return Path(self.data_dir) / "highlighted"

    def ensure_storage_dirs(self) -> None:
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.highlighted_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
