"""OpenAI-compatible chat client for xAI and DeepSeek."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx


@dataclass
class LlmResult:
    content: str
    model: str
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    provider: str
    # Full provider usage block (prompt_tokens, completion_tokens, cache fields, …)
    usage_raw: dict | None = None


class LlmError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class OpenAICompatClient:
    """Minimal chat/completions client (JSON mode)."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        provider: str,
        timeout: float = 600.0,
    ):
        if not api_key:
            raise LlmError(f"{provider} API key is not set")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.provider = provider
        self.timeout = timeout

    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.5,
        max_tokens: int = 8192,
        images: list[tuple[Path, str]] | None = None,
    ) -> LlmResult:
        """images: list of (path, mime)."""
        user_content: Any
        if images:
            parts: list[dict[str, Any]] = [{"type": "text", "text": user}]
            for path, mime in images:
                data = path.read_bytes()
                b64 = base64.standard_b64encode(data).decode("ascii")
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
            user_content = parts
        else:
            user_content = user

        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                raise LlmError(
                    f"{self.provider} HTTP {resp.status_code}: {resp.text[:800]}",
                    status_code=resp.status_code,
                )
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, list):
            # some multimodal responses
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        cleaned = extract_json_object(str(content))
        usage = data.get("usage") or {}
        # Prefer OpenAI-style fields; keep entire block for cost calculator
        usage_raw = dict(usage) if isinstance(usage, dict) else {}
        return LlmResult(
            content=cleaned,
            model=data.get("model") or self.model,
            finish_reason=choice.get("finish_reason"),
            input_tokens=usage_raw.get("prompt_tokens"),
            output_tokens=usage_raw.get("completion_tokens"),
            provider=self.provider,
            usage_raw=usage_raw,
        )


def extract_json_object(raw: str) -> str:
    trimmed = raw.strip()
    if trimmed.startswith("{"):
        return trimmed
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", trimmed, re.I)
    if fence:
        return fence.group(1).strip()
    start = trimmed.find("{")
    end = trimmed.rfind("}")
    if start >= 0 and end > start:
        return trimmed[start : end + 1]
    return trimmed


def parse_json_loose(raw: str) -> dict[str, Any]:
    cleaned = extract_json_object(raw)
    return json.loads(cleaned)
