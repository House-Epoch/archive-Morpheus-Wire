#!/usr/bin/env python3
"""Test script to display all available LLM models.

Run this to see all available models organized by provider.
"""

import json
from llm_options_display import LLMOptionsDisplay
from llm_selector import LLM_REGISTRY


def test_text_display():
    """Test text-based display of models."""
    print(LLMOptionsDisplay.format_text_display())


def test_json_display():
    """Test JSON-based display of models."""
    models_json = LLMOptionsDisplay.format_json_display()
    print("\n" + "="*70)
    print("JSON FORMAT")
    print("="*70 + "\n")
    print(json.dumps(models_json, indent=2))


def test_availability():
    """Test which models have API keys configured."""
    print("\n" + "="*70)
    print("API KEY AVAILABILITY")
    print("="*70 + "\n")
    
    for model_id, model_info in LLM_REGISTRY.items():
        available = model_info.is_available()
        status = "✅ Available" if available else "❌ Missing API Key"
        print(f"{model_info.name:30} {status}")
        print(f"  Required: {model_info.env_key}")
        if model_info.alt_env_keys:
            print(f"  Alternatives: {', '.join(model_info.alt_env_keys)}")
        print()


def test_models_by_provider():
    """Test models organized by provider."""
    print("\n" + "="*70)
    print("MODELS BY PROVIDER")
    print("="*70 + "\n")
    
    models_by_provider = LLMOptionsDisplay.get_models_by_provider()
    for provider_id, models in models_by_provider.items():
        provider_info = LLMOptionsDisplay.PROVIDERS[provider_id]
        print(f"{provider_info['icon']} {provider_info['name']}")
        for model in models:
            print(f"  • {model.name} ({model.id})")
        print()


if __name__ == "__main__":
    print("\n🤖 PROMETHEUS DIRECTOR - LLM MODELS TEST\n")
    
    # Test 1: Text display
    test_text_display()
    
    # Test 2: JSON display
    test_json_display()
    
    # Test 3: Availability
    test_availability()
    
    # Test 4: Models by provider
    test_models_by_provider()
    
    print("\n✅ All tests completed!\n")

