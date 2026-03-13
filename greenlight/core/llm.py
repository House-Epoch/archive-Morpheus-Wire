"""
LLM Client for Project Greenlight.

Primary: xAI Grok. Fallback chain: Anthropic Claude → Google Gemini.
On infrastructure failures (connection errors, 5xx, timeouts), the next
provider in the chain is tried automatically.  4xx errors are raised
immediately — they indicate a bad request, not a provider outage.
"""

import asyncio
import logging
from typing import Optional

import httpx

from .config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider constants
# ---------------------------------------------------------------------------

_XAI_MODEL = "grok-4-1-fast"
_XAI_API_URL = "https://api.x.ai/v1/chat/completions"

_ANTHROPIC_MODEL = "claude-sonnet-4-6"
_ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"

_GEMINI_MODEL = "gemini-2.0-flash"
_GEMINI_API_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models"
    f"/{_GEMINI_MODEL}:generateContent"
)

# Ordered fallback chain — providers are skipped when their key is missing.
_PROVIDER_ORDER = ["xai", "anthropic", "gemini"]

# Shared HTTP client — created lazily, closed on shutdown.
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


# ---------------------------------------------------------------------------
# Per-provider request helpers
# ---------------------------------------------------------------------------

def _build_xai_request(
    prompt: str,
    system_prompt: str,
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict, dict]:
    """Return (url, headers, json_body) for xAI Grok."""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    return (
        _XAI_API_URL,
        {
            "Authorization": f"Bearer {settings.xai_api_key}",
            "Content-Type": "application/json",
        },
        {
            "model": _XAI_MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
    )


def _parse_xai_response(data: dict) -> tuple[str, int, int]:
    """Return (text, tokens_in, tokens_out) from an xAI response."""
    text = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)


def _build_anthropic_request(
    prompt: str,
    system_prompt: str,
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict, dict]:
    """Return (url, headers, json_body) for Anthropic Claude."""
    body: dict = {
        "model": _ANTHROPIC_MODEL,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system_prompt:
        body["system"] = system_prompt

    return (
        _ANTHROPIC_API_URL,
        {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        },
        body,
    )


def _parse_anthropic_response(data: dict) -> tuple[str, int, int]:
    """Return (text, tokens_in, tokens_out) from an Anthropic response."""
    text = data["content"][0]["text"]
    usage = data.get("usage", {})
    return text, usage.get("input_tokens", 0), usage.get("output_tokens", 0)


def _build_gemini_request(
    prompt: str,
    system_prompt: str,
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict, dict]:
    """Return (url, headers, json_body) for Google Gemini."""
    body: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": temperature,
        },
    }
    if system_prompt:
        body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    url = f"{_GEMINI_API_URL}?key={settings.gemini_api_key}"
    return url, {"Content-Type": "application/json"}, body


def _parse_gemini_response(data: dict) -> tuple[str, int, int]:
    """Return (text, tokens_in, tokens_out) from a Gemini response."""
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    meta = data.get("usageMetadata", {})
    return text, meta.get("promptTokenCount", 0), meta.get("candidatesTokenCount", 0)


# ---------------------------------------------------------------------------
# Provider dispatch tables
# ---------------------------------------------------------------------------

_REQUEST_BUILDERS = {
    "xai": _build_xai_request,
    "anthropic": _build_anthropic_request,
    "gemini": _build_gemini_request,
}

_RESPONSE_PARSERS = {
    "xai": _parse_xai_response,
    "anthropic": _parse_anthropic_response,
    "gemini": _parse_gemini_response,
}

_PROVIDER_MODELS = {
    "xai": _XAI_MODEL,
    "anthropic": _ANTHROPIC_MODEL,
    "gemini": _GEMINI_MODEL,
}


