"""Unit tests for Morpheus MCP Server and Bidirectional LLM Driver."""
import asyncio
import json
import pytest

from mcp.protocol import MCPProtocolHandler, MCPToolDefinition, MCPToolParameter
from mcp.morpheus_mcp_server import MorpheusMCPServer
from mcp.mcp_bidirectional_driver import BidirectionalLLMDriver, ReasoningRequest
from mcp.provider_adapters.claude_adapter import generate_claude_desktop_config
from mcp.provider_adapters.chatgpt_adapter import generate_chatgpt_actions_openapi
from mcp.provider_adapters.grok_adapter import format_grok_tool_declarations


@pytest.mark.asyncio
async def test_mcp_protocol_initialize_and_tools_list():
    handler = MCPProtocolHandler()
    handler.register_tool(
        MCPToolDefinition(
            name="test_tool",
            description="A test tool",
            parameters=[MCPToolParameter(name="arg1", type="string", description="Test arg")],
        )
    )

    # 1. Initialize
    init_resp = await handler.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp["jsonrpc"] == "2.0"
    assert init_resp["result"]["serverInfo"]["name"] == "morpheus-director-mcp"

    # 2. Tools list
    list_resp = await handler.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(list_resp["result"]["tools"]) == 1
    assert list_resp["result"]["tools"][0]["name"] == "test_tool"


@pytest.mark.asyncio
async def test_morpheus_mcp_server_tools_execution():
    server = MorpheusMCPServer()

    # Call morpheus_get_project_context
    resp = await server.handler.handle_request({
        "jsonrpc": "2.0",
        "id": 10,
        "method": "tools/call",
        "params": {
            "name": "morpheus_get_project_context",
            "arguments": {"project_id": "test_proj_123"},
        },
    })
    assert resp["jsonrpc"] == "2.0"
    content = resp["result"]["content"][0]["text"]
    data = json.loads(content)
    assert data["project_id"] == "test_proj_123"

    # Call morpheus_direct_framing
    framing_resp = await server.handler.handle_request({
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {
            "name": "morpheus_direct_framing",
            "arguments": {
                "project_id": "test_proj_123",
                "beat_id": "beat_1",
                "shot_size": "medium_close_up",
                "camera_angle": "eye_level",
                "lens_intent": "50mm prime",
                "lighting_mood": "dusk river reflection",
            },
        },
    })
    assert framing_resp["jsonrpc"] == "2.0"
    framing_data = json.loads(framing_resp["result"]["content"][0]["text"])
    assert framing_data["status"] == "framing_applied"
    assert framing_data["direction"]["lens_intent"] == "50mm prime"


@pytest.mark.asyncio
async def test_bidirectional_llm_driver_mock_and_fallback():
    # Test fallback to mock response when no keys configured
    driver = BidirectionalLLMDriver(preferred_provider="grok", xai_api_key=None)
    assert driver.resolve_provider() == "grok"

    request = ReasoningRequest(
        prompt="Extract characters from the pitch",
        system_instruction="Return JSON array",
        response_schema={"type": "object"},
    )
    result = await driver.execute_reasoning(request)
    assert result.provider == "grok"
    assert result.model == "grok-4.7"
    assert result.parsed_json is not None
    assert "characters" in result.parsed_json


def test_provider_adapters():
    # Claude adapter
    claude_cfg = generate_claude_desktop_config(
        python_path="python3",
        repo_root=".",
        supabase_url="https://example.supabase.co",
        supabase_key="test_key",
    )
    assert "morpheus-director" in claude_cfg["mcpServers"]
    assert claude_cfg["mcpServers"]["morpheus-director"]["command"] == "python3"

    # ChatGPT adapter
    openapi = generate_chatgpt_actions_openapi()
    assert openapi["openapi"] == "3.1.0"
    assert "/api/mcp/project-context" in openapi["paths"]
    assert "/api/mcp/direct-framing" in openapi["paths"]

    # Grok adapter
    grok_tools = format_grok_tool_declarations()
    assert len(grok_tools) >= 3
    tool_names = [t["function"]["name"] for t in grok_tools]
    assert "morpheus_get_project_context" in tool_names
    assert "morpheus_direct_framing" in tool_names
