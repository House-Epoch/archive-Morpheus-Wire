"""Centralized Configuration Manager for Prometheus Director.

Consolidates all configuration from scattered files into a single source of truth:
- LLM model configurations
- Project size presets
- Quality thresholds
- Feature flags
- Pipeline settings

This replaces duplicate MODEL_CONFIG, PROJECT_SIZE_PRESETS, and quality settings
scattered across prometheus_writer.py, beat_writer.py, prompt_configurator.py, etc.
"""

from typing import Dict, Any, Optional


class ConfigManager:
    """Centralized configuration for Prometheus Director."""
    
    # =========================================================================
    # LLM MODEL CONFIGURATIONS
    # Organized by provider with latest model versions
    # =========================================================================

    MODELS = {
        # =====================================================================
        # ANTHROPIC CLAUDE MODELS
        # =====================================================================
        "claude-opus": {
            "name": "claude-opus-4-5-20251101",
            "provider": "anthropic",
            "max_tokens": 200000,
            "temperature": 0.7,
            "description": "Premium model combining maximum intelligence with practical performance",
        },
        "claude-sonnet": {
            "name": "claude-sonnet-4-5-20250929",
            "provider": "anthropic",
            "max_tokens": 200000,
            "temperature": 0.7,
            "description": "Smart model for complex agents and coding tasks",
        },
        "claude-haiku": {
            "name": "claude-haiku-4-5-20251001",
            "provider": "anthropic",
            "max_tokens": 200000,
            "temperature": 0.7,
            "description": "Fastest model with near-frontier intelligence",
        },

        # =====================================================================
        # GOOGLE GEMINI MODELS
        # =====================================================================
        "gemini-flash": {
            "name": "gemini-2.5-flash",
            "provider": "google",
            "max_tokens": 65000,
            "temperature": 0.7,
            "description": "Fast, efficient text generation with 65k output tokens",
        },
        "gemini-pro": {
            "name": "gemini-3-pro-preview",
            "provider": "google",
            "max_tokens": 60000,
            "temperature": 0.7,
            "description": "Advanced reasoning with vision and image generation capabilities",
        },

        # =====================================================================
        # XAI GROK MODELS
        # =====================================================================
        "grok-4": {
            "name": "grok-4",
            "provider": "xai",
            "max_tokens": 131072,
            "temperature": 0.7,
            "description": "Most intelligent reasoning model with native tool use and real-time search",
        },
        "grok-3-fast": {
            "name": "grok-3-fast",
            "provider": "xai",
            "max_tokens": 131072,
            "temperature": 0.7,
            "description": "Cost-efficient reasoning model with strong performance",
        },
    }
    
    # =========================================================================
    # PROJECT SIZE PRESETS
    # =========================================================================
    
    PROJECT_PRESETS = {
        "short": {
            "name": "Short (30-60 seconds)",
            "description": "Quick concept, 5-10 shots",
            "total_words": 500,
            "sequences": 2,
            "shots_per_sequence": 4,
            "act_targets": {
                "act1": "100-150 words",
                "act2a": "100-150 words",
                "act2b": "100-150 words",
                "act3": "100-150 words",
            },
            "sequence_words": 250,
        },
        "2-4min": {
            "name": "2-4 Minutes",
            "description": "Short film, 15-30 shots",
            "total_words": 1500,
            "sequences": 4,
            "shots_per_sequence": 6,
            "act_targets": {
                "act1": "300-400 words",
                "act2a": "400-500 words",
                "act2b": "400-500 words",
                "act3": "300-400 words",
            },
            "sequence_words": 400,
        },
        "10-15min": {
            "name": "10-15 Minutes",
            "description": "Medium short, 40-60 shots",
            "total_words": 4000,
            "sequences": 6,
            "shots_per_sequence": 8,
            "act_targets": {
                "act1": "800-1000 words",
                "act2a": "1000-1200 words",
                "act2b": "1000-1200 words",
                "act3": "800-1000 words",
            },
            "sequence_words": 700,
        },
        "30min": {
            "name": "30 Minutes",
            "description": "Full short film, 80-120 shots",
            "total_words": 8000,
            "sequences": 8,
            "shots_per_sequence": 12,
            "act_targets": {
                "act1": "1500-2000 words",
                "act2a": "2000-2500 words",
                "act2b": "2000-2500 words",
                "act3": "1500-2000 words",
            },
            "sequence_words": 1000,
        },
        "unlimited": {
            "name": "Unlimited (Novel-length)",
            "description": "Full novel, 200+ shots",
            "total_words": 40000,
            "sequences": 8,
            "shots_per_sequence": 25,
            "act_targets": {
                "act1": "8000-12000 words",
                "act2a": "10000-14000 words",
                "act2b": "10000-14000 words",
                "act3": "8000-12000 words",
            },
            "sequence_words": 5000,
        },
    }
    
    # =========================================================================
    # QUALITY THRESHOLDS & PIPELINE SETTINGS
    # =========================================================================
    
    QUALITY = {
        "writer": 80,
        "beat_writer": 75,
        "prompt_configurator": 85,
        "max_revisions": 2,
    }
    
    # =========================================================================
    # CONCURRENCY & PERFORMANCE SETTINGS
    # =========================================================================
    
    PERFORMANCE = {
        "max_concurrent_shots": 4,
        "default_concurrent_shots": 2,
        "beat_writer_workers": 4,
        "refinement_batch_size": 5,
    }
    
    # =========================================================================
    # FEATURE FLAGS
    # =========================================================================
    
    FEATURES = {
        "agentic_mode": True,
        "context_engine": True,
        "quality_check": True,
        "reasoning_engine": True,
        "chunked_generation": True,  # Enable chunked document building for token safety
        "agentic_verbose": False,    # Verbose logging for agentic components
    }
    
    # =========================================================================
    # SHOT CONFIGURATION
    # =========================================================================
    
    SHOT_SIZES = [
        "ECU",  # Extreme Close-Up (eyes, detail)
        "CU",   # Close-Up (face)
        "MCU",  # Medium Close-Up (head and shoulders)
        "MS",   # Medium Shot (waist up)
        "MLS",  # Medium Long Shot (knees up)
        "LS",   # Long Shot (full body)
        "VLS",  # Very Long Shot (body + environment)
        "ELS",  # Extreme Long Shot (landscape)
    ]
    
    # =========================================================================
    # PUBLIC METHODS
    # =========================================================================
    
    @classmethod
    def get_model(cls, model_id: str) -> Dict[str, Any]:
        """Get model configuration by ID."""
        return cls.MODELS.get(model_id, cls.MODELS["gemini-flash"])
    
    @classmethod
    def get_preset(cls, preset_id: str) -> Dict[str, Any]:
        """Get project preset by ID."""
        return cls.PROJECT_PRESETS.get(preset_id, cls.PROJECT_PRESETS["unlimited"])
    
    @classmethod
    def get_quality_threshold(cls, component: str) -> int:
        """Get quality threshold for a component."""
        return cls.QUALITY.get(component, 75)
    
    @classmethod
    def is_feature_enabled(cls, feature: str) -> bool:
        """Check if a feature is enabled."""
        return cls.FEATURES.get(feature, True)

