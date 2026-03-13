"""
LLM Client for Project Greenlight.

Uses Grok 4.1 Fast exclusively via xAI API.
Simple, fast, no fallbacks or routing complexity.
"""

import asyncio
import logging
from typing import Optional

import httpx

from .config import settings

logger = logging.getLogger(__name__)

# Grok 4.1 Fast - the only model we use
GROK_MODEL = "grok-4-1-fast"
GROK_API_URL = "https://api.x.ai/v1/chat/completions"

# Shared client with connection pooling — created lazily, closed on shutdown.
_shared_client: Optional[httpx.AsyncClient] = None


def _get_http_client() -> httpx.AsyncClient:
    global _shared_client
    if _shared_client is None:
        _shared_client = httpx.AsyncClient(timeout=120.0)
    return _shared_client


async def close_http_client() -> None:
    """Close the shared httpx client. Call this during application shutdown."""
    global _shared_client
    if _shared_client is not None:
        await _shared_client.aclose()
        _shared_client = None


class LLMClient:
    """
    Simple LLM client using Grok 4.1 Fast only.

    Usage:
        client = LLMClient()
        response = await client.generate("Write a story about...")
    """

    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        self._validate_api_key()

    def _validate_api_key(self):
        """Ensure xAI API key is configured."""
        if not settings.xai_api_key:
            logger.warning("XAI_API_KEY not configured - LLM calls will fail")

    async def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        max_tokens: int = 4096,
        temperature: float = 0.7,
        cost_tracker=None,
    ) -> str:
        """
        Generate text using Grok 4.1 Fast.

        Args:
            prompt: The user prompt
            system_prompt: Optional system instructions
            max_tokens: Maximum tokens in response
            temperature: Sampling temperature (0-1)
            cost_tracker: Optional CostTracker instance for usage tracking

        Returns:
            Generated text response
        """
        if not settings.xai_api_key:
            raise ValueError("XAI_API_KEY not configured")

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        for attempt in range(self.max_retries):
            try:
                http_client = _get_http_client()
                response = await http_client.post(
                    GROK_API_URL,
                    headers={
                        "Authorization": f"Bearer {settings.xai_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": GROK_MODEL,
                        "messages": messages,
                        "max_tokens": max_tokens,
                        "temperature": temperature,
                    },
                )
                response.raise_for_status()
                data = response.json()

                # Track cost if tracker provided
                if cost_tracker:
                    usage = data.get("usage", {})
                    cost_tracker.record_llm_call(
                        model=GROK_MODEL,
                        tokens_in=usage.get("prompt_tokens", 0),
                        tokens_out=usage.get("completion_tokens", 0),
                        provider="xai",
                    )

                return data["choices"][0]["message"]["content"]

            except httpx.HTTPStatusError as e:
                logger.warning(f"Grok API error (attempt {attempt + 1}): {e.response.status_code}")
                if attempt == self.max_retries - 1:
                    raise
                await asyncio.sleep(2 ** attempt)  # Exponential backoff

            except Exception as e:
                logger.warning(f"LLM error (attempt {attempt + 1}): {e}")
                if attempt == self.max_retries - 1:
                    raise
                await asyncio.sleep(2 ** attempt)

        raise RuntimeError("All LLM attempts failed")

    async def generate_batch(
        self,
        prompts: list[tuple[str, str]],  # List of (prompt, system_prompt) tuples
        max_tokens: int = 4096,
        temperature: float = 0.7,
    ) -> list[str]:
        """
        Generate multiple responses in parallel.

        Args:
            prompts: List of (prompt, system_prompt) tuples
            max_tokens: Maximum tokens per response
            temperature: Sampling temperature

        Returns:
            List of generated responses (same order as prompts)
        """
        tasks = [
            self.generate(prompt, system, max_tokens, temperature)
            for prompt, system in prompts
        ]
        return await asyncio.gather(*tasks, return_exceptions=True)


# Convenience function for quick generation
async def generate(
    prompt: str,
    system_prompt: str = "",
    max_tokens: int = 4096,
) -> str:
    """Quick generation helper using Grok 4.1 Fast."""
    client = LLMClient()
    return await client.generate(prompt, system_prompt, max_tokens)


# Convenience function for parallel generation (used by consensus extraction)
async def generate_parallel(
    prompts: list[tuple[str, str]],
    max_tokens: int = 4096,
) -> list[str]:
    """Generate multiple responses in parallel."""
    client = LLMClient()
    return await client.generate_batch(prompts, max_tokens)
