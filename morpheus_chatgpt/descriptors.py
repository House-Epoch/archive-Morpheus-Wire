"""OpenAI descriptor compatibility at the official SDK middleware boundary.

SDK 2.3.0's Tool model does not retain securitySchemes constructor extras.
The public middleware API receives the SDK's completed wire result. Preserve
that result, adding only the documented top-level auth-policy mirror. Token,
scope, owner and project authorization remain in the existing auth/services.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.shared.exceptions import MCPError
from mcp.types import INTERNAL_ERROR


async def openai_tool_descriptors(ctx: ServerRequestContext[Any], call_next: CallNext) -> HandlerResult:
    result = await call_next(ctx)
    if ctx.method != "tools/list":
        return result
    # Public middleware in 2.3.0 runs outside the SDK's per-version serializer;
    # it receives a dict including any SDK envelope/cache/serverInfo metadata.
    if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
        raise MCPError(code=INTERNAL_ERROR, message="Tool descriptor contract unavailable")
    tools = []
    for original in result["tools"]:
        if not isinstance(original, dict):
            raise MCPError(code=INTERNAL_ERROR, message="Tool descriptor contract unavailable")
        meta = original.get("_meta")
        schemes = meta.get("securitySchemes") if isinstance(meta, dict) else None
        # This server supports authenticated tools only. Do not invent scopes,
        # infer them from annotations, or turn a missing declaration into noauth.
        if (not isinstance(schemes, list) or not schemes
                or any(not isinstance(s, dict) or set(s) != {"type", "scopes"}
                       or s["type"] != "oauth2" or not isinstance(s["scopes"], list)
                       or not s["scopes"] or any(not isinstance(scope, str) or not scope for scope in s["scopes"])
                       for s in schemes)
                or not isinstance(original.get("outputSchema"), dict)):
            raise MCPError(code=INTERNAL_ERROR, message="Tool descriptor contract unavailable")
        if "securitySchemes" in original and original["securitySchemes"] != schemes:
            raise MCPError(code=INTERNAL_ERROR, message="Tool descriptor auth policy conflict")
        tool = deepcopy(original)
        tool["securitySchemes"] = deepcopy(schemes)
        tools.append(tool)
    return {**result, "tools": tools}
