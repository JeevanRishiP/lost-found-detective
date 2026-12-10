"""Application settings loaded from environment variables."""

import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_local_storage_dir() -> str:
    """Return default writable local storage path, preferring temp dir on Vercel."""
    if os.getenv("VERCEL"):
        return str(Path(tempfile.gettempdir()) / "lost-found-storage")
    return "/tmp/lost_found_storage"


class Settings(BaseSettings):
    """Typed runtime configuration for Lost & Found Detective."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_NAME: str = "Lost & Found Detective"
    APP_VERSION: str = "1.0.0"
    ENV: Literal["dev", "test", "prod"] = "dev"
    PORT: int = Field(default=8080, ge=1, le=65535)

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"

    GOOGLE_MAPS_API_KEY: str = ""
    HANDOVER_PEPPER: str = ""
    GCP_PROJECT_ID: str = ""
    GCS_BUCKET_NAME: str = ""
    USE_FIRESTORE: bool = False

    ALLOWED_ORIGINS: str = "http://localhost:8080,http://127.0.0.1:8080"
    RATE_LIMIT_PER_MINUTE: int = Field(default=20, ge=1, le=10000)
    RATE_LIMIT_ENABLED: bool = True

    MATCH_THRESHOLD: float = Field(default=0.70, ge=0.0, le=1.0)
    AI_TIMEOUT_SECONDS: float = Field(default=15.0, ge=1.0, le=120.0)
    HANDOVER_TTL_HOURS: int = Field(default=48, ge=1, le=168)
    LOCAL_STORAGE_DIR: str = Field(default_factory=_default_local_storage_dir)
    LOG_LEVEL: str = "INFO"

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        if self.ENV == "prod" and not self.HANDOVER_PEPPER.strip():
            raise ValueError("HANDOVER_PEPPER must be configured when ENV=prod.")
        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def effective_handover_pepper(self) -> str:
        """Return configured pepper in prod, or deterministic non-empty dev/test fallback."""
        return self.HANDOVER_PEPPER.strip() or "dev-insecure-handover-pepper-change-me"


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
