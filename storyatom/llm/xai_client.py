"""OpenAI-compatible chat client for xAI and DeepSeek."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from storyatom.ingest.image import as_attachment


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
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        provider: str | None = None,
        body: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.provider = provider
        self.body = body or ""

    @property
    def is_insufficient_balance(self) -> bool:
        code = self.status_code or 0
        blob = f"{self} {self.body}".lower()
        return code in (402, 403) and (
            "insufficient" in blob
            or "balance" in blob
            or "payment required" in blob
            or "quota" in blob
            or "billing" in blob
        )

    @property
    def is_retryable_transport(self) -> bool:
        code = self.status_code or 0
        return code in (408, 429) or code >= 500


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
        # xAI: stable conversation id improves prompt-cache hit rate (x-grok-conv-id)
        conv_id: str | None = None,
        # xAI service tier request hint: standard | priority (batch is async API)
        service_tier: str | None = None,
    ):
        if not api_key:
            raise LlmError(f"{provider} API key is not set")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.provider = provider
        self.timeout = timeout
        self.conv_id = conv_id
        self.service_tier = (service_tier or "").strip().lower() or None

    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.65,
        max_tokens: int = 8192,
        images: list[Any] | None = None,
    ) -> LlmResult:
        """images: `ImageAttachment`s, or the bare `(path, mime)` pairs.

        An attachment that knows its name is announced in a text part directly
        in front of its payload, so a response naming an image — which is the
        whole of `references[].asset` — has something to name it *by*. Three
        unlabelled attachments give the model no way to tell which picture it is
        describing, and the filename it returns is then a guess.
        """
        user_content: Any
        if images:
            parts: list[dict[str, Any]] = [{"type": "text", "text": user}]
            for item in images:
                attachment = as_attachment(item)
                data = attachment.path.read_bytes()
                b64 = base64.standard_b64encode(data).decode("ascii")
                if attachment.asset_id or attachment.filename:
                    parts.append(
                        {"type": "text", "text": f"[IMAGE {attachment.label}]"}
                    )
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{attachment.mime};base64,{b64}"},
                    }
                )
            user_content = parts
        else:
            user_content = user

        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        # DeepSeek: prefer non-thinking for structured JSON agents unless overridden
        if self.provider == "deepseek":
            body["thinking"] = {"type": "disabled"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        # Maximize xAI prompt-cache hits across multi-phase pipeline calls
        if self.provider == "xai" and self.conv_id:
            headers["x-grok-conv-id"] = self.conv_id

        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                body = (resp.text or "")[:800]
                raise LlmError(
                    f"{self.provider} HTTP {resp.status_code}: {body}",
                    status_code=resp.status_code,
                    provider=self.provider,
                    body=body,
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
        # Attach response-level service_tier when present (priority confirmation)
        if data.get("service_tier"):
            usage_raw["service_tier"] = data.get("service_tier")
        elif self.service_tier:
            usage_raw.setdefault("requested_service_tier", self.service_tier)
        return LlmResult(
            content=cleaned,
            model=data.get("model") or self.model,
            finish_reason=choice.get("finish_reason"),
            input_tokens=usage_raw.get("prompt_tokens") or usage_raw.get("input_tokens"),
            output_tokens=usage_raw.get("completion_tokens") or usage_raw.get("output_tokens"),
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
