#!/usr/bin/env python3
"""LLM Selector - Interactive API selection for Prometheus Writer and Director.

This module provides a unified interface for selecting which LLM to use
at runtime, without hardcoding API choices into the main scripts.

Usage:
    from llm_selector import select_llm, get_llm_client, LLMConfig
    
    # Interactive selection
    config = select_llm()
    client = get_llm_client(config)
    response = client.generate_text(prompt)
    
    # Programmatic selection
    config = LLMConfig(provider="claude", model="claude-sonnet-4-20250514")
    client = get_llm_client(config)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Any

# Load .env file if present
try:
    from dotenv import load_dotenv
    # Try to find .env in parent directories
    current = Path(__file__).resolve().parent
    for _ in range(3):  # Check up to 3 levels up
        env_path = current / ".env"
        if env_path.exists():
            load_dotenv(env_path)
            break
        current = current.parent
except ImportError:
    pass  # dotenv not installed, rely on system env vars

from api_clients import (
    GeminiClient, AnthropicClient, GrokClient,
    TextResponse, BaseAPIClient
)


# ============================================================================
#  LLM REGISTRY - All available LLMs
# ============================================================================

@dataclass
class LLMInfo:
    """Information about an available LLM.

    Each model defines its own parameters for API calls, making it easy to add
    new models with their specific requirements.

    Attributes:
        id: Unique identifier for the model (e.g., "claude-haiku")
        name: Display name (e.g., "Claude Haiku 4.5")
        provider: API provider ("anthropic", "google", "xai")
        model: Actual model name for API calls (e.g., "claude-haiku-4-5-20251001")
        description: Human-readable description
        env_key: Primary environment variable for API key
        alt_env_keys: Alternative env keys to check
        capabilities: List of capabilities (e.g., ["text", "vision", "reasoning"])
        context_window: Total context window size (input + output)
        max_output_tokens: Maximum output tokens for API calls
        default_temperature: Default temperature for this model
        supports_system_prompt: Whether model supports system prompts
        supports_streaming: Whether model supports streaming responses
        api_version: API version string if required
        extra_params: Any additional model-specific parameters
    """
    id: str
    name: str
    provider: str
    model: str
    description: str
    env_key: str
    alt_env_keys: List[str] = field(default_factory=list)
    capabilities: List[str] = field(default_factory=list)
    context_window: int = 8192  # Total context window
    max_output_tokens: int = 4096  # Safe default for output
    default_temperature: float = 0.7
    supports_system_prompt: bool = True
    supports_streaming: bool = False
    api_version: str = ""
    extra_params: Dict[str, Any] = field(default_factory=dict)

    # Legacy alias for backwards compatibility
    @property
    def max_tokens(self) -> int:
        """Legacy alias for context_window."""
        return self.context_window

    def is_available(self) -> bool:
        """Check if API key is configured for this LLM."""
        if os.getenv(self.env_key):
            return True
        return any(os.getenv(key) for key in self.alt_env_keys)

    def get_api_key(self) -> Optional[str]:
        """Get the API key for this LLM."""
        key = os.getenv(self.env_key)
        if key:
            return key
        for alt_key in self.alt_env_keys:
            key = os.getenv(alt_key)
            if key:
                return key
        return None

    def get_api_params(self,
                       prompt: str,
                       system: Optional[str] = None,
                       temperature: Optional[float] = None,
                       max_tokens: Optional[int] = None) -> Dict[str, Any]:
        """Build API call parameters for this model.

        This method returns a dictionary of parameters that can be passed
        to the appropriate API client. Override temperature/max_tokens if provided.

        Args:
            prompt: The user prompt/message
            system: Optional system prompt
            temperature: Override temperature (uses default_temperature if None)
            max_tokens: Override max tokens (uses max_output_tokens if None)

        Returns:
            Dictionary of API parameters ready for the client
        """
        params = {
            "prompt": prompt,
            "model": self.model,
            "max_tokens": max_tokens if max_tokens is not None else self.max_output_tokens,
            "temperature": temperature if temperature is not None else self.default_temperature,
        }

        # Add system prompt if supported and provided
        if self.supports_system_prompt and system:
            params["system"] = system

        # Add any extra model-specific parameters
        params.update(self.extra_params)

        return params


# Registry of all available LLMs
# Organized by provider with latest models
#
# To add a new model:
# 1. Add a new entry with unique id
# 2. Set context_window (total input+output tokens)
# 3. Set max_output_tokens (actual output limit for API calls)
# 4. Set default_temperature appropriate for the model
# 5. Set supports_system_prompt based on API support
# 6. Add any extra_params for model-specific settings
#
LLM_REGISTRY: Dict[str, LLMInfo] = {
    # =========================================================================
    # ANTHROPIC CLAUDE MODELS
    # All Claude models support system prompts and have 200k context windows
    # Output limits vary by model tier
    # =========================================================================
    "claude-opus": LLMInfo(
        id="claude-opus",
        name="Claude Opus 4.5",
        provider="anthropic",
        model="claude-opus-4-5-20251101",
        description="Anthropic's Claude Opus 4.5 - Premium model combining maximum intelligence with practical performance",
        env_key="ANTHROPIC_API_KEY",
        alt_env_keys=["CLAUDE_API_KEY"],
        capabilities=["text", "reasoning", "complex", "vision"],
        context_window=200000,
        max_output_tokens=32000,  # Opus supports up to 32k output
        default_temperature=0.7,
        supports_system_prompt=True,
        api_version="2023-06-01"
    ),
    "claude-sonnet": LLMInfo(
        id="claude-sonnet",
        name="Claude Sonnet 4.5",
        provider="anthropic",
        model="claude-sonnet-4-5-20250929",
        description="Anthropic's Claude Sonnet 4.5 - Smart model for complex agents and coding tasks",
        env_key="ANTHROPIC_API_KEY",
        alt_env_keys=["CLAUDE_API_KEY"],
        capabilities=["text", "reasoning", "vision"],
        context_window=200000,
        max_output_tokens=16000,  # Sonnet supports up to 16k output
        default_temperature=0.7,
        supports_system_prompt=True,
        api_version="2023-06-01"
    ),
    "claude-haiku": LLMInfo(
        id="claude-haiku",
        name="Claude Haiku 4.5",
        provider="anthropic",
        model="claude-haiku-4-5-20251001",
        description="Anthropic's Claude Haiku 4.5 - Fastest model with near-frontier intelligence",
        env_key="ANTHROPIC_API_KEY",
        alt_env_keys=["CLAUDE_API_KEY"],
        capabilities=["text", "reasoning"],
        context_window=200000,
        max_output_tokens=8192,  # Haiku: using 8k for efficiency (max is 64k)
        default_temperature=0.7,
        supports_system_prompt=True,
        api_version="2023-06-01"
    ),

    # =========================================================================
    # GOOGLE GEMINI MODELS
    # Gemini uses different API structure - no system prompt in same way
    # Uses generationConfig for parameters
    # =========================================================================
    "gemini-flash": LLMInfo(
        id="gemini-flash",
        name="Gemini 2.5 Flash",
        provider="google",
        model="gemini-2.5-flash",
        description="Google's Gemini 2.5 Flash - Fast, efficient text generation with 1M context",
        env_key="GEMINI_API_KEY",
        alt_env_keys=["GOOGLE_API_KEY"],
        capabilities=["text", "vision", "code"],
        context_window=1048576,  # 1M tokens context
        max_output_tokens=65536,  # 65k output tokens
        default_temperature=0.7,
        supports_system_prompt=False,  # Gemini handles system differently
        supports_streaming=True
    ),
    "gemini-pro": LLMInfo(
        id="gemini-pro",
        name="Gemini 3 Pro",
        provider="google",
        model="gemini-3-pro-preview",
        description="Google's Gemini 3 Pro - Advanced reasoning with vision and image generation",
        env_key="GEMINI_API_KEY",
        alt_env_keys=["GOOGLE_API_KEY"],
        capabilities=["text", "vision", "image_gen", "reasoning"],
        context_window=1048576,  # 1M tokens context
        max_output_tokens=65536,  # 65k output tokens
        default_temperature=0.7,
        supports_system_prompt=False,
        supports_streaming=True
    ),

    # =========================================================================
    # XAI GROK MODELS
    # Grok uses OpenAI-compatible chat completions API
    # Supports system prompts via messages array
    # =========================================================================
    "grok-4": LLMInfo(
        id="grok-4",
        name="Grok 4 Latest Reasoning",
        provider="xai",
        model="grok-4",
        description="xAI's Grok 4 - Most intelligent reasoning model with native tool use",
        env_key="XAI_API_KEY",
        alt_env_keys=["GROK_API_KEY"],
        capabilities=["text", "reasoning", "tools", "search"],
        context_window=131072,  # 128k context
        max_output_tokens=16384,  # 16k output tokens
        default_temperature=0.7,
        supports_system_prompt=True,
        supports_streaming=True
    ),
    "grok-3-fast": LLMInfo(
        id="grok-3-fast",
        name="Grok 3 Fast",
        provider="xai",
        model="grok-3-fast",
        description="xAI's Grok 3 Fast - Cost-efficient reasoning model",
        env_key="XAI_API_KEY",
        alt_env_keys=["GROK_API_KEY"],
        capabilities=["text", "reasoning"],
        context_window=131072,  # 128k context
        max_output_tokens=16384,  # 16k output tokens
        default_temperature=0.7,
        supports_system_prompt=True,
        supports_streaming=True
    ),

    # =========================================================================
    # VALIDATION PROFILES
    # Specialized configurations for chunk validation tasks
    # Uses Claude Haiku for fast, cost-effective validation
    # =========================================================================
    "claude-haiku-validator": LLMInfo(
        id="claude-haiku-validator",
        name="Claude Haiku Validator",
        provider="anthropic",
        model="claude-haiku-4-5-20251001",
        description="Claude Haiku optimized for chunk validation - strict JSON, low temperature",
        env_key="ANTHROPIC_API_KEY",
        alt_env_keys=["CLAUDE_API_KEY"],
        capabilities=["text", "validation", "json"],
        context_window=200000,
        max_output_tokens=500,  # Small output for validation responses
        default_temperature=0.0,  # Deterministic for consistent validation
        supports_system_prompt=True,
        api_version="2023-06-01",
        extra_params={
            "validation_mode": True,
            "strict_json": True
        }
    ),
}


@dataclass
class LLMConfig:
    """Configuration for a selected LLM.

    This is the runtime configuration passed to API clients.
    Created from LLMInfo via from_llm_info() or manually.
    """
    provider: str
    model: str
    api_key: Optional[str] = None
    max_tokens: int = 8192  # Max output tokens for API calls
    temperature: float = 0.7
    name: str = ""  # Display name for the LLM
    supports_system_prompt: bool = True
    llm_info: Optional[LLMInfo] = None  # Reference to full LLMInfo if available

    @classmethod
    def from_llm_info(cls, info: LLMInfo) -> "LLMConfig":
        """Create config from LLMInfo."""
        return cls(
            provider=info.provider,
            model=info.model,
            api_key=info.get_api_key(),
            max_tokens=info.max_output_tokens,
            temperature=info.default_temperature,
            name=info.name,
            supports_system_prompt=info.supports_system_prompt,
            llm_info=info
        )

    def get_api_params(self,
                       prompt: str,
                       system: Optional[str] = None,
                       max_tokens: Optional[int] = None,
                       temperature: Optional[float] = None) -> Dict[str, Any]:
        """Build API call parameters.

        If llm_info is available, delegates to it. Otherwise builds params manually.
        """
        if self.llm_info:
            return self.llm_info.get_api_params(
                prompt=prompt,
                system=system,
                max_tokens=max_tokens or self.max_tokens,
                temperature=temperature or self.temperature
            )

        # Manual param building
        params = {
            "prompt": prompt,
            "model": self.model,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": temperature or self.temperature,
        }
        if self.supports_system_prompt and system:
            params["system"] = system
        return params


# ============================================================================
#  SELECTION FUNCTIONS
# ============================================================================

def list_available_llms(show_unavailable: bool = False) -> List[LLMInfo]:
    """List all available LLMs (those with configured API keys)."""
    available = []
    for llm in LLM_REGISTRY.values():
        if llm.is_available() or show_unavailable:
            available.append(llm)
    return available


def select_llm(default: str = None, prompt_text: str = None) -> LLMConfig:
    """Interactive LLM selection.

    Args:
        default: Default LLM ID to use if user just presses Enter
        prompt_text: Custom prompt text to display

    Returns:
        LLMConfig for the selected LLM
    """
    available = list_available_llms()

    if not available:
        print("ERROR: No LLMs available. Please configure at least one API key:")
        for llm in LLM_REGISTRY.values():
            print(f"  - {llm.env_key} for {llm.name}")
        raise RuntimeError("No LLM API keys configured")

    # Display available LLMs
    print("\n" + "=" * 60)
    print("  LLM SELECTION")
    print("=" * 60)

    if prompt_text:
        print(f"\n{prompt_text}\n")

    print("Available LLMs:\n")
    for i, llm in enumerate(available, 1):
        default_marker = " (default)" if llm.id == default else ""
        status = "✓" if llm.is_available() else "✗"
        print(f"  [{i}] {status} {llm.name}{default_marker}")
        print(f"      Model: {llm.model}")
        print(f"      {llm.description}")
        print()

    # Get user selection
    while True:
        default_num = None
        if default:
            for i, llm in enumerate(available, 1):
                if llm.id == default:
                    default_num = i
                    break

        prompt = f"Select LLM [1-{len(available)}]"
        if default_num:
            prompt += f" (default: {default_num})"
        prompt += ": "

        choice = input(prompt).strip()

        if not choice and default_num:
            choice = str(default_num)

        try:
            idx = int(choice) - 1
            if 0 <= idx < len(available):
                selected = available[idx]
                print(f"\n✓ Selected: {selected.name} ({selected.model})\n")
                return LLMConfig.from_llm_info(selected)
        except ValueError:
            # Try matching by ID
            for llm in available:
                if llm.id.lower() == choice.lower():
                    print(f"\n✓ Selected: {llm.name} ({llm.model})\n")
                    return LLMConfig.from_llm_info(llm)

        print(f"Invalid selection. Please enter 1-{len(available)} or an LLM ID.")


def get_llm_by_id(llm_id: str) -> Optional[LLMConfig]:
    """Get LLM config by ID without interactive selection.

    Args:
        llm_id: The LLM identifier (e.g., "gemini", "claude", "grok")

    Returns:
        LLMConfig if found and available, None otherwise
    """
    llm = LLM_REGISTRY.get(llm_id.lower())
    if llm and llm.is_available():
        return LLMConfig.from_llm_info(llm)
    return None


def get_llm_client(config: LLMConfig) -> BaseAPIClient:
    """Get an API client instance for the given LLM config.

    Args:
        config: LLMConfig with provider and model info

    Returns:
        Configured API client (GeminiClient, AnthropicClient, or GrokClient)
    """
    if config.provider == "google":
        return GeminiClient(api_key=config.api_key)
    elif config.provider == "anthropic":
        return AnthropicClient(api_key=config.api_key)
    elif config.provider == "xai":
        return GrokClient(api_key=config.api_key)
    else:
        raise ValueError(f"Unknown provider: {config.provider}")


def generate_text(config: LLMConfig, prompt: str, system: str = None,
                  temperature: float = None, max_tokens: int = None) -> TextResponse:
    """Generate text using the configured LLM.

    This is a convenience function that handles client creation and API calls.
    Uses the model's own parameters from LLMInfo when available.

    Args:
        config: LLMConfig for the LLM to use
        prompt: The prompt/user message
        system: Optional system prompt (for Claude/Grok)
        temperature: Override temperature (default from config)
        max_tokens: Override max tokens (default from config)

    Returns:
        TextResponse with generated text
    """
    client = get_llm_client(config)

    # Get API parameters from config (which may delegate to LLMInfo)
    params = config.get_api_params(
        prompt=prompt,
        system=system,
        max_tokens=max_tokens,
        temperature=temperature
    )

    # Extract values for API call
    temp = params.get("temperature", config.temperature)
    tokens = params.get("max_tokens", config.max_tokens)
    model = params.get("model", config.model)
    sys_prompt = params.get("system")

    if config.provider == "google":
        # Gemini doesn't use system prompt in same way - prepend to prompt if provided
        full_prompt = f"{sys_prompt}\n\n{prompt}" if sys_prompt else prompt
        return client.generate_text(full_prompt, temperature=temp, max_tokens=tokens, model=model)
    elif config.provider == "anthropic":
        return client.generate_text(prompt, system=sys_prompt, max_tokens=tokens, model=model)
    elif config.provider == "xai":
        return client.generate_text(prompt, system=sys_prompt, temperature=temp, max_tokens=tokens, model=model)
    else:
        raise ValueError(f"Unknown provider: {config.provider}")


# ============================================================================
#  CLI INTERFACE
# ============================================================================

def main():
    """CLI for testing LLM selection."""
    import argparse

    parser = argparse.ArgumentParser(description="LLM Selector - Test available LLMs")
    parser.add_argument("--list", action="store_true", help="List all available LLMs")
    parser.add_argument("--test", metavar="LLM_ID", help="Test a specific LLM with a simple prompt")
    parser.add_argument("--select", action="store_true", help="Interactive LLM selection")

    args = parser.parse_args()

    if args.list:
        print("\n" + "=" * 60)
        print("  AVAILABLE LLMs")
        print("=" * 60 + "\n")

        for llm in LLM_REGISTRY.values():
            status = "✓ Available" if llm.is_available() else "✗ Not configured"
            print(f"  {llm.id}: {llm.name}")
            print(f"    Status: {status}")
            print(f"    Model: {llm.model}")
            print(f"    Env Key: {llm.env_key}")
            print(f"    Description: {llm.description}")
            print()

    elif args.test:
        config = get_llm_by_id(args.test)
        if not config:
            print(f"ERROR: LLM '{args.test}' not found or not configured")
            return 1

        print(f"Testing {args.test}...")
        response = generate_text(config, "Say 'Hello from [your model name]!' in one sentence.")
        print(f"Response: {response.text}")

    elif args.select:
        config = select_llm(default="gemini")
        print(f"Selected: {config.provider} / {config.model}")

    else:
        parser.print_help()

    return 0


if __name__ == "__main__":
    exit(main())

