"""Anthropic Claude Desktop & Claude Code Adapter for Morpheus MCP."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_claude_desktop_config(
    python_path: str = "python",
    repo_root: str = ".",
    supabase_url: str = "",
    supabase_key: str = "",
) -> dict[str, Any]:
    """Generates a claude_desktop_config.json entry to connect Claude Desktop to Morpheus."""
    server_path = str(Path(repo_root).resolve() / "mcp" / "morpheus_mcp_server.py")
    return {
        "mcpServers": {
            "morpheus-director": {
                "command": python_path,
                "args": [server_path],
                "env": {
                    "SUPABASE_URL": supabase_url,
                    "SUPABASE_SERVICE_ROLE_KEY": supabase_key,
                    "PYTHONPATH": str(Path(repo_root).resolve()),
                },
            }
        }
    }
