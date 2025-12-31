"""
CineProAgent - LLM Client Implementation
Unified Grok 4.1 Fast client for all document pipelines.
"""

import os
import time
from dataclasses import dataclass
from typing import Optional, Any
from .config import (
    GROK_CONFIG,
    IMAGE_PROMPTER_SYSTEM_PROMPT,
    VIDEO_PROMPTER_SYSTEM_PROMPT,
    DIALOGUE_PROMPTER_SYSTEM_PROMPT,
    SOUND_PROMPTER_SYSTEM_PROMPT
)


# Map generator types to their system prompts
SYSTEM_PROMPTS = {
    "image": IMAGE_PROMPTER_SYSTEM_PROMPT,
    "video": VIDEO_PROMPTER_SYSTEM_PROMPT,
    "dialogue": DIALOGUE_PROMPTER_SYSTEM_PROMPT,
    "sound": SOUND_PROMPTER_SYSTEM_PROMPT
}


@dataclass
class ModelResponse:
    """Response object from LLM call."""
    content: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0
    error: Optional[str] = None
    raw_response: Any = None

    def estimate_cost(self) -> float:
        """Estimate cost based on token usage."""
        input_cost = (self.input_tokens / 1_000_000) * GROK_CONFIG.input_cost_per_m
        output_cost = (self.output_tokens / 1_000_000) * GROK_CONFIG.output_cost_per_m
        return input_cost + output_cost


class GrokClient:
    """Client for Grok 4.1 Fast API calls."""

    def __init__(self, generator_type: str = "image"):
        """
        Initialize client for a specific generator type.

        Args:
            generator_type: One of "image", "video", "dialogue", "sound"
        """
        self.config = GROK_CONFIG
        self.api_key = os.environ.get(self.config.api_key_env, "")
        self.generator_type = generator_type
        self.system_prompt = SYSTEM_PROMPTS.get(generator_type, IMAGE_PROMPTER_SYSTEM_PROMPT)

    def call(self, user_input: str) -> ModelResponse:
        """Make an API call with the given input."""
        try:
            from openai import OpenAI
        except ImportError:
            return ModelResponse(error="openai package not installed. Run: pip install openai")

        if not self.api_key:
            return ModelResponse(error=f"No API key found. Set {self.config.api_key_env}")

        client = OpenAI(
            api_key=self.api_key,
            base_url=self.config.base_url
        )

        start_time = time.time()

        try:
            response = client.chat.completions.create(
                model=self.config.model_id,
                max_tokens=self.config.max_tokens,
                temperature=self.config.temperature,
                top_p=self.config.top_p,
                messages=[
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": user_input}
                ]
            )

            latency_ms = (time.time() - start_time) * 1000
            content = response.choices[0].message.content if response.choices else ""

            return ModelResponse(
                content=content,
                input_tokens=response.usage.prompt_tokens if response.usage else 0,
                output_tokens=response.usage.completion_tokens if response.usage else 0,
                latency_ms=latency_ms,
                raw_response=response.model_dump() if hasattr(response, 'model_dump') else str(response)
            )

        except Exception as e:
            return ModelResponse(
                error=str(e),
                latency_ms=(time.time() - start_time) * 1000
            )


def get_client(generator_type: str = "image") -> GrokClient:
    """
    Get a client for the specified generator type.

    Args:
        generator_type: One of "image", "video", "dialogue", "sound"

    Returns:
        Configured GrokClient instance
    """
    return GrokClient(generator_type)
