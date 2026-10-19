"""Display and manage available LLM options for Prometheus Director.

This module provides formatted display of all available LLM models organized by provider.
Used by GUI and CLI to show users what models are available and their capabilities.
"""

from typing import Dict, List
from llm_selector import LLM_REGISTRY, LLMInfo


class LLMOptionsDisplay:
    """Format and display LLM options organized by provider."""
    
    PROVIDERS = {
        "anthropic": {
            "name": "Anthropic Claude",
            "icon": "🤖",
            "color": "cyan",
            "models": ["claude-opus", "claude-sonnet", "claude-haiku"]
        },
        "google": {
            "name": "Google Gemini",
            "icon": "🔮",
            "color": "blue",
            "models": ["gemini-flash", "gemini-pro"]
        },
        "xai": {
            "name": "xAI Grok",
            "icon": "⚡",
            "color": "yellow",
            "models": ["grok-4", "grok-3-fast"]
        }
    }
    
    @classmethod
    def get_models_by_provider(cls) -> Dict[str, List[LLMInfo]]:
        """Get all models organized by provider."""
        organized = {}
        for provider_id, provider_info in cls.PROVIDERS.items():
            organized[provider_id] = [
                LLM_REGISTRY[model_id] 
                for model_id in provider_info["models"]
                if model_id in LLM_REGISTRY
            ]
        return organized
    
    @classmethod
    def format_text_display(cls) -> str:
        """Format all LLM options as readable text."""
        output = []
        output.append("\n" + "="*70)
        output.append("AVAILABLE LLM MODELS FOR PROMETHEUS DIRECTOR")
        output.append("="*70 + "\n")
        
        for provider_id, provider_info in cls.PROVIDERS.items():
            output.append(f"{provider_info['icon']} {provider_info['name']}")
            output.append("-" * 70)
            
            for model_id in provider_info["models"]:
                if model_id in LLM_REGISTRY:
                    model = LLM_REGISTRY[model_id]
                    output.append(f"  • {model.name}")
                    output.append(f"    ID: {model.id}")
                    output.append(f"    Model: {model.model}")
                    output.append(f"    Max Tokens: {model.max_tokens:,}")
                    output.append(f"    {model.description}")
                    output.append(f"    Capabilities: {', '.join(model.capabilities)}")
                    output.append("")
        
        output.append("="*70)
        return "\n".join(output)
    
    @classmethod
    def format_json_display(cls) -> Dict:
        """Format all LLM options as JSON."""
        result = {}
        for provider_id, provider_info in cls.PROVIDERS.items():
            result[provider_id] = {
                "name": provider_info["name"],
                "models": {}
            }
            
            for model_id in provider_info["models"]:
                if model_id in LLM_REGISTRY:
                    model = LLM_REGISTRY[model_id]
                    result[provider_id]["models"][model_id] = {
                        "name": model.name,
                        "model": model.model,
                        "description": model.description,
                        "max_tokens": model.max_tokens,
                        "capabilities": model.capabilities,
                        "env_key": model.env_key,
                        "available": model.is_available()
                    }
        
        return result


def display_llm_options():
    """Print formatted LLM options to console."""
    print(LLMOptionsDisplay.format_text_display())


if __name__ == "__main__":
    display_llm_options()

