"""
Lucid Lines AI - Configuration Management
Loads and manages all configuration from YAML files.
"""

import os
from pathlib import Path
from typing import Any, Optional
import yaml
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Base paths
ROOT_DIR = Path(__file__).parent.parent.parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
PROMPTS_DIR = ROOT_DIR / "prompts"
PROJECTS_DIR = DATA_DIR / "projects"
TEMPLATES_DIR = DATA_DIR / "templates"


class Config:
    """Central configuration manager for Lucid Lines AI."""
    
    _instance: Optional["Config"] = None
    _models_config: dict = {}
    _api_keys: dict = {}
    
    def __new__(cls) -> "Config":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_configs()
        return cls._instance
    
    def _load_configs(self) -> None:
        """Load all configuration files."""
        # Load models config
        models_path = CONFIG_DIR / "models.yaml"
        if models_path.exists():
            with open(models_path, "r") as f:
                self._models_config = yaml.safe_load(f) or {}
        
        # Load API keys (from file or environment)
        api_keys_path = CONFIG_DIR / "api_keys.yaml"
        if api_keys_path.exists():
            with open(api_keys_path, "r") as f:
                self._api_keys = yaml.safe_load(f) or {}
        
        # Override with environment variables if present
        if os.getenv("ANTHROPIC_API_KEY"):
            self._api_keys.setdefault("anthropic", {})["api_key"] = os.getenv("ANTHROPIC_API_KEY")
        if os.getenv("GOOGLE_API_KEY"):
            self._api_keys.setdefault("google", {})["api_key"] = os.getenv("GOOGLE_API_KEY")
        if os.getenv("REPLICATE_API_TOKEN"):
            self._api_keys.setdefault("replicate", {})["api_key"] = os.getenv("REPLICATE_API_TOKEN")
    
    @property
    def llm_models(self) -> dict:
        """Get LLM model configurations."""
        return self._models_config.get("llm_models", {})
    
    @property
    def image_models(self) -> dict:
        """Get image model configurations."""
        return self._models_config.get("image_models", {})
    
    @property
    def defaults(self) -> dict:
        """Get default settings."""
        return self._models_config.get("defaults", {})
    
    def get_api_key(self, provider: str) -> Optional[str]:
        """Get API key for a provider."""
        provider_config = self._api_keys.get(provider, {})
        return provider_config.get("api_key")
    
    def get_llm_config(self, model_key: str) -> dict:
        """Get configuration for a specific LLM model."""
        return self.llm_models.get(model_key, {})
    
    def get_image_config(self, model_key: str) -> dict:
        """Get configuration for a specific image model."""
        return self.image_models.get(model_key, {})
    
    def reload(self) -> None:
        """Reload all configurations from disk."""
        self._load_configs()


# Global config instance
config = Config()

