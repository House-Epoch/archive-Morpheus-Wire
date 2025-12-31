"""Application settings from environment variables."""

from pydantic_settings import BaseSettings
from typing import List, Optional
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings from environment variables."""

    # App
    APP_NAME: str = "World Bible Builder"
    DEBUG: bool = False
    API_VERSION: str = "1.0.0"

    # Supabase
    SUPABASE_URL: str
    SUPABASE_KEY: str
    SUPABASE_SERVICE_KEY: str  # For admin operations

    # Grok API
    GROK_API_URL: str = "https://api.x.ai/v1"
    GROK_API_KEY: str
    GROK_MODEL_FAST: str = "grok-4-1-fast"
    GROK_MODEL_DEEP: str = "grok-4-1-fast"

    # CORS - Frontend Integration
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",      # Next.js dev server
        "http://127.0.0.1:3000",      # Alternative localhost
        "http://localhost:3001",      # Alternative port
    ]
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: List[str] = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    CORS_ALLOW_HEADERS: List[str] = ["*"]

    # Frontend URL (for redirects, emails, etc.)
    FRONTEND_URL: str = "http://localhost:3000"

    # Rate Limits
    EXTRACTION_MAX_TOKENS: int = 16000  # Increased for verbose extraction
    PROPOSAL_MAX_TOKENS: int = 4000
    SYNTHESIS_MAX_TOKENS: int = 4000
    INFERENCE_MAX_TOKENS: int = 4000

    # Cascade Thresholds
    CASCADE_STRONG_THRESHOLD: float = 0.8
    CASCADE_WEAK_THRESHOLD: float = 0.5

    # Request Limits
    MAX_INPUT_LENGTH: int = 50000  # Max characters for story input
    MAX_ENTITIES_PER_PROJECT: int = 500

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

