"""Layer 10 (Infrastructure) + cross-cutting: central typed configuration.

Every external dependency is optional. When a backend is not configured the
application transparently falls back to an in-process implementation so the
whole system runs on a laptop with no GPU and no external services.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SHH_", extra="ignore")

    # --- general ---
    app_name: str = "Smart HR & Onboarding Hub"
    environment: Literal["dev", "staging", "prod"] = "dev"
    log_level: str = "INFO"
    default_locale: Literal["en", "pl"] = "en"

    # --- Layer 6: foundation models ---
    llm_base_url: str | None = Field(default=None, description="OpenAI-compatible vLLM endpoint")
    llm_base_url_fast: str | None = None    # endpoint serving the fast model (e.g. ollama-fast)
    llm_base_url_strong: str | None = None  # endpoint serving the strong model (e.g. ollama-strong)
    llm_api_key: str = "not-needed-for-vllm"
    llm_model: str = "mistralai/Mistral-7B-Instruct-v0.3"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 512
    llm_timeout_seconds: float = 60.0  # per-request timeout for the fast model
    llm_fallback_on_error: bool = True  # degrade to extractive generator if the model fails
    # Model router: pick a model per request by question complexity + availability.
    llm_router_enabled: bool = True
    llm_model_fast: str = "qwen2.5:1.5b"      # low-latency default
    llm_model_strong: str = "mistral:7b"      # higher-quality for complex questions
    llm_strong_timeout_seconds: float = 180.0  # strong model gets more time (CPU)

    embeddings_backend: Literal["fastembed", "bge", "hashing"] = "hashing"
    embeddings_model: str = "BAAI/bge-m3"
    embed_dim_bge: int = 1024
    embed_dim_hashing: int = 512

    # --- Layer 7 / 8: data + integration ---
    database_url: str = "sqlite:///./shh_dev.db"
    qdrant_url: str | None = None
    qdrant_collection: str = "hr_gold"
    objectstore_backend: Literal["minio", "local"] = "local"
    objectstore_endpoint: str | None = None
    objectstore_access_key: str | None = None
    objectstore_secret_key: str | None = None
    objectstore_bucket: str = "hr-bronze"
    objectstore_local_path: str = "./.objectstore"

    # --- Layer 5: orchestration ---
    use_langgraph: bool = True
    retrieval_top_k: int = 4
    confidence_threshold: float | None = None  # None -> use the backend's recommended value
    validator_enabled: bool = True       # run the guardrail node before generation
    validator_block_pii: bool = True     # escalate if the question itself contains PII
    ocr_enabled: bool = True             # OCR fallback for scanned (image-only) PDFs
    sensitive_topics: tuple[str, ...] = (
        "harassment", "discrimination", "termination", "lawsuit", "grievance",
        "molestowanie", "dyskryminacja", "zwolnienie",
    )

    # --- Layer 9: security ---
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    dev_jwt_secret: str = "dev-only-change-me"
    dev_auth_enabled: bool = True  # issue/accept local tokens when no OIDC

    @property
    def embed_dim(self) -> int:
        if self.embeddings_backend == "hashing":
            return self.embed_dim_hashing
        from app.services.embeddings import get_embedder
        return get_embedder().dim


@lru_cache
def get_settings() -> Settings:
    return Settings()