def _is_infrastructure_error(exc: Exception) -> bool:
    """Return True when the error is an outage/timeout, not a bad request."""
    if isinstance(exc, (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return False


# ---------------------------------------------------------------------------
# LLMClient
# ---------------------------------------------------------------------------

class LLMClient:
    """
    LLM client with automatic provider fallback.

    Tries xAI Grok first; on infrastructure failure falls back to
    Anthropic Claude then Google Gemini (if their keys are set).

    Usage:
        client = LLMClient()
        response = await client.generate("Write a story about...")
    """

    def __init__(self, max_retries: int = 2):
        self.max_retries = max_retries
        self._active_providers = self._build_provider_chain()
        if not self._active_providers:
            logger.warning("No LLM API keys configured — all generation calls will fail")

    def _build_provider_chain(self) -> list[str]:
        """Return ordered list of providers that have API keys configured."""
        chain = []
        for provider in _PROVIDER_ORDER:
            key = settings.get_api_key(provider)
            if key:
                chain.append(provider)
            else:
                logger.debug("Provider %s skipped — no API key", provider)
        return chain

    async def _call_provider(
        self,
        provider: str,
        prompt: str,
        system_prompt: str,
        max_tokens: int,
        temperature: float,
    ) -> tuple[str, int, int]:
        """
        Make one attempt against a single provider.

        Returns (text, tokens_in, tokens_out).
        Raises httpx.HTTPStatusError on 4xx (caller should not retry).
        Raises infrastructure errors as-is (caller may fall back).
        """
        build = _REQUEST_BUILDERS[provider]
        parse = _RESPONSE_PARSERS[provider]

        url, headers, body = build(prompt, system_prompt, max_tokens, temperature)
        http_client = _get_http_client()

        response = await http_client.post(url, headers=headers, json=body)
        response.raise_for_status()
        return parse(response.json())

    async def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        max_tokens: int = 4096,
        temperature: float = 0.7,
        cost_tracker=None,
    ) -> str:
        """
        Generate text, falling back through the provider chain on outages.

        Args:
            prompt: The user prompt.
            system_prompt: Optional system instructions.
            max_tokens: Maximum tokens in the response.
            temperature: Sampling temperature (0–1).
            cost_tracker: Optional CostTracker instance for usage tracking.

        Returns:
            Generated text response.

        Raises:
            ValueError: No providers are configured.
            httpx.HTTPStatusError: 4xx from the primary provider (bad request).
            RuntimeError: All providers exhausted without a successful response.
        """
        if not self._active_providers:
            raise ValueError("No LLM API keys configured")

        last_exc: Optional[Exception] = None

        for provider in self._active_providers:
            for attempt in range(self.max_retries):
                try:
                    text, tokens_in, tokens_out = await self._call_provider(
                        provider, prompt, system_prompt, max_tokens, temperature
                    )

                    if attempt > 0 or provider != self._active_providers[0]:
                        logger.info("LLM request succeeded via %s", provider)

                    if cost_tracker:
                        cost_tracker.record_llm_call(
                            model=_PROVIDER_MODELS[provider],
                            tokens_in=tokens_in,
                            tokens_out=tokens_out,
                            provider=provider,
                        )

                    return text

                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    if status < 500:
                        # 4xx — bad request, don't retry or fall back
                        logger.error(
                            "Provider %s returned %d — not falling back: %s",
                            provider, status, exc.response.text[:200],
                        )
                        raise

                    # 5xx — treat as infrastructure failure
                    logger.warning(
                        "Provider %s returned %d (attempt %d/%d)",
                        provider, status, attempt + 1, self.max_retries,
                    )
                    last_exc = exc

                except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
                    logger.warning(
                        "Provider %s connection failure (attempt %d/%d): %s",
                        provider, attempt + 1, self.max_retries, exc,
                    )
                    last_exc = exc

                except Exception as exc:
                    logger.warning(
                        "Provider %s unexpected error (attempt %d/%d): %s",
                        provider, attempt + 1, self.max_retries, exc,
                    )
                    last_exc = exc

                # Backoff before retry within the same provider
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)

            logger.warning("Provider %s exhausted — trying next provider", provider)

        raise RuntimeError(
            f"All LLM providers exhausted. Last error: {last_exc}"
        ) from last_exc

    async def generate_batch(
        self,
        prompts: list[tuple[str, str]],  # List of (prompt, system_prompt) tuples
        max_tokens: int = 4096,
        temperature: float = 0.7,
    ) -> list[str]:
        """
        Generate multiple responses in parallel.

        Args:
            prompts: List of (prompt, system_prompt) tuples.
            max_tokens: Maximum tokens per response.
            temperature: Sampling temperature.

        Returns:
            List of generated responses (same order as prompts).
        """
        tasks = [
            self.generate(prompt, system, max_tokens, temperature)
            for prompt, system in prompts
        ]
        return await asyncio.gather(*tasks, return_exceptions=True)


# ---------------------------------------------------------------------------
# Convenience helpers
# ---------------------------------------------------------------------------

async def generate(
    prompt: str,
    system_prompt: str = "",
    max_tokens: int = 4096,
) -> str:
    """Quick generation helper with automatic provider fallback."""
    client = LLMClient()
    return await client.generate(prompt, system_prompt, max_tokens)


async def generate_parallel(
    prompts: list[tuple[str, str]],
    max_tokens: int = 4096,
) -> list[str]:
    """Generate multiple responses in parallel with automatic provider fallback."""
    client = LLMClient()
    return await client.generate_batch(prompts, max_tokens)
