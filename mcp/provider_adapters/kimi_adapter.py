"""Moonshot Kimi K1 & Kimi Chat Adapter for Morpheus MCP."""
from __future__ import annotations

from typing import Any
from mcp.provider_adapters.grok_adapter import format_grok_tool_declarations


def format_kimi_tool_declarations() -> list[dict[str, Any]]:
    """Exports tool definitions compatible with Moonshot Kimi Chat function calling."""
    return format_grok_tool_declarations()
