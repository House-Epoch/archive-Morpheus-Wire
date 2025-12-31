"""Grok API client for LLM operations."""

from typing import Optional, Dict, Any, AsyncGenerator, List
import httpx
import json
from functools import lru_cache

from app.config import settings


class GrokClient:
    """Client for Grok API (OpenAI-compatible)."""
    
    def __init__(self):
        self.base_url = settings.GROK_API_URL
        self.api_key = settings.GROK_API_KEY
        self.model_fast = settings.GROK_MODEL_FAST
        self.model_deep = settings.GROK_MODEL_DEEP
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
    
    async def complete(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens: int = 1000,
        temperature: float = 0.7,
        response_format: Optional[Dict[str, str]] = None
    ) -> str:
        """Send completion request to Grok."""
        model = model or self.model_fast
        
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature
        }
        
        if response_format:
            payload["response_format"] = response_format
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=self.headers,
                json=payload,
                timeout=180.0  # Increased for verbose extraction
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]
    
    async def complete_json(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens: int = 1000,
        temperature: float = 0.7
    ) -> Dict[str, Any]:
        """Send completion request expecting JSON response."""
        content = await self.complete(
            messages=messages,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            response_format={"type": "json_object"}
        )
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            # Try to repair truncated JSON
            repaired = self._repair_json(content)
            return json.loads(repaired)

    def _repair_json(self, content: str) -> str:
        """Attempt to repair truncated JSON."""
        import re

        # Count open brackets/braces
        open_braces = content.count('{') - content.count('}')
        open_brackets = content.count('[') - content.count(']')

        # Check if we're in the middle of a string
        in_string = False
        escaped = False
        for char in content:
            if escaped:
                escaped = False
                continue
            if char == '\\':
                escaped = True
                continue
            if char == '"':
                in_string = not in_string

        # Close string if needed
        if in_string:
            content += '"'

        # Remove trailing comma if present
        content = re.sub(r',\s*$', '', content.strip())

        # Close brackets and braces
        content += ']' * open_brackets
        content += '}' * open_braces

        return content
    
    async def stream(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens: int = 1000,
        temperature: float = 0.7
    ) -> AsyncGenerator[str, None]:
        """Stream completion response from Grok."""
        model = model or self.model_fast
        
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True
        }
        
        async with httpx.AsyncClient() as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self.headers,
                json=payload,
                timeout=120.0
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data = line[6:]
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                            delta = chunk["choices"][0].get("delta", {})
                            if "content" in delta:
                                yield delta["content"]
                        except json.JSONDecodeError:
                            continue
    
    async def fast_complete(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 1000,
        temperature: float = 0.7
    ) -> str:
        """Use fast model for quick responses."""
        return await self.complete(
            messages=messages,
            model=self.model_fast,
            max_tokens=max_tokens,
            temperature=temperature
        )
    
    async def deep_complete(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 2000,
        temperature: float = 0.5
    ) -> str:
        """Use deep model for synthesis/consistency."""
        return await self.complete(
            messages=messages,
            model=self.model_deep,
            max_tokens=max_tokens,
            temperature=temperature
        )


@lru_cache()
def get_grok_client() -> GrokClient:
    """Get singleton Grok client."""
    return GrokClient()

