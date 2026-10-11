"""Model Context Protocol (MCP) Core Definitions & JSON-RPC 2.0 Transport.

Complies with Anthropic Model Context Protocol specification (2024-11-05).
Supports stdio transport and HTTP/SSE transport for bidirectional tool calling.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

logger = logging.getLogger("morpheus.mcp.protocol")

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "morpheus-director-mcp"
SERVER_VERSION = "1.0.0"


@dataclass
class MCPToolParameter:
    name: str
    type: str
    description: str
    required: bool = True
    enum: list[str] | None = None
    default: Any = None


@dataclass
class MCPToolDefinition:
    name: str
    description: str
    parameters: list[MCPToolParameter] = field(default_factory=list)
    handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None = None

    def to_mcp_schema(self) -> dict[str, Any]:
        properties: dict[str, Any] = {}
        required: list[str] = []

        for p in self.parameters:
            prop: dict[str, Any] = {"type": p.type, "description": p.description}
            if p.type == "array":
                # Strict JSON Schema clients reject an array without its item type.
                prop["items"] = {"type": "string"}
            if p.enum:
                prop["enum"] = p.enum
            if p.default is not None:
                prop["default"] = p.default
            properties[p.name] = prop
            if p.required:
                required.append(p.name)

        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        }


class MCPProtocolHandler:
    """Handles JSON-RPC 2.0 messages for Model Context Protocol."""

    def __init__(self, server_name: str = SERVER_NAME, server_version: str = SERVER_VERSION):
        self.server_name = server_name
        self.server_version = server_version
        self.tools: dict[str, MCPToolDefinition] = {}

    def register_tool(self, tool: MCPToolDefinition) -> None:
        self.tools[tool.name] = tool

    async def handle_request(self, request: dict[str, Any]) -> dict[str, Any]:
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        if not method:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Invalid Request: missing method"},
            }

        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {
                            "tools": {"listChanged": True},
                            "logging": {},
                        },
                        "serverInfo": {
                            "name": self.server_name,
                            "version": self.server_version,
                        },
                    },
                }

            elif method == "notifications/initialized":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}

            elif method == "ping":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}

            elif method == "tools/list":
                tool_list = [tool.to_mcp_schema() for tool in self.tools.values()]
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": tool_list},
                }

            elif method == "tools/call":
                tool_name = params.get("name")
                arguments = params.get("arguments", {})

                if not tool_name or tool_name not in self.tools:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {
                            "code": -32601,
                            "message": f"Method/Tool not found: {tool_name}",
                        },
                    }

                tool = self.tools[tool_name]
                if not tool.handler:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {
                            "code": -32603,
                            "message": f"Tool '{tool_name}' has no registered handler",
                        },
                    }

                result = await tool.handler(arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(result, indent=2) if isinstance(result, (dict, list)) else str(result),
                            }
                        ]
                    },
                }

            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not supported: {method}"},
                }

        except Exception as exc:
            logger.exception("Error executing MCP method %s", method)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }
