"""
Configuration management for Project Greenlight.

Simple, flat configuration - no complex nesting or multiple config files.
"""

import os
from pathlib import Path
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings
from functools import lru_cache


# =============================================================================
# SETTINGS
# =============================================================================

class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API Keys
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    xai_api_key: str = Field(default="", alias="XAI_API_KEY")
    together_api_key: str = Field(default="", alias="TOGETHER_API_KEY")
    replicate_api_token: str = Field(default="", alias="REPLICATE_API_TOKEN")

    # Server settings
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    # Supabase
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")
    supabase_service_key: str = Field(default="", alias="SUPABASE_SERVICE_KEY")
    supabase_pool_url: str = Field(default="", alias="SUPABASE_POOL_URL")

    # Frontend URL (for CORS in production)
    frontend_url: str = Field(default="", alias="FRONTEND_URL")

    # Admin bootstrap
    initial_admin_email: str = Field(default="", alias="INITIAL_ADMIN_EMAIL")

    # External Services — CineProAgent, Lucidboard, Quora
    cinepro_api_url: str = Field(default="http://localhost:8001", alias="CINEPRO_API_URL")
    cinepro_api_key: str = Field(default="", alias="CINEPRO_API_KEY")
    lucidboard_api_url: str = Field(default="http://localhost:8002", alias="LUCIDBOARD_API_URL")
    lucidboard_api_key: str = Field(default="", alias="LUCIDBOARD_API_KEY")
    quora_api_url: str = Field(default="http://localhost:8100", alias="QUORA_API_URL")
    quora_api_key: str = Field(default="", alias="QUORA_API_KEY")

    # Paths - default to /projects inside the program's root directory
    projects_dir: Path = Field(default_factory=lambda: Path(__file__).parent.parent.parent / "projects")

    # Task queue — set REDIS_URL to enable durable background tasks via ARQ
    redis_url: str = Field(default="redis://localhost:6379", alias="REDIS_URL")

    # Rate limiting
    rate_limit_per_minute: int = 10

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    def get_api_key(self, provider: str) -> Optional[str]:
        """Get API key for a specific provider."""
        key_map = {
            "anthropic": self.anthropic_api_key,
            "gemini": self.gemini_api_key,
            "xai": self.xai_api_key,
            "together": self.together_api_key,
            "replicate": self.replicate_api_token,
        }
        return key_map.get(provider.lower())

    def validate_keys(self) -> dict[str, bool]:
        """Check which API keys are configured."""
        return {
            "anthropic": bool(self.anthropic_api_key),
            "gemini": bool(self.gemini_api_key),
            "xai": bool(self.xai_api_key),
            "together": bool(self.together_api_key),
            "replicate": bool(self.replicate_api_token),
            "supabase": bool(self.supabase_url and self.supabase_anon_key),
        }


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Global settings instance
settings = get_settings()
