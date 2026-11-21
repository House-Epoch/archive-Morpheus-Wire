"""Configuration settings for Morpheus Script v2 backend."""
import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, AliasChoices
from pathlib import Path


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Supabase - map from .env file keys
    supabase_url: str = ""
    supabase_anon_key: str = Field(
        default="",
        validation_alias=AliasChoices("supabase_anon_key", "supabase_key")
    )
    supabase_service_key: str = ""

    # LLM APIs
    anthropic_api_key: str = ""
    google_api_key: str = ""
    xai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("xai_api_key", "grok_api_key")
    )
    grok_api_key: str = ""

    # Model Configuration
    grok_writer_temperature: float = 0.76
    outline_temperature: float = 0.5
    haiku_temperature: float = 0.3

    # Performance Targets (ms)
    max_context_compile_ms: int = 200
    max_llm_call_ms: int = 3500
    target_total_response_ms: int = 4500

    # Backend
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000

    model_config = SettingsConfigDict(
        # Look for .env in parent directory (project root)
        env_file=str(Path(__file__).parent.parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",  # Ignore extra fields from .env
    )


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()

