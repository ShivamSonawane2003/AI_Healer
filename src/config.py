"""
AI-Healer Configuration Module.

Centralized configuration via Pydantic Settings.
All settings are loaded from environment variables / .env file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────
    APP_NAME: str = "AI-Healer"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    API_KEY: SecretStr = SecretStr("dev-key-change-me")
    HEALER_API_BASE_URL: str = "http://localhost:8000/api/v1"

    # ── Database ─────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://ai_healer:ai_healer_pass@db:5432/ai_healer"

    # ── Redis ────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_CACHE_TTL: int = 3600

    # ── ChromaDB ─────────────────────────────────────────
    CHROMA_PERSIST_DIR: str = "./data/chromadb"
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333

    # ── ML Models ────────────────────────────────────────
    ML_MODELS_DIR: str = "./models"
    MODEL_DIR: str = "./models"
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    EMBEDDING_BATCH_SIZE: int = 64
    EMBEDDING_DIMENSION: int = 384

    # ── Local LLM (RTX 3050 6GB) ────────────────────────
    LOCAL_LLM_MODEL: str = "Qwen/Qwen2.5-Coder-3B-Instruct"
    LOCAL_LLM_DEVICE: str = "cuda"
    LOCAL_LLM_QUANTIZE: str = "4bit"
    LOCAL_LLM_MAX_TOKENS: int = 2048

    # ── HuggingFace Hub ───────────────────────────────────────────────────
    HF_TOKEN: Optional[SecretStr] = None   # required for gated models (Mistral)

    # ── Cloud LLM ────────────────────────────────────────────────────────
    GEMINI_API_KEY: Optional[SecretStr] = None
    OPENAI_API_KEY: Optional[SecretStr] = None
    OPENROUTER_API_KEY: Optional[SecretStr] = None
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_MODEL: str = "mistralai/ministral-8b-2512"
    LLM_PROVIDER: str = "openrouter"              # "openrouter" | "local" | "gemini" | "openai"
    LLM_PROVIDER_PRIORITY: list[str] = ["openrouter", "local", "gemini", "openai"]

    # ── Ollama (Local inference server) ──────────────────────────────────
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5-coder:3b"
    GEMINI_MODEL: str = "gemini-2.5-flash-lite"
    OPENAI_MODEL: str = "gpt-4o"

    # ── TimesPro UAT ─────────────────────────────────────
    TIMESPRO_UAT_URL: str = "https://console-uat.timespro.com/login"
    TIMESPRO_ADMIN_EMAIL: str = ""
    TIMESPRO_ADMIN_PASSWORD: SecretStr = SecretStr("")
    TIMESPRO_LEARNER_EMAIL: str = ""

    # ── Chunking ─────────────────────────────────────────
    MAX_CHUNK_TOKENS: int = 512
    CHUNK_OVERLAP_TOKENS: int = 64
    MAX_RAG_CONTEXT_TOKENS: int = 3072

    # ── Processing ───────────────────────────────────────
    MAX_HTML_FILE_SIZE_MB: int = 100
    PLAYWRIGHT_TIMEOUT_MS: int = 30000

    # ── Healing ──────────────────────────────────────────
    MAX_HEAL_CANDIDATES: int = 10
    HEAL_CONFIDENCE_THRESHOLD: float = 0.75

    # ── Security ──────────────────────────────────────────────────────────────
    # Comma-separated allowed CORS origins. Use "*" only in dev/local.
    CORS_ORIGINS: str = "*"
    # Comma-separated dirs the API server is allowed to read HTML files from.
    # Applies to previous_html_path / current_html_path in /compare/html.
    # Use "*" only in dev; set to "/app/data/snapshots,/app/data/uploads" in prod.
    ALLOWED_HTML_DIRS: str = "*"

    # ── Agent Pipeline (3-agent local LLM healing) ────────
    # Models are downloaded to ML_MODELS_DIR via HuggingFace Hub.
    # 12B model requires ~4 GB VRAM (4-bit) or ~24 GB RAM (fp16).
    # 7B model requires ~3.5 GB VRAM (4-bit) or ~14 GB RAM (fp16).
    AGENT_MISTRAL_12B: str = "mistralai/Mistral-Nemo-Instruct-2407"
    AGENT_MISTRAL_7B: str = "mistralai/Mistral-7B-Instruct-v0.3"
    AGENT_MAX_RETRIES: int = 3
    AGENT_ARTIFACTS_DIR: str = "./data/agents"

    # ── Logging ──────────────────────────────────────────
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = "./logs"

    # ── Derived paths ────────────────────────────────────
    @property
    def data_dir(self) -> Path:
        return Path("./data")

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def training_dir(self) -> Path:
        return self.data_dir / "training"

    @property
    def models_path(self) -> Path:
        return Path(self.ML_MODELS_DIR)

    @property
    def logs_path(self) -> Path:
        return Path(self.LOG_DIR)

    @field_validator("LLM_PROVIDER_PRIORITY", mode="before")
    @classmethod
    def parse_provider_priority(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                return [x.strip() for x in v.split(",")]
        return v

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, v: bool | str) -> bool:
        """Parse friendly debug environment values."""
        if isinstance(v, bool):
            return v
        value = str(v).strip().lower()
        if value in {"1", "true", "yes", "on", "debug", "dev", "development"}:
            return True
        if value in {"0", "false", "no", "off", "release", "prod", "production"}:
            return False
        return False

    @field_validator("ML_MODELS_DIR", mode="before")
    @classmethod
    def parse_models_dir(cls, v: str | None) -> str:
        """Default the ML models directory to models."""
        return v or "./models"

    @field_validator("OLLAMA_URL", mode="before")
    @classmethod
    def parse_ollama_url(cls, v: str | None) -> str:
        """Default the Ollama URL when omitted."""
        return v or "http://localhost:11434"

    def ensure_directories(self) -> None:
        """Create all required directories if they don't exist."""
        dirs = [
            self.data_dir,
            self.snapshots_dir,
            self.training_dir,
            self.training_dir / "raw",
            self.training_dir / "processed",
            self.training_dir / "splits",
            self.data_dir / "chromadb",
            self.data_dir / "cache",
            self.data_dir / "agents",
            self.models_path,
            self.logs_path,
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)


# Singleton settings instance
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get or create the singleton Settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
