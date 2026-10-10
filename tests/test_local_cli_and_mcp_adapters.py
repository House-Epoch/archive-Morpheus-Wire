"""Unit tests for Morpheus Wire Local CLI Adapters and Higgsfield MCP Subscription."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mcp.mcp_bidirectional_driver import BidirectionalLLMDriver, ReasoningRequest, ReasoningResponse
from pipeline.llm.local_cli_adapters import (
    BaseCLIAdapter,
    ClaudeCLIAdapter,
    CodexCLIAdapter,
    GrokCLIAdapter,
    KimiCLIAdapter,
    LocalCLIManager,
    _extract_json_from_text,
    get_local_cli_manager,
)
from pipeline.media.higgsfield_mcp_adapter import HiggsfieldMCPAdapter, MCPConnectionStatus


def test_extract_json_from_text():
    assert _extract_json_from_text('{"key": "value"}') == {"key": "value"}
    assert _extract_json_from_text('Here is the json: ```json\n{"number": 42}\n``` Hope that helps!') == {"number": 42}
    assert _extract_json_from_text('Raw text before [1, 2, 3] raw text after') == [1, 2, 3]
    assert _extract_json_from_text("Invalid text with no json") is None


def test_local_cli_manager_config():
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_file = Path(tmpdir) / "adapters_config.json"
        mgr = LocalCLIManager(config_path=cfg_file)

        assert mgr.get_preferred_engine() == "auto"
        assert cfg_file.is_file()

        mgr.set_preferred_engine("grok")
        assert mgr.get_preferred_engine() == "grok"

        # Verify saved on disk
        disk_data = json.loads(cfg_file.read_text(encoding="utf-8"))
        assert disk_data["llm"]["preferred_engine"] == "grok"

        # Invalid engine
        with pytest.raises(ValueError):
            mgr.set_preferred_engine("invalid_engine")


def test_adapters_detection():
    mgr = get_local_cli_manager()
    statuses = mgr.get_all_statuses(live_test=False)

    assert "adapters" in statuses
    assert "grok" in statuses["adapters"]
    assert "codex" in statuses["adapters"]
    assert "claude" in statuses["adapters"]
    assert "kimi" in statuses["adapters"]

    # On this machine, grok and codex are installed
    grok = statuses["adapters"]["grok"]
    assert grok["installed"] is True
    assert "grok" in grok["path"].lower()


@pytest.mark.asyncio
async def test_bidirectional_driver_local_cli_routing():
    driver = BidirectionalLLMDriver(preferred_provider="auto")

    # Mock the active CLI adapter to return a valid response
    mock_adapter = MagicMock(spec=BaseCLIAdapter)
    mock_adapter.name = "grok"
    mock_adapter.execute_reasoning = AsyncMock(return_value={
        "content": '{"title": "The Signal", "rating": 5}',
        "parsed_json": {"title": "The Signal", "rating": 5},
        "provider": "grok",
        "model": "grok-cli-supergrok",
        "is_native_subscription": True,
        "tokens_input": 20,
        "tokens_output": 15,
        "cost_usd": 0.0,
        "cost_route": "local_cli_grok",
    })

    with patch.dict(driver.cli_manager.adapters, {"grok": mock_adapter}), patch.object(driver.cli_manager, "resolve_adapter", return_value=mock_adapter), patch.object(driver.cli_manager, "get_preferred_engine", return_value="auto"):
        req = ReasoningRequest(prompt="Generate a title and rating", response_schema={"type": "object"})
        resp = await driver.execute_reasoning(req)

        assert resp.is_native_subscription is True
        assert resp.cost_usd == 0.0
        assert resp.cost_route == "local_cli_grok"
        assert resp.parsed_json == {"title": "The Signal", "rating": 5}


def test_higgsfield_mcp_adapter_config():
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_file = Path(tmpdir) / "adapters_config.json"
        mgr = LocalCLIManager(config_path=cfg_file)

        with patch("pipeline.media.higgsfield_mcp_adapter.get_local_cli_manager", return_value=mgr):
            adapter = HiggsfieldMCPAdapter()

            assert adapter.is_enabled() is False
            assert adapter.get_transport() == "stdio"

            adapter.update_config(
                enabled=True,
                transport="sse",
                endpoint="http://localhost:4000/sse",
                image_tool="custom_image",
                video_tool="custom_video",
            )

            assert adapter.is_enabled() is True
            assert adapter.get_transport() == "sse"
            assert adapter.get_endpoint() == "http://localhost:4000/sse"

            disk_cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            assert disk_cfg["media_mcp"]["enabled"] is True
            assert disk_cfg["media_mcp"]["transport"] == "sse"


@pytest.mark.asyncio
async def test_higgsfield_mcp_generate_frame_mock():
    with tempfile.TemporaryDirectory() as tmpdir:
        out_file = Path(tmpdir) / "frame_0001.png"
        adapter = HiggsfieldMCPAdapter(config={"enabled": True, "transport": "stdio", "image_tool": "generate_image"})

        # Mock tool call returning base64 1x1 png
        tiny_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        mock_result = {
            "content": [
                {"type": "image", "data": tiny_b64}
            ]
        }

        with patch.object(adapter, "_call_tool", AsyncMock(return_value=mock_result)):
            produced = await adapter.generate_frame("A quiet street", output_path=out_file)
            assert produced.is_file()
            assert produced.stat().st_size > 0


def test_cli_subparsers():
    from cli.morpheus_cli import build_parser

    parser = build_parser()

    # status
    args_status = parser.parse_args(["adapters", "status", "--json"])
    assert args_status.command == "adapters"
    assert args_status.adapter_action == "status"
    assert args_status.json is True

    # set-llm
    args_set = parser.parse_args(["adapters", "set-llm", "grok"])
    assert args_set.engine == "grok"

    # config-mcp
    args_mcp = parser.parse_args(["adapters", "config-mcp", "--enable", "--transport", "sse", "--endpoint", "http://127.0.0.1:8080/sse"])
    assert args_mcp.enable is True
    assert args_mcp.transport == "sse"
    assert args_mcp.endpoint == "http://127.0.0.1:8080/sse"
