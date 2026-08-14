"""Application settings, loaded once from the environment / .env file."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # "development" (default) tolerates the placeholder JWT secret; "production"
    # fails fast at startup if it's still set (see assert_secure below).
    environment: str = "development"

    # Database
    database_url: str = "postgresql+psycopg2://hr-vichar:hr-vichar@db:5432/hr-vichar"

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
    chunk_size_tokens: int = 200
    chunk_overlap_tokens: int = 40
    retrieval_top_k: int = 5
    retrieval_candidate_pool: int = 20
    # Weight on the dense (embedding) score in the fused retrieval score; the
    # remainder goes to the lexical (full-text) score. Dense-dominant, lexical
    # only breaks ties / catches exact terms embeddings miss (codes, acronyms).
    retrieval_fusion_alpha: float = 0.8
    # Calibrated against the FUSED score (0.8*normalized-cosine + 0.2*ts_rank),
    # not raw cosine. Theoretical min-max on cosine similarity ((sim+1)/2) sits
    # real-world off-topic text around ~0.45-0.48 and on-topic text around
    # ~0.55-0.85 — this floor is set in that gap. Below it, the LLM itself judges
    # whether the question is even HR-related before anything escalates.
    retrieval_similarity_floor: float = 0.55

    # Online faithfulness gate. After the model drafts a groundable answer, score
    # it with ragas faithfulness against its cited context; below this floor the
    # answer is withheld and the question is escalated to HR instead of asserted.
    # This is a synchronous, LLM-based check — it adds latency/cost per answered
    # query, and fails OPEN (serves the answer) if scoring errors or can't run.
    faithfulness_gate_enabled: bool = True
    faithfulness_gate_threshold: float = 0.7

    # Escalation de-duplication. Paraphrases score ~0.67-0.75 query-to-query,
    # distinct questions ~0.27, so 0.6 merges paraphrases without over-merging.
    escalation_dedup_threshold: float = 0.6
    escalation_dedup_candidates: int = 5

    # Conflict detection: raw cosine similarity floor for "same topic" chunk
    # pairs worth asking the LLM to judge for contradiction.
    conflict_similarity_floor: float = 0.75

    # File storage
    data_dir: str = "/app/data"

    # SMTP
    smtp_host: str = "mailhog"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_from_email: str = "hr-noreply@hr-vichar.local"
    smtp_from_name: str = "HR Vichar"

    # Frontend
    api_base_url: str = "http://backend:8000"

    # CORS: "*" (default, dev-friendly) or a comma-separated origin allowlist.
    cors_allow_origins: str = "*"

    @cached_property
    def pdf_dir(self) -> Path:
        return Path(self.data_dir) / "pdfs"

    @cached_property
    def highlighted_dir(self) -> Path:
        return Path(self.data_dir) / "highlighted"

    def ensure_storage_dirs(self) -> None:
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.highlighted_dir.mkdir(parents=True, exist_ok=True)

    @property
    def cors_origins_list(self) -> list[str]:
        if self.cors_allow_origins.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.cors_allow_origins.split(",") if origin.strip()]


settings = Settings()


def assert_secure(settings: Settings) -> None:
    """Fail fast rather than silently run production on a placeholder secret."""
    if settings.environment == "production" and settings.jwt_secret_key == "change-me-in-production":
        raise RuntimeError("JWT_SECRET_KEY must be set to a real secret when ENVIRONMENT=production")
