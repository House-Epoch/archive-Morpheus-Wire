"""Application configuration using Pydantic Settings."""
from functools import lru_cache
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Application
    app_name: str = "Image Continuity Blender"
    app_version: str = "1.0.0"
    debug: bool = False
    
    # API Keys
    xai_api_key: str  # Grok 4.1 Fast
    gemini_api_key: str  # Isaac 0.1 (Gemini) and Nano Banana Pro
    replicate_api_token: Optional[str] = None
    
    # Supabase
    supabase_url: str = ""
    supabase_key: str = ""
    
    # CORS
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    
    # File Storage
    upload_dir: str = "uploads"
    max_file_size_mb: int = 50
    
    # Analysis Settings
    rolling_window_size: int = 5
    
    class Config:
        env_file = "../.env"
        env_file_encoding = "utf-8"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Convenience alias for direct import
settings = get_settings()

