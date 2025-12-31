"""
CineProAgent - Configuration
Environment variables and settings.
"""

import os
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # API Keys
    ANTHROPIC_API_KEY: str = ""
    XAI_API_KEY: str = ""
    
    # Supabase
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_ANON_KEY: str = ""
    
    # Model Configuration
    STAGING_MODEL_ID: str = "claude-3-5-haiku-20241022"
    STAGING_INPUT_COST_PER_M: float = 0.80
    STAGING_OUTPUT_COST_PER_M: float = 4.00
    
    GENERATOR_MODEL_ID: str = "grok-4-1-fast"
    GENERATOR_BASE_URL: str = "https://api.x.ai/v1"
    GENERATOR_INPUT_COST_PER_M: float = 0.20
    GENERATOR_OUTPUT_COST_PER_M: float = 0.50
    GENERATOR_MAX_TOKENS: int = 16384
    GENERATOR_TEMPERATURE: float = 0.7
    GENERATOR_TOP_P: float = 0.9
    
    # Application
    DEBUG: bool = False
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


# Global settings instance
settings = Settings()

