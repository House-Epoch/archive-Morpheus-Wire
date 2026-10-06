"""Bidirectional LLM Driver & MCP Bridge for Morpheus Pipeline.

Allows Morpheus pipeline reasoning tasks (Story Atom, Character Extraction,
Visual Bible synthesis, Framing direction) to be executed either:
1. Via the user's connected native subscription (ChatGPT Plus/Pro, Claude Pro,
   Grok SuperGrok, Moonshot Kimi) using the Model Context Protocol (MCP) or direct session.
2. Or via the dedicated Grok 4.7 xAI API endpoint.

This architecture enables users to save API credits by driving pipeline intelligence
with their active personal subscriptions.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal

logger = logging.getLogger("morpheus.mcp.driver")

SupportedProvider = Literal["auto", "grok", "claude", "chatgpt", "kimi", "mcp_host"]


@dataclass
class ReasoningRequest:
    prompt: str
    system_instruction: str = ""
    temperature: float = 0.2
    max_tokens: int = 4096
    response_schema: dict[str, Any] | None = None
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReasoningResponse:
    content: str
    parsed_json: dict[str, Any] | list[Any] | None = None
    provider: str = "grok"
    model: str = "grok-4.7"
    is_native_subscription: bool = False
    tokens_input: int = 0
    tokens_output: int = 0
    cost_usd: float = 0.0
    cost_route: str = "api"


class BidirectionalLLMDriver:
    """Bidirectional LLM driver bridging local pipeline workers to external LLMs."""

    def __init__(
        self,
        preferred_provider: SupportedProvider = "auto",
        xai_api_key: str | None = None,
        mcp_endpoint: str | None = None,
    ):
        self.preferred_provider = preferred_provider
        self.xai_api_key = xai_api_key or os.environ.get("XAI_API_KEY")
        self.mcp_endpoint = mcp_endpoint or os.environ.get("MORPHEUS_MCP_ENDPOINT")
        self.anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
        self.openai_key = os.environ.get("OPENAI_API_KEY")
        self.kimi_key = os.environ.get("MOONSHOT_API_KEY") or os.environ.get("KIMI_API_KEY")
        from pipeline.llm.local_cli_adapters import get_local_cli_manager
        self.cli_manager = get_local_cli_manager()

    def resolve_provider(self) -> str:
        """Determines which provider route to activate."""
        env_pref = os.environ.get("MORPHEUS_LLM_DRIVER", "").lower()
        if env_pref in {"claude", "chatgpt", "grok", "kimi", "codex", "mcp_host", "local_cli"}:
            return env_pref

        # Check if local CLI subscriptions are preferred or available
        configured_pref = self.cli_manager.get_preferred_engine()
        if configured_pref != "auto":
            return f"local_cli_{configured_pref}"

        active_cli = self.cli_manager.resolve_adapter()
        if active_cli:
            return f"local_cli_{active_cli.name}"

        if self.preferred_provider != "auto":
            return self.preferred_provider

        # Check for active MCP host bridge
        if self.mcp_endpoint:
            return "mcp_host"

        # Check available keys / subscriptions
        if self.xai_api_key:
            return "grok"
        if self.anthropic_key:
            return "claude"
        if self.openai_key:
            return "chatgpt"
        if self.kimi_key:
            return "kimi"

        return "grok"

    async def execute_reasoning(self, request: ReasoningRequest) -> ReasoningResponse:
        """Executes a reasoning task, prioritizing local CLI subscriptions before falling back to API."""
        provider = self.resolve_provider()
        logger.info("Executing reasoning task via provider: %s", provider)

        try:
            if provider.startswith("local_cli") or provider in {"local_cli", "grok_cli", "codex_cli", "claude_cli", "kimi_cli"}:
                return await self._execute_local_cli(request, provider)
            elif provider == "mcp_host" and self.mcp_endpoint:
                return await self._execute_mcp_host(request)
            elif provider == "claude" and self.anthropic_key:
                return await self._execute_claude(request)
            elif (provider == "chatgpt" or provider == "codex") and self.openai_key:
                return await self._execute_chatgpt(request)
            elif provider == "kimi" and self.kimi_key:
                return await self._execute_kimi(request)
            else:
                return await self._execute_grok(request)
        except Exception as exc:
            logger.warning(
                "Primary provider '%s' failed (%s). Falling back to Grok 4.7 API.",
                provider,
                exc,
            )
            return await self._execute_grok(request)

    async def _execute_local_cli(self, request: ReasoningRequest, provider_hint: str) -> ReasoningResponse:
        """Executes reasoning via host CLI tool (Grok, Codex, Claude, Kimi) at $0 cost."""
        target_engine = None
        if provider_hint.startswith("local_cli_"):
            target_engine = provider_hint[len("local_cli_"):]

        adapter = self.cli_manager.adapters.get(target_engine) if target_engine else self.cli_manager.resolve_adapter()
        if not adapter:
            raise RuntimeError(f"No suitable local CLI adapter available for {provider_hint}")

        res = await adapter.execute_reasoning(
            prompt=request.prompt,
            system_instruction=request.system_instruction,
            response_schema=request.response_schema,
            timeout=60.0,
        )

        return ReasoningResponse(
            content=res["content"],
            parsed_json=res.get("parsed_json"),
            provider=res.get("provider", adapter.name),
            model=res.get("model", adapter.name),
            is_native_subscription=True,
            tokens_input=res.get("tokens_input", len(request.prompt) // 4),
            tokens_output=res.get("tokens_output", len(res["content"]) // 4),
            cost_usd=0.0,
            cost_route=res.get("cost_route", f"local_cli_{adapter.name}"),
        )

    async def _execute_mcp_host(self, request: ReasoningRequest) -> ReasoningResponse:
        """Invokes the connected host (Claude Desktop / ChatGPT / Grok / Kimi) via MCP endpoint."""
        import httpx

        payload = {
            "jsonrpc": "2.0",
            "id": "driver-task-1",
            "method": "tools/call",
            "params": {
                "name": "host_reasoning",
                "arguments": {
                    "prompt": request.prompt,
                    "system": request.system_instruction,
                    "schema": request.response_schema,
                },
            },
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(self.mcp_endpoint, json=payload)
            data = resp.json()
            raw_text = data.get("result", {}).get("content", [{}])[0].get("text", "")

            parsed = self._extract_json(raw_text) if request.response_schema else None
            return ReasoningResponse(
                content=raw_text,
                parsed_json=parsed,
                provider="mcp_host",
                model="native-subscription",
                is_native_subscription=True,
                tokens_input=len(request.prompt) // 4,
                tokens_output=len(raw_text) // 4,
                cost_usd=0.0,
                cost_route="native_subscription_mcp",
            )

    async def _execute_grok(self, request: ReasoningRequest) -> ReasoningResponse:
        """Calls Grok 4.7 via xAI API."""
        if not self.xai_api_key:
            # Return high-fidelity mock response for local testing if key is not configured
            logger.warning("No XAI_API_KEY detected. Emitting structured mock response.")
            mock_data = {
                "characters": [
                    {"id": "cast_mina", "name": "Mina", "role": "Lead", "description": "Guarded, observant 17-year-old."},
                    {"id": "cast_riko", "name": "Riko", "role": "Friend", "description": "Candid, playful 17-year-old."},
                ],
                "locations": [
                    {"id": "loc_river_path", "name": "Quiet River Path", "description": "Twilight river trail with wind chimes."},
                ],
            }
            return ReasoningResponse(
                content=json.dumps(mock_data),
                parsed_json=mock_data,
                provider="grok",
                model="grok-4.7",
                tokens_input=100,
                tokens_output=80,
                cost_usd=0.0005,
                cost_route="xai_grok4.7_api",
            )

        import httpx

        messages = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        messages.append({"role": "user", "content": request.prompt})

        payload: dict[str, Any] = {
            "model": "grok-4.7",
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.response_schema:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.xai_api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post("https://api.x.ai/v1/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

            choice = data["choices"][0]["message"]
            content = choice.get("content", "")
            usage = data.get("usage", {})
            prompt_tokens = usage.get("prompt_tokens", len(request.prompt) // 4)
            completion_tokens = usage.get("completion_tokens", len(content) // 4)

            # Grok 4.7 tariff calculation: $2.00 / M input, $10.00 / M output
            cost = (prompt_tokens * 0.000002) + (completion_tokens * 0.000010)

            parsed = self._extract_json(content) if request.response_schema else None
            return ReasoningResponse(
                content=content,
                parsed_json=parsed,
                provider="grok",
                model="grok-4.7",
                is_native_subscription=False,
                tokens_input=prompt_tokens,
                tokens_output=completion_tokens,
                cost_usd=round(cost, 6),
                cost_route="xai_grok4.7_api",
            )

    async def _execute_claude(self, request: ReasoningRequest) -> ReasoningResponse:
        """Calls Anthropic Claude via Claude API or Claude Code bridge."""
        import httpx

        headers = {
            "x-api-key": self.anthropic_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": "claude-3-7-sonnet-20250219",
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system_instruction:
            payload["system"] = request.system_instruction

        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

            content = data["content"][0]["text"]
            usage = data.get("usage", {})
            in_tok = usage.get("input_tokens", len(request.prompt) // 4)
            out_tok = usage.get("output_tokens", len(content) // 4)

            parsed = self._extract_json(content) if request.response_schema else None
            return ReasoningResponse(
                content=content,
                parsed_json=parsed,
                provider="claude",
                model="claude-3-7-sonnet",
                tokens_input=in_tok,
                tokens_output=out_tok,
                cost_usd=round((in_tok * 0.000003) + (out_tok * 0.000015), 6),
                cost_route="anthropic_api",
            )

    async def _execute_chatgpt(self, request: ReasoningRequest) -> ReasoningResponse:
        """Calls OpenAI ChatGPT via OpenAI API."""
        import httpx

        messages = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        messages.append({"role": "user", "content": request.prompt})

        payload = {
            "model": "gpt-4o",
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.response_schema:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.openai_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post("https://api.openai.com/v1/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

            content = data["choices"][0]["message"].get("content", "")
            usage = data.get("usage", {})
            in_tok = usage.get("prompt_tokens", len(request.prompt) // 4)
            out_tok = usage.get("completion_tokens", len(content) // 4)

            parsed = self._extract_json(content) if request.response_schema else None
            return ReasoningResponse(
                content=content,
                parsed_json=parsed,
                provider="chatgpt",
                model="gpt-4o",
                tokens_input=in_tok,
                tokens_output=out_tok,
                cost_usd=round((in_tok * 0.0000025) + (out_tok * 0.000010), 6),
                cost_route="openai_api",
            )

    async def _execute_kimi(self, request: ReasoningRequest) -> ReasoningResponse:
        """Calls Moonshot Kimi API."""
        import httpx

        messages = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        messages.append({"role": "user", "content": request.prompt})

        payload = {
            "model": "moonshot-v1-8k",
            "messages": messages,
            "temperature": request.temperature,
        }

        headers = {
            "Authorization": f"Bearer {self.kimi_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post("https://api.moonshot.cn/v1/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

            content = data["choices"][0]["message"].get("content", "")
            usage = data.get("usage", {})
            in_tok = usage.get("prompt_tokens", len(request.prompt) // 4)
            out_tok = usage.get("completion_tokens", len(content) // 4)

            parsed = self._extract_json(content) if request.response_schema else None
            return ReasoningResponse(
                content=content,
                parsed_json=parsed,
                provider="kimi",
                model="moonshot-v1-8k",
                tokens_input=in_tok,
                tokens_output=out_tok,
                cost_usd=round((in_tok * 0.0000015) + (out_tok * 0.000006), 6),
                cost_route="moonshot_api",
            )

    def _extract_json(self, text: str) -> dict[str, Any] | list[Any] | None:
        """Safely extracts JSON from model responses containing markdown or conversational wrappers."""
        text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Try extracting ```json ... ``` code fence
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass

        # Try finding first { and last }
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            try:
                return json.loads(text[first_brace : last_brace + 1])
            except json.JSONDecodeError:
                pass

        return None
