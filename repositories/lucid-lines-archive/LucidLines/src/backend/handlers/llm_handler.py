"""
Lucid Lines AI - LLM Handler
Unified interface for all LLM providers (Claude, Gemini, Qwen).
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional
from abc import ABC, abstractmethod

from ..config import config

logger = logging.getLogger(__name__)


class BaseLLMProvider(ABC):
    """Abstract base class for LLM providers."""
    
    @abstractmethod
    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        **kwargs
    ) -> str:
        """Generate a response from the LLM."""
        pass


class AnthropicProvider(BaseLLMProvider):
    """Claude API provider."""
    
    def __init__(self, api_key: str):
        try:
            import anthropic
            self.client = anthropic.Anthropic(api_key=api_key)
        except ImportError:
            logger.warning("anthropic package not installed")
            self.client = None
    
    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 8192,
        temperature: float = 0.7,
        model: str = "claude-opus-4-5-20251101",
        **kwargs
    ) -> str:
        if not self.client:
            raise RuntimeError("Anthropic client not initialized")
        
        messages = [{"role": "user", "content": prompt}]
        
        # Run in executor to avoid blocking
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self.client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system_prompt or "",
                messages=messages,
                temperature=temperature,
            )
        )
        
        return response.content[0].text


class GoogleProvider(BaseLLMProvider):
    """Gemini API provider."""
    
    def __init__(self, api_key: str):
        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            self.genai = genai
        except ImportError:
            logger.warning("google-generativeai package not installed")
            self.genai = None
    
    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.5,
        model: str = "gemini-2.0-flash",
        **kwargs
    ) -> str:
        if not self.genai:
            raise RuntimeError("Google AI client not initialized")
        
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        
        model_instance = self.genai.GenerativeModel(model)
        
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: model_instance.generate_content(
                full_prompt,
                generation_config=self.genai.types.GenerationConfig(
                    max_output_tokens=max_tokens,
                    temperature=temperature,
                )
            )
        )
        
        return response.text


class LLMHandler:
    """
    Unified LLM handler for all providers.
    Routes requests to appropriate provider based on use case.
    """
    
    def __init__(self):
        self._providers: Dict[str, BaseLLMProvider] = {}
        self._initialize_providers()
    
    def _initialize_providers(self) -> None:
        """Initialize available providers based on API keys."""
        # Anthropic (Claude)
        anthropic_key = config.get_api_key("anthropic")
        if anthropic_key:
            self._providers["anthropic"] = AnthropicProvider(anthropic_key)
            logger.info("Anthropic provider initialized")
        
        # Google (Gemini)
        google_key = config.get_api_key("google")
        if google_key:
            self._providers["google"] = GoogleProvider(google_key)
            logger.info("Google provider initialized")
    
    def get_provider(self, provider_name: str) -> Optional[BaseLLMProvider]:
        """Get a specific provider."""
        return self._providers.get(provider_name)
    
    async def generate(
        self,
        prompt: str,
        model_key: str = "claude_opus",
        system_prompt: Optional[str] = None,
        **kwargs
    ) -> str:
        """Generate using specified model configuration."""
        model_config = config.get_llm_config(model_key)
        if not model_config:
            raise ValueError(f"Unknown model key: {model_key}")
        
        provider_name = model_config.get("provider", "anthropic")
        provider = self._providers.get(provider_name)
        
        if not provider:
            raise RuntimeError(f"Provider {provider_name} not available")
        
        return await provider.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            model=model_config.get("model"),
            max_tokens=kwargs.get("max_tokens", model_config.get("max_tokens", 4096)),
            temperature=kwargs.get("temperature", model_config.get("temperature", 0.7)),
            **kwargs
        )

